"""Дополнительные проверки к заданию:
1) сколько времени пользователь проводит на бесплатном тарифе до покупки;
2) есть ли в логах месячный лимит 15 ГБ;
3) какие косвенные признаки устройства/аккаунта встречаются в логах.
"""
import io
import re
import struct
import zipfile
import zlib

import pandas as pd

from tables import con, rel, save


def duration_analysis():
    c = con()
    U = rel("users")
    O = rel("orders")
    df = c.execute(f"""
        WITH first_paid AS (
            SELECT user_id, min(created_at) AS first_paid
            FROM {O}
            WHERE status = 'paid' AND trial <> 't'
            GROUP BY 1
        )
        SELECT u.id, u.created_at AS reg, u.trial_used_at AS trial,
               u.deleted_at AS deleted, fp.first_paid
        FROM {U} u LEFT JOIN first_paid fp ON fp.user_id = u.id
    """).fetchdf()
    df["reg"] = pd.to_datetime(df.reg, errors="coerce")
    df["trial"] = pd.to_datetime(df.trial, errors="coerce")
    df["first_paid"] = pd.to_datetime(df.first_paid, errors="coerce")
    df["has_trial"] = df.trial > pd.Timestamp("2000-01-01")
    df["paid"] = df.first_paid.notna()

    trial_buyers = df[df.has_trial & df.paid].copy()
    trial_buyers["free_before_trial_d"] = ((trial_buyers.trial - trial_buyers.reg).dt.total_seconds() / 86400).clip(lower=0)
    trial_buyers["trial_to_paid_d"] = (trial_buyers.first_paid - trial_buyers.trial).dt.total_seconds() / 86400

    direct = df[~df.has_trial & df.paid].copy()
    direct["free_before_purchase_d"] = ((direct.first_paid - direct.reg).dt.total_seconds() / 86400).clip(lower=0)

    def buckets(s, edges, labels):
        return pd.cut(s, bins=edges, labels=labels, right=False).value_counts().sort_index()

    edges = [-1e9, 1, 3, 7, 30, 90, 1e9]
    labels = ["0-1 день", "1-3 дня", "3-7 дней", "7-30 дней", "30-90 дней", "90+ дней"]

    out = pd.DataFrame({
        "metric": [
            "direct_buyers", "median_free_before_purchase_d", "p25_free_before_purchase_d",
            "p75_free_before_purchase_d", "p90_free_before_purchase_d", "max_free_before_purchase_d",
            "trial_buyers", "median_free_before_trial_d", "median_trial_to_paid_d",
            "trial_no_purchase", "median_trial_to_delete_no_purchase_d",
        ],
        "value": [
            len(direct), round(direct.free_before_purchase_d.median(), 2),
            round(direct.free_before_purchase_d.quantile(.25), 2),
            round(direct.free_before_purchase_d.quantile(.75), 2),
            round(direct.free_before_purchase_d.quantile(.90), 2),
            round(direct.free_before_purchase_d.max(), 2),
            len(trial_buyers), round(trial_buyers.free_before_trial_d.median(), 2),
            round(trial_buyers.trial_to_paid_d.median(), 2),
            int((df.has_trial & ~df.paid).sum()),
            round(((df[df.has_trial & ~df.paid].deleted - df[df.has_trial & ~df.paid].trial)
                   .dt.total_seconds() / 86400).median(), 2),
        ],
    })
    save(out, "h3_free_duration_summary.csv")

    b1 = buckets(direct.free_before_purchase_d, edges, labels).rename("direct_users").reset_index()
    b1.columns = ["bucket", "users"]
    b1["pct"] = (b1.users / len(direct) * 100).round(2)
    b1["cohort"] = "купили без триала: регистрация → оплата"
    b2 = buckets(trial_buyers.free_before_trial_d, edges, labels).rename("users").reset_index()
    b2.columns = ["bucket", "users"]
    b2["pct"] = (b2.users / len(trial_buyers) * 100).round(2)
    b2["cohort"] = "с триалом: регистрация → старт триала"
    res = pd.concat([b1, b2])[["cohort", "bucket", "users", "pct"]]
    save(res, "h3_free_duration_buckets.csv")
    print("=== Длительность на free до покупки ===")
    print(out.to_string(index=False))
    print(res.to_string(index=False))


MONTH_RE = re.compile(r"(?i)(monthly|month|месяц|16106127360|15[\s.,]*gb|15[\s.,]*гб|"
                      r"monthlyLimit|month.*limit|limit.*month)")
DEV_RE = re.compile(r"(?i)(android[_ ]?id|advertising[_ ]?id|advert_id|install[_ ]?id|device[_ ]?id|"
                    r"idfv|gaid|appmetrica|device_identifier|hardware[_ ]?id)")


def logs_extra():
    import logs_analyze as L
    items = L.zip_central_directory()
    ev = pd.read_csv("data/traffic_events.csv")
    users = set(ev.user_id.astype(str))
    targets = [i for i in items if i["user_id"] in users]
    targets.sort(key=lambda x: x["csize"])
    budget, sel = 0, []
    for it in targets:
        if budget + it["csize"] > 300e6:
            continue
        sel.append(it)
        budget += it["csize"]
    print(f"Проверяю {len(sel)} архивов ({budget/1e6:.0f} MB) на месячный лимит и device-id")
    month_lines, dev_lines = [], []
    for it in sel:
        try:
            lh = L.rng(it["lho"], it["lho"] + 59)
            nlen = struct.unpack("<H", lh[26:28])[0]
            elen = struct.unpack("<H", lh[28:30])[0]
            start = it["lho"] + 30 + nlen + elen
            raw = L.rng(start, start + it["csize"] - 1)
            zf = zipfile.ZipFile(io.BytesIO(zlib.decompress(raw, -15)))
            for name in zf.namelist():
                try:
                    text = zf.read(name).decode("utf-8", "replace")
                except Exception:
                    continue
                for line in text.splitlines():
                    if MONTH_RE.search(line) and "Traffic" not in line:
                        month_lines.append((it["user_id"], name.strip(), line[:300]))
                    if DEV_RE.search(line):
                        dev_lines.append((it["user_id"], name.strip(), line[:300]))
        except Exception as e:
            print("  ERR", it["name"], str(e)[:80])
    mdf = pd.DataFrame(month_lines, columns=["user_id", "file", "line"]).drop_duplicates()
    ddf = pd.DataFrame(dev_lines, columns=["user_id", "file", "line"]).drop_duplicates()
    save(mdf.head(500), "h2_monthly_limit_evidence.csv")
    save(ddf.head(500), "h1_log_device_id_samples.csv")
    print("строк про месяц:", len(mdf), "| уникальных сигнатур:",
          mdf.line.str.replace(r"\d+", "<n>", regex=True).nunique() if len(mdf) else 0)
    print("строк с device-id:", len(ddf))
    if len(mdf):
        print(mdf.line.str.replace(r"\d+", "<n>", regex=True).value_counts().head(10).to_string())
    if len(ddf):
        print(ddf.line.str.replace(r"\d+", "<n>", regex=True).value_counts().head(10).to_string())


if __name__ == "__main__":
    duration_analysis()
    logs_extra()
