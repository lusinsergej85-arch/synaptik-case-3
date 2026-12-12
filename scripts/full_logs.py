"""Полный прогон всех архивов logs.zip (926 шт.) через HTTP Range.

Не сохраняет logs.zip целиком. Для крупных вложенных архивов использует
временные файлы (deflate и zip) и удаляет их сразу после обработки.

Результаты:
- data/logs_archives_all.csv       — агрегаты по каждому архиву (внутренний, с user_id)
- work/traffic_userdays_all.csv    — user-day трафик (внутренний)
- work/reward_by_user_all.csv      — reward-события по пользователям (внутренний)
- work/error_signatures_all.csv    — нормализованные сигнатуры ошибок
- work/failed_archives.csv         — архивы, которые не удалось обработать
"""
import io
import re
import struct
import time
import zipfile
import zlib
from collections import Counter
from pathlib import Path

import pandas as pd

import logs_analyze as L

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data"
WORK = ROOT / "work"
OUT.mkdir(exist_ok=True)
WORK.mkdir(exist_ok=True)

MAX_MEM_ARCHIVE = 60_000_000
CHUNK = 32 * 1024 * 1024
RE_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})")
DAILY = 524288000
MONTHLY = 15 * 1024 ** 3


def norm(line):
    x = re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27,}", "<uuid>", line, flags=re.I)
    x = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?", "<ip>", x)
    x = re.sub(r"\b\d{4}-\d{2}-\d{2}[T ][\d:.]+", "<ts>", x)
    x = re.sub(r"\b\d+\b", "<n>", x)
    return re.sub(r"\s+", " ", x).strip()[:200]


def fetch_to_file(a, b, path):
    pos = a
    with open(path, "wb") as f:
        while pos <= b:
            end = min(pos + CHUNK - 1, b)
            r = L.s.get(L.URL, headers={"Range": f"bytes={pos}-{end}"},
                        stream=True, timeout=600)
            r.raise_for_status()
            for block in r.iter_content(1 << 20):
                if block:
                    f.write(block)
            pos = end + 1


def inflate_to_file(src, dst):
    d = zlib.decompressobj(-15)
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        while True:
            chunk = fi.read(1 << 20)
            if not chunk:
                break
            fo.write(d.decompress(chunk))
        fo.write(d.flush())


def open_archive(it):
    """Возвращает (ZipFile, список временных файлов)."""
    lh = L.rng(it["lho"], it["lho"] + 59)
    nlen = struct.unpack("<H", lh[26:28])[0]
    elen = struct.unpack("<H", lh[28:30])[0]
    start = it["lho"] + 30 + nlen + elen
    tag = f"{it['user_id']}_{Path(it['name']).stem}"
    if it["csize"] <= MAX_MEM_ARCHIVE:
        raw = L.rng(start, start + it["csize"] - 1)
        return zipfile.ZipFile(io.BytesIO(zlib.decompress(raw, -15))), []
    comp = WORK / f"{tag}.deflate"
    zpath = WORK / f"{tag}.zip"
    fetch_to_file(start, start + it["csize"] - 1, comp)
    inflate_to_file(comp, zpath)
    return zipfile.ZipFile(zpath), [comp, zpath]


def process_archive(it):
    zf, temps = open_archive(it)
    rec = {
        "user_id": it["user_id"], "archive": it["name"],
        "archive_mb": round(it["csize"] / 1e6, 2),
        "n_files": len(zf.namelist()), "n_lines": 0,
        "traffic_events": 0, "spent_gb_max": 0.0, "limit_reached_true": 0,
        "reward_shown": 0, "reward_fail": 0, "reward_events": 0,
        "n_error_lines": 0, "os": None, "app_version": None,
    }
    cats = Counter()
    sigs = Counter()
    traffic = {}
    reward_dates = set()
    err_samples = []
    try:
        for name in zf.namelist():
            try:
                with zf.open(name) as fh:
                    for line in io.TextIOWrapper(fh, encoding="utf-8", errors="replace"):
                        rec["n_lines"] += 1
                        if rec["os"] is None and "Running on Os." in line:
                            m = L.RE_ENV.search(line)
                            if m:
                                rec["os"], _, rec["app_version"] = m.group(1), m.group(2), m.group(3)
                        for m in L.RE_TRAFFIC.finditer(line):
                            lim, used = int(m.group(1)), int(m.group(2))
                            rec["traffic_events"] += 1
                            dm = RE_DATE.search(line)
                            date = dm.group(1) if dm else "unknown"
                            d = traffic.setdefault(date, {
                                "daily_limit": 0, "daily_used": 0,
                                "monthly_limit": 0, "monthly_used": 0,
                                "events": 0, "limit_hit": 0,
                            })
                            d["events"] += 1
                            if lim < 5_000_000_000:
                                d["daily_limit"] = max(d["daily_limit"], lim)
                                d["daily_used"] = max(d["daily_used"], used)
                                if used >= lim * 0.99:
                                    d["limit_hit"] = 1
                            elif lim >= MONTHLY * 0.9:
                                d["monthly_limit"] = max(d["monthly_limit"], lim)
                                d["monthly_used"] = max(d["monthly_used"], used)
                        for m in L.RE_SPENT.finditer(line):
                            rec["spent_gb_max"] = max(rec["spent_gb_max"], float(m.group(1)))
                        for m in L.RE_LIMITREACHED.finditer(line):
                            if m.group(1).lower() == "true":
                                rec["limit_reached_true"] += 1
                        low = line.lower()
                        if "reward" in low:
                            rec["reward_events"] += 1
                            dm = RE_DATE.search(line)
                            if dm:
                                reward_dates.add(dm.group(1))
                            if any(k in low for k in L.REWARD_SHOWN):
                                rec["reward_shown"] += 1
                            elif any(k in low for k in L.REWARD_FAIL):
                                rec["reward_fail"] += 1
                        if L.is_error_line(line):
                            rec["n_error_lines"] += 1
                            for cat in L.categorize(line):
                                cats[cat] += 1
                            sigs[norm(line)] += 1
                            if len(err_samples) < 20:
                                err_samples.append((it["user_id"], name.strip(), line[:400]))
            except Exception:
                continue
    finally:
        zf.close()
        for p in temps:
            try:
                p.unlink()
            except OSError:
                pass
    rec.update({f"err_{k}": v for k, v in cats.items()})
    rows = []
    for date, d in traffic.items():
        rows.append({"user_id": it["user_id"], "date": date, **d})
    reward = {
        "user_id": it["user_id"],
        "reward_shown": rec["reward_shown"],
        "reward_fail": rec["reward_fail"],
        "reward_events": rec["reward_events"],
        "reward_days": len(reward_dates),
    }
    return rec, err_samples, rows, sigs, reward


def main(limit=None):
    items = L.zip_central_directory()
    if limit:
        items = items[:limit]
    total = sum(i["csize"] for i in items)
    print(f"Архивов: {len(items)}, объём: {total/1e9:.2f} GB")
    rows, errors, failed = [], [], []
    traffic = {}
    reward_by_user = {}
    sigs = Counter()
    t0 = time.time()
    items = sorted(items, key=lambda x: x["csize"])
    for i, it in enumerate(items, 1):
        try:
            rec, errs, trows, ss, rew = process_archive(it)
            rows.append(rec)
            errors.extend(errs)
            sigs.update(ss)
            for r in trows:
                key = (r["user_id"], r["date"])
                prev = traffic.get(key)
                if prev is None:
                    traffic[key] = r
                else:
                    prev["daily_limit"] = max(prev["daily_limit"], r["daily_limit"])
                    prev["daily_used"] = max(prev["daily_used"], r["daily_used"])
                    prev["monthly_limit"] = max(prev["monthly_limit"], r["monthly_limit"])
                    prev["monthly_used"] = max(prev["monthly_used"], r["monthly_used"])
                    prev["events"] += r["events"]
                    prev["limit_hit"] = max(prev["limit_hit"], r["limit_hit"])
            u = it["user_id"]
            agg = reward_by_user.setdefault(u, {"user_id": u, "reward_shown": 0,
                                                "reward_fail": 0, "reward_events": 0,
                                                "reward_days": 0})
            for k in ("reward_shown", "reward_fail", "reward_events"):
                agg[k] += rew[k]
            agg["reward_days"] = max(agg["reward_days"], rew["reward_days"])
        except Exception as e:
            failed.append({"archive": it["name"], "user_id": it["user_id"],
                           "csize": it["csize"], "error": str(e)[:300]})
            print(f"  [{i}] ERROR {it['name']}: {str(e)[:120]}", flush=True)
        if i % 10 == 0 or i == len(items):
            el = time.time() - t0
            done = sum(x["csize"] for x in items[:i])
            eta = el / done * (total - done) if done else 0
            print(f"  [{i}/{len(items)}] {el/60:.1f} мин, осталось ~{eta/60:.1f} мин",
                  flush=True)
    pd.DataFrame(rows).to_csv(WORK / "logs_archives_all.csv", index=False)
    pd.DataFrame(traffic.values()).to_csv(WORK / "traffic_userdays_all.csv", index=False)
    pd.DataFrame(reward_by_user.values()).to_csv(WORK / "reward_by_user_all.csv", index=False)
    pd.DataFrame(sigs.most_common(), columns=["signature", "count"]).to_csv(
        WORK / "error_signatures_all.csv", index=False)
    pd.DataFrame(failed).to_csv(WORK / "failed_archives.csv", index=False)
    pd.DataFrame(errors, columns=["user_id", "file", "line"]).to_csv(
        WORK / "logs_error_samples_all.csv", index=False)
    print(f"Готово. Архивов обработано: {len(rows)}, ошибок: {len(failed)}")
    print("Сохранено в data/ и work/")


if __name__ == "__main__":
    import sys
    main(int(sys.argv[1]) if len(sys.argv) > 1 else None)
