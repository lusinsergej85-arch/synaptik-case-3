"""Извлекает event-level записи о трафике и rewarded-рекламе из логов
тех пользователей, у которых в агрегатах уже обнаружены данные о лимите.
Не загружает logs.zip целиком: только архивы нужных пользователей.
"""
import io
import re
import struct
import zipfile
import zlib

import pandas as pd

import logs_analyze as L

OUT = L.OUT
RE_TRAFFIC = L.RE_TRAFFIC
RE_SPENT = L.RE_SPENT
RE_TS = re.compile(r"(\d{4}-\d{2}-\d{2}[T ][\d:.]+)")


def target_users():
    frames = []
    for f in ("/logs_archives.csv", "/logs_archives_free.csv"):
        try:
            frames.append(pd.read_csv(OUT + f))
        except FileNotFoundError:
            pass
    df = pd.concat(frames)
    users = set(df.loc[df.daily_used_max > 0, "user_id"].astype(str))
    return users


def process(it):
    lh = L.rng(it["lho"], it["lho"] + 59)
    nlen = struct.unpack("<H", lh[26:28])[0]
    elen = struct.unpack("<H", lh[28:30])[0]
    start = it["lho"] + 30 + nlen + elen
    raw = L.rng(start, start + it["csize"] - 1)
    zf = zipfile.ZipFile(io.BytesIO(zlib.decompress(raw, -15)))
    traffic, rewards = [], []
    for name in zf.namelist():
        try:
            text = zf.read(name).decode("utf-8", "replace")
        except Exception:
            continue
        for line in text.splitlines():
            m = RE_TRAFFIC.search(line)
            if m:
                lim, used = int(m.group(1)), int(m.group(2))
                if lim == 524288000:
                    kind = "daily"
                elif lim >= 15 * 1024 ** 3 * 0.9:
                    kind = "monthly"
                else:
                    kind = f"other_{lim}"
                ts = RE_TS.search(line)
                traffic.append((it["user_id"], it["name"], name.strip(),
                                ts.group(1) if ts else "", kind, lim, used,
                                round(used / 1024 ** 3, 4),
                                round(lim / 1024 ** 3, 4),
                                int("limitReached=true" in line.lower())))
            if "reward" in line.lower() and ("shown" in line.lower() or "earned" in line.lower()
                                             or "grant" in line.lower()):
                ts = RE_TS.search(line)
                rewards.append((it["user_id"], ts.group(1) if ts else "", line[:200]))
    return traffic, rewards


def main():
    items = {i["name"]: i for i in L.zip_central_directory()}
    users = target_users()
    targets = [i for i in items.values() if i["user_id"] in users]
    targets.sort(key=lambda x: x["csize"])
    total = sum(i["csize"] for i in targets)
    print(f"Пользователей с трафиком: {len(users)}; архивов: {len(targets)} ({total/1e6:.0f} MB)")
    trows, rrows = [], []
    for i, it in enumerate(targets, 1):
        try:
            t, r = process(it)
            trows.extend(t)
            rrows.extend(r)
        except Exception as e:
            print(f"  ERROR {it['name']}: {str(e)[:100]}")
        if i % 10 == 0 or i == len(targets):
            print(f"  [{i}/{len(targets)}]")
    pd.DataFrame(trows, columns=["user_id", "archive", "file", "ts", "kind",
                                 "limit_bytes", "used_bytes", "used_gb", "limit_gb",
                                 "limit_reached"]).to_csv(OUT + "/traffic_events.csv", index=False)
    pd.DataFrame(rrows, columns=["user_id", "ts", "line"]).to_csv(OUT + "/reward_events.csv", index=False)
    print("traffic events:", len(trows), "reward events:", len(rrows))


if __name__ == "__main__":
    main()
