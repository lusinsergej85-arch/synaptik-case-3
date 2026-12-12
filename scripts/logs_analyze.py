"""Анализ logs.zip через range-запросы без полной загрузки архива.

Извлекает отдельные вложенные архивы, распаковывает их в памяти и собирает:
- статистику трафика (TrafficLimitBloc);
- события rewarded-рекламы;
- категории ошибок из клиентских логов.
"""
import io
import json
import re
import struct
import sys
import time
import zipfile
import zlib
from pathlib import Path
from collections import Counter, defaultdict

import pandas as pd
import requests

PUBLIC_URL = "https://disk.yandex.ru/d/UYuFNCrHvWR3DQ"
API = "https://cloud-api.yandex.net/v1/disk/public/resources"
DOWNLOAD = API + "/download"
LOG_PATH = "/logs.zip"
OUT = str(Path(__file__).resolve().parents[1] / "data")
BUDGET_BYTES = 1_500_000_000

s = requests.Session()
s.headers.update({"User-Agent": "practice-analyst/1.0"})


def href():
    r = s.get(DOWNLOAD, params={"public_key": PUBLIC_URL, "path": LOG_PATH}, timeout=60)
    r.raise_for_status()
    return r.json()["href"]


URL = href()


def rng(a, b):
    r = s.get(URL, headers={"Range": f"bytes={a}-{b}"}, timeout=300)
    r.raise_for_status()
    return r.content


def zip_central_directory():
    r = s.get(URL, headers={"Range": "bytes=-300000"}, timeout=300)
    r.raise_for_status()
    tail = r.content
    size = int(r.headers["Content-Range"].split("/")[-1])
    i = tail.rfind(b"PK\x05\x06")
    loc = i - 20
    z64_off = struct.unpack("<Q", tail[loc + 8:loc + 16])[0]
    z = rng(z64_off, z64_off + 56)
    cd_size = struct.unpack("<Q", z[40:48])[0]
    cd_off = struct.unpack("<Q", z[48:56])[0]
    cd = rng(cd_off, cd_off + cd_size - 1)
    items = []
    p = 0
    while p + 46 <= len(cd) and cd[p:p + 4] == b"PK\x01\x02":
        nlen = struct.unpack("<H", cd[p + 28:p + 30])[0]
        elen = struct.unpack("<H", cd[p + 30:p + 32])[0]
        clen = struct.unpack("<H", cd[p + 32:p + 34])[0]
        usize = struct.unpack("<I", cd[p + 24:p + 28])[0]
        csize = struct.unpack("<I", cd[p + 20:p + 24])[0]
        lho = struct.unpack("<I", cd[p + 42:p + 46])[0]
        name = cd[p + 46:p + 46 + nlen].decode("utf-8", "replace")
        extra = cd[p + 46 + nlen:p + 46 + nlen + elen]
        q = 0
        while q + 4 <= len(extra):
            tag, sz = struct.unpack("<HH", extra[q:q + 4])
            data = extra[q + 4:q + 4 + sz]
            if tag == 0x0001:
                off = 0
                if usize == 0xFFFFFFFF and off + 8 <= len(data):
                    usize = struct.unpack("<Q", data[off:off + 8])[0]
                    off += 8
                if csize == 0xFFFFFFFF and off + 8 <= len(data):
                    csize = struct.unpack("<Q", data[off:off + 8])[0]
                    off += 8
                if lho == 0xFFFFFFFF and off + 8 <= len(data):
                    lho = struct.unpack("<Q", data[off:off + 8])[0]
                    off += 8
            q += 4 + sz
        p += 46 + nlen + elen + clen
        if name.endswith(".zip"):
            items.append({"name": name, "user_id": name.split("/")[1],
                          "lho": lho, "csize": csize})
    return items


MAX_ARCHIVE_MB = 60


def sample_archives(items, n, targets=None):
    items = [x for x in items if x["csize"] <= MAX_ARCHIVE_MB * 1e6]
    if targets:
        items = [x for x in items if x["user_id"] in targets]
    items = sorted(items, key=lambda x: x["csize"])
    if n >= len(items):
        sel = items
    else:
        step = (len(items) - 1) / (n - 1)
        idx = sorted({int(round(i * step)) for i in range(n)})
        sel = [items[i] for i in idx]
    out = []
    total = 0
    for it in sorted(sel, key=lambda x: x["csize"]):
        if out and total + it["csize"] > BUDGET_BYTES:
            continue
        out.append(it)
        total += it["csize"]
    return out, total


RE_TRAFFIC = re.compile(r"Traffic info changed:\s*(\d+)\s*bytes limit,\s*(\d+)\s*bytes used")
RE_SPENT = re.compile(r"spent=([\d.]+)\s*GB,\s*max=([\d.]+)")
RE_ENV = re.compile(r"Running on Os\.(\w+); OS version ([^;]+); App version ([^\s]+)")
RE_LIMITREACHED = re.compile(r"limitReached=(true|false)", re.I)
DAILY_LIMIT = 524288000
MONTHLY_LIMIT = 15 * 1024 ** 3

ERROR_CATS = {
    "timeout": ["timeout", "timed out", "deadline exceeded"],
    "dns": ["no such host", "name resolution", "dns lookup", "resolve"],
    "tls": ["tls", "handshake", "certificate", "x509"],
    "connection": ["connection refused", "connection reset", "connection ends", "broken pipe",
                   "no route", "network is unreachable", "eof", "i/o timeout"],
    "auth": ["unauthorized", "authentication", "auth failed", "invalid token", "401", "403"],
    "proxy": ["failed to process outbound", "proxy/freedom", "xray"],
    "app": ["exception", "unhandled", "fatal", "crash", "stacktrace", "null check"],
    "limit": ["quota", "limit reached", "traffic limit", "limitreached"],
    "update": ["required update"],
}
REWARD_SHOWN = ["ad shown", "reward granted", "user earned reward", "rewarded ad shown",
                "onuserearnedreward", "reward received", "grant reward"]
REWARD_FAIL = ["load failed", "failed to load", "show failed", "no fill", "not loaded"]


def categorize(line):
    low = line.lower()
    return [cat for cat, keys in ERROR_CATS.items() if any(k in low for k in keys)]


def is_error_line(line):
    low = line.lower()
    if "[e]" in low or " error " in low or low.startswith("error") or "exception" in low \
            or "fatal" in low or "unhandled" in low or "crash" in low:
        return True
    return any(k in low for k in ["failed", "timeout", "timed out", "connection refused",
                                   "connection reset", "no such host", "network is unreachable",
                                   "broken pipe", "i/o timeout", "deadline exceeded",
                                   "certificate"])


def process_archive(it):
    lh = rng(it["lho"], it["lho"] + 59)
    nlen = struct.unpack("<H", lh[26:28])[0]
    elen = struct.unpack("<H", lh[28:30])[0]
    start = it["lho"] + 30 + nlen + elen
    raw = rng(start, start + it["csize"] - 1)
    data = zlib.decompress(raw, -15)
    zf = zipfile.ZipFile(io.BytesIO(data))
    rec = {
        "user_id": it["user_id"], "archive": it["name"], "archive_mb": round(it["csize"] / 1e6, 2),
        "n_files": len(zf.namelist()), "n_lines": 0,
        "daily_limit": 0, "daily_used_max": 0, "monthly_limit": 0, "monthly_used_max": 0,
        "spent_gb_max": 0.0, "limit_reached_true": 0,
        "reward_shown": 0, "reward_fail": 0, "reward_events": 0,
        "n_error_lines": 0, "os": None, "app_version": None,
    }
    cats = Counter()
    err_samples = []
    for name in zf.namelist():
        try:
            text = zf.read(name).decode("utf-8", "replace")
        except Exception:
            continue
        for line in text.splitlines():
            rec["n_lines"] += 1
            if rec["os"] is None and "Running on Os." in line:
                m = RE_ENV.search(line)
                if m:
                    rec["os"], _, rec["app_version"] = m.group(1), m.group(2), m.group(3)
            for m in RE_TRAFFIC.finditer(line):
                lim, used = int(m.group(1)), int(m.group(2))
                if lim == DAILY_LIMIT:
                    rec["daily_limit"] = lim
                    rec["daily_used_max"] = max(rec["daily_used_max"], used)
                elif lim >= MONTHLY_LIMIT * 0.9:
                    rec["monthly_limit"] = max(rec["monthly_limit"], lim)
                    rec["monthly_used_max"] = max(rec["monthly_used_max"], used)
            for m in RE_SPENT.finditer(line):
                rec["spent_gb_max"] = max(rec["spent_gb_max"], float(m.group(1)))
            for m in RE_LIMITREACHED.finditer(line):
                if m.group(1).lower() == "true":
                    rec["limit_reached_true"] += 1
            low = line.lower()
            if "reward" in low:
                rec["reward_events"] += 1
                if any(k in low for k in REWARD_SHOWN):
                    rec["reward_shown"] += 1
                elif any(k in low for k in REWARD_FAIL):
                    rec["reward_fail"] += 1
            if is_error_line(line):
                rec["n_error_lines"] += 1
                for cat in categorize(line):
                    cats[cat] += 1
                if len(err_samples) < 40:
                    err_samples.append((it["user_id"], name.strip(), line[:400]))
    rec.update({f"err_{k}": v for k, v in cats.items()})
    return rec, err_samples


def main(n_sample=150, suffix="", target_file=None):
    import os
    items = zip_central_directory()
    targets = None
    if target_file and os.path.exists(target_file):
        targets = {str(x) for x in pd.read_csv(target_file)["user_id"].astype(str)}
        print(f"Целевых пользователей: {len(targets)}")
    sel, total = sample_archives(items, n_sample, targets)
    print(f"Всего архивов: {len(items)}. Выборка: {len(sel)} ({total/1e6:.0f} MB)")
    rows, errors = [], []
    t0 = time.time()
    for i, it in enumerate(sel, 1):
        try:
            rec, errs = process_archive(it)
            rows.append(rec)
            errors.extend(errs)
        except Exception as e:
            print(f"  [{i}] {it['name']} ERROR {str(e)[:120]}")
        if i % 10 == 0 or i == len(sel):
            print(f"  [{i}/{len(sel)}] {time.time()-t0:.0f}s")
    df = pd.DataFrame(rows)
    df.to_csv(OUT + f"/logs_archives{suffix}.csv", index=False)
    pd.DataFrame(errors, columns=["user_id", "file", "line"]).to_csv(
        OUT + f"/logs_error_samples{suffix}.csv", index=False)
    print(df.describe().to_string())
    print("Сохранено:", OUT + f"/logs_archives{suffix}.csv")


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 150
    suffix = sys.argv[2] if len(sys.argv) > 2 else ""
    target_file = sys.argv[3] if len(sys.argv) > 3 else None
    main(n, suffix, target_file)
