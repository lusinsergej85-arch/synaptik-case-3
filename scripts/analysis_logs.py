"""Сведение логовых данных: H2 (трафик), H4 (ошибки), H6 (rewarded-реклама)."""
import re

import pandas as pd

from tables import con, rel, save

BASE_LIMIT = 524288000


def load_logs():
    frames = []
    for f, src in (("/logs_archives.csv", "sample"), ("/logs_archives_free.csv", "free")):
        try:
            df = pd.read_csv("data" + f)
            df["sample"] = src
            frames.append(df)
        except FileNotFoundError:
            pass
    df = pd.concat(frames, ignore_index=True)
    df["user_id"] = df["user_id"].astype(str)
    return df.drop_duplicates(subset=["user_id", "archive"])


def normalize(line):
    x = re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27,}", "<uuid>", str(line), flags=re.I)
    x = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?", "<ip>", x)
    x = re.sub(r"\b\d{4}-\d{2}-\d{2}[T ][\d:.]+", "<ts>", x)
    x = re.sub(r"\b\d+\b", "<n>", x)
    return re.sub(r"\s+", " ", x).strip()[:200]


def main():
    df = load_logs()
    c = con()
    paid = {str(x[0]) for x in c.execute(
        f"SELECT DISTINCT user_id FROM {rel('orders')} WHERE status='paid' AND trial<>'t'").fetchall()}
    df["segment"] = df.user_id.map(lambda u: "платящий" if u in paid else "бесплатный/триал")

    # ----- H4: категории ошибок -----
    errcols = [c for c in df.columns if c.startswith("err_")]
    cats = []
    for col in errcols:
        cats.append({
            "category": col.replace("err_", ""),
            "archives_with_event": int((df[col] > 0).sum()),
            "archives_pct": round((df[col] > 0).mean() * 100, 1),
            "events_total": int(df[col].sum()),
            "events_per_1k_lines": round(df[col].sum() / df.n_lines.sum() * 1000, 2),
        })
    cats = pd.DataFrame(cats).sort_values("events_per_1k_lines", ascending=False)
    save(cats, "h4_error_categories.csv")

    seg = df.groupby("segment").agg(
        archives=("archive", "count"), users=("user_id", "nunique"),
        lines=("n_lines", "sum"), errors=("n_error_lines", "sum"),
    ).reset_index()
    seg["errors_per_1k_lines"] = (seg.errors / seg.lines * 1000).round(2)
    save(seg, "h4_error_rate_by_segment.csv")

    osg = df.dropna(subset=["os"]).groupby("os").agg(
        archives=("archive", "count"), lines=("n_lines", "sum"),
        errors=("n_error_lines", "sum"),
    ).reset_index()
    osg["errors_per_1k_lines"] = (osg.errors / osg.lines * 1000).round(2)
    save(osg.sort_values("archives", ascending=False), "h4_error_rate_by_os.csv")

    ver = df.dropna(subset=["app_version"]).groupby("app_version").agg(
        archives=("archive", "count"), lines=("n_lines", "sum"),
        errors=("n_error_lines", "sum"),
    ).reset_index()
    ver["errors_per_1k_lines"] = (ver.errors / ver.lines * 1000).round(2)
    save(ver.sort_values("archives", ascending=False).head(30), "h4_error_rate_by_version.csv")

    # ----- H4: топ-сигнатуры ошибок -----
    sigs = pd.concat([
        pd.read_csv("data/logs_error_samples.csv"),
        pd.read_csv("data/logs_error_samples_free.csv"),
    ]).drop_duplicates()
    sigs["signature"] = sigs.line.map(normalize)
    top = sigs.signature.value_counts().head(40).rename_axis("signature").reset_index(name="count")
    save(top, "h4_top_signatures.csv")

    # ----- блокировки и серверные инциденты -----
    blocks = c.execute(f"""
        SELECT block_reason, type, count(*) n, count(DISTINCT user_id) users
        FROM {rel('user_blocks')} GROUP BY 1,2 ORDER BY n DESC
    """).fetchdf()
    save(blocks, "h4_user_blocks.csv")

    tasks = c.execute(f"""
        SELECT CASE WHEN error_msg IS NULL OR error_msg = '' THEN 'успех'
                    ELSE regexp_replace(error_msg, '[0-9]+', '<n>', 'g') END err,
               count(*) n
        FROM {rel('task_history')} GROUP BY 1 ORDER BY n DESC
    """).fetchdf()
    save(tasks, "h4_task_history_errors.csv")

    # ----- H2: трафик -----
    ev = pd.read_csv("data/traffic_events.csv")
    ev["ts_dt"] = pd.to_datetime(ev.ts, errors="coerce")
    ev["date"] = ev.ts_dt.dt.date
    daily = ev[ev.limit_bytes < 5e9]
    ud = daily.groupby(["user_id", "date"]).agg(
        used_gb=("used_gb", "max"), limit_bytes=("limit_bytes", "max")).reset_index()
    ud["limit_gb"] = (ud.limit_bytes / 1024 ** 3).round(4)
    ud["ads_est"] = ((ud.limit_bytes - BASE_LIMIT) / 2e8).round().clip(lower=0)
    ud["limit_hit"] = (ud.used_gb >= ud.limit_gb * 0.99).astype(int)
    save(ud, "h2_traffic_userdays.csv")

    q = ud.used_gb.quantile([.25, .5, .75, .9, .95, .99]).round(3).to_dict()
    summary = pd.DataFrame([{
        "users": int(ud.user_id.nunique()),
        "user_days": int(len(ud)),
        "median_gb": q.get(.5), "p75_gb": q.get(.75), "p90_gb": q.get(.9),
        "p95_gb": q.get(.95), "p99_gb": q.get(.99),
        "share_days_ge_50pct": round((ud.used_gb >= ud.limit_gb * .5).mean(), 3),
        "share_days_ge_80pct": round((ud.used_gb >= ud.limit_gb * .8).mean(), 3),
        "share_days_limit_hit": round(ud.limit_hit.mean(), 3),
        "share_days_with_ad_extension": round((ud.limit_bytes > BASE_LIMIT * 1.01).mean(), 3),
        "max_limit_gb": round(ud.limit_gb.max(), 3),
        "max_ads_stacked": int(ud.ads_est.max()),
    }])
    save(summary, "h2_traffic_summary.csv")

    # ----- H6: rewarded-реклама из логов -----
    r = pd.read_csv("data/reward_events.csv")
    r["date"] = pd.to_datetime(r.ts, errors="coerce").dt.date
    rsum = r.groupby("user_id").agg(shows=("line", "count"), days=("date", "nunique")).reset_index()
    save(rsum, "h6_reward_logs_by_user.csv")
    rsummary = pd.DataFrame([{
        "users_with_reward_events": int(r.user_id.nunique()),
        "reward_event_lines": int(len(r)),
        "median_shows_per_user": float(rsum.shows.median()) if len(rsum) else 0,
        "max_shows_per_user": int(rsum.shows.max()) if len(rsum) else 0,
    }])
    save(rsummary, "h6_reward_logs_summary.csv")

    print("H2 summary:\n", summary.to_string())
    print("\nH4 categories:\n", cats.to_string())
    print("\nH4 segment:\n", seg.to_string())
    print("\nH4 blocks:\n", blocks.to_string())
    print("\nH4 tasks:\n", tasks.head(12).to_string())
    print("\nH6 logs:\n", rsummary.to_string())


if __name__ == "__main__":
    main()
