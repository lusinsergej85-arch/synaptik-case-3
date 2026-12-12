"""Пересчёт H2/H4/H6 на полном прогоне логов (data/logs_archives_all.csv + work/*)."""
from pathlib import Path

import pandas as pd

from tables import con, rel, save

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
BASE = 524288000


def load():
    arch_path = WORK / "logs_archives_all.csv"
    if not arch_path.exists():
        arch_path = ROOT / "data" / "logs_archives_all.csv"
    arch = pd.read_csv(arch_path)
    traffic = pd.read_csv(WORK / "traffic_userdays_all.csv")
    reward = pd.read_csv(WORK / "reward_by_user_all.csv")
    sigs = pd.read_csv(WORK / "error_signatures_all.csv")
    return arch, traffic, reward, sigs


def payer_set():
    try:
        c = con()
        return {str(x[0]) for x in c.execute(
            f"SELECT DISTINCT user_id FROM {rel('orders')} WHERE status='paid' AND trial<>'t'").fetchall()}
    except Exception as e:
        print("WARN: нет доступа к БД для сегмента:", e)
        return set()


def h2(traffic):
    daily = traffic[traffic.daily_limit > 0].copy()
    daily["used_gb"] = daily.daily_used / 1024 ** 3
    daily["limit_gb"] = daily.daily_limit / 1024 ** 3
    daily["ads_est"] = ((daily.daily_limit - BASE) / 2e8).round().clip(lower=0)
    q = daily.used_gb.quantile([.25, .5, .75, .9, .95, .99]).round(3).to_dict()
    summary = pd.DataFrame([{
        "users": int(daily.user_id.nunique()),
        "user_days": int(len(daily)),
        "median_gb": q.get(.5), "p75_gb": q.get(.75), "p90_gb": q.get(.9),
        "p95_gb": q.get(.95), "p99_gb": q.get(.99),
        "max_used_gb": round(daily.used_gb.max(), 3),
        "share_days_ge_50pct": round((daily.used_gb >= daily.limit_gb * .5).mean(), 3),
        "share_days_ge_80pct": round((daily.used_gb >= daily.limit_gb * .8).mean(), 3),
        "share_days_limit_hit": round(daily.limit_hit.fillna(0).mean(), 3),
        "share_days_with_ad_extension": round((daily.daily_limit > BASE * 1.01).mean(), 3),
        "max_limit_gb": round(daily.limit_gb.max(), 3),
        "max_ads_stacked": int(daily.ads_est.max()),
        "monthly_rows": int((traffic.monthly_limit > 0).sum()),
        "monthly_users": int(traffic.loc[traffic.monthly_limit > 0, "user_id"].nunique()),
    }])
    save(summary, "h2_traffic_summary.csv")
    save(daily.drop(columns=["user_id"]), "h2_traffic_userdays.csv")
    print("H2 summary:\n", summary.to_string())
    if (traffic.monthly_limit > 0).any():
        m = traffic[traffic.monthly_limit > 0].copy()
        m["used_gb"] = m.monthly_used / 1024 ** 3
        m["limit_gb"] = m.monthly_limit / 1024 ** 3
        save(m.drop(columns=["user_id"]), "h2_traffic_monthly.csv")
        print("H2 monthly:", m[["used_gb", "limit_gb"]].describe().to_string())


def h4(arch, sigs):
    errcols = [c for c in arch.columns if c.startswith("err_")]
    arch[errcols] = arch[errcols].fillna(0)
    cats = pd.DataFrame([{
        "category": c.replace("err_", ""),
        "archives_with_event": int((arch[c] > 0).sum()),
        "archives_pct": round((arch[c] > 0).mean() * 100, 1),
        "events_total": int(arch[c].sum()),
        "events_per_1k_lines": round(arch[c].sum() / arch.n_lines.sum() * 1000, 2),
    } for c in errcols]).sort_values("events_per_1k_lines", ascending=False)
    save(cats, "h4_error_categories.csv")

    paid = payer_set()
    arch = arch.copy()
    arch["segment"] = arch.user_id.astype(str).map(lambda u: "платящий" if u in paid else "бесплатный/триал")
    seg = arch.groupby("segment").agg(
        archives=("archive", "count"), users=("user_id", "nunique"),
        lines=("n_lines", "sum"), errors=("n_error_lines", "sum")).reset_index()
    seg["errors_per_1k_lines"] = (seg.errors / seg.lines * 1000).round(2)
    save(seg, "h4_error_rate_by_segment.csv")

    for key, name in (("os", "h4_error_rate_by_os.csv"), ("app_version", "h4_error_rate_by_version.csv")):
        g = arch.dropna(subset=[key]).groupby(key).agg(
            archives=("archive", "count"), lines=("n_lines", "sum"),
            errors=("n_error_lines", "sum")).reset_index()
        g["errors_per_1k_lines"] = (g.errors / g.lines * 1000).round(2)
        save(g.sort_values("archives", ascending=False), name)

    top = sigs.sort_values("count", ascending=False).head(50)
    save(top, "h4_top_signatures.csv")

    try:
        blocks = con().execute(f"""
            SELECT block_reason, type, count(*) n, count(DISTINCT user_id) users
            FROM {rel('user_blocks')} GROUP BY 1,2 ORDER BY n DESC
        """).fetchdf()
        save(blocks, "h4_user_blocks.csv")
        tasks = con().execute(f"""
            SELECT CASE WHEN error_msg IS NULL OR error_msg = '' THEN 'успех'
                        ELSE regexp_replace(error_msg, '[0-9]+', '<n>', 'g') END err,
                   count(*) n
            FROM {rel('task_history')} GROUP BY 1 ORDER BY n DESC
        """).fetchdf()
        save(tasks, "h4_task_history_errors.csv")
    except Exception as e:
        print("WARN: blocks/tasks:", e)

    print("\nH4 categories:\n", cats.to_string())
    print("\nH4 segment:\n", seg.to_string())


def h6(reward):
    reward = reward.copy()
    total = pd.DataFrame([{
        "users_with_reward_events": int((reward.reward_events > 0).sum()),
        "users_with_reward_shown": int((reward.reward_shown > 0).sum()),
        "reward_event_lines": int(reward.reward_events.sum()),
        "reward_shown_total": int(reward.reward_shown.sum()),
        "reward_fail_total": int(reward.reward_fail.sum()),
        "median_events_per_user": float(reward.loc[reward.reward_events > 0, "reward_events"].median()),
        "max_events_per_user": int(reward.reward_events.max()),
    }])
    save(total, "h6_reward_logs_summary.csv")
    print("\nH6 logs:\n", total.to_string())


def main():
    arch, traffic, reward, sigs = load()
    print(f"Архивов: {len(arch)}, строк: {int(arch.n_lines.sum()):,}")
    h2(traffic)
    h4(arch, sigs)
    h6(reward)
    print("\nГотово: H2/H4/H6 пересчитаны по полным логам.")


if __name__ == "__main__":
    main()
