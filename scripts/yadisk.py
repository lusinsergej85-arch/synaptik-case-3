import io
import json
import os
import tempfile
import time
import urllib.parse
from pathlib import Path

import requests

PUBLIC_URL = "https://disk.yandex.ru/d/UYuFNCrHvWR3DQ"
API = "https://cloud-api.yandex.net/v1/disk/public/resources"
DOWNLOAD_API = API + "/download"

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
TEMP_DIR = Path(os.environ.get("SYNAPTIK_TMP", Path(tempfile.gettempdir()) / "synaptik_tmp"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)

_session = requests.Session()
_session.headers.update({"User-Agent": "practice-analyst/1.0"})


def _pk():
    return urllib.parse.quote(PUBLIC_URL, safe="")


def list_dir(path="/", limit=1000):
    params = {
        "public_key": PUBLIC_URL,
        "path": path,
        "limit": limit,
        "fields": "_embedded.items.name,_embedded.items.path,_embedded.items.type,_embedded.items.size,_embedded.total",
    }
    r = _session.get(API, params=params, timeout=60)
    r.raise_for_status()
    return r.json()


def all_items(path="/"):
    data = list_dir(path)
    return data["_embedded"]["items"]


def _href(path, retries=5):
    for attempt in range(retries):
        r = _session.get(DOWNLOAD_API, params={"public_key": PUBLIC_URL, "path": path}, timeout=60)
        if r.status_code == 200:
            return r.json()["href"]
        time.sleep(1 + attempt)
    r.raise_for_status()


def read_range(path, start, end):
    href = _href(path)
    headers = {"Range": f"bytes={start}-{end}"}
    r = _session.get(href, headers=headers, timeout=120)
    r.raise_for_status()
    return r.content


def download(path, dest=None, chunk=1 << 20, progress=False):
    dest = Path(dest) if dest else TEMP_DIR / path.strip("/").replace("/", "__")
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    href = _href(path)
    with _session.get(href, stream=True, timeout=120) as r:
        r.raise_for_status()
        total = int(r.headers.get("Content-Length", 0))
        done = 0
        tmp = dest.with_suffix(dest.suffix + ".part")
        with open(tmp, "wb") as f:
            for block in r.iter_content(chunk):
                if not block:
                    continue
                f.write(block)
                done += len(block)
                if progress and total:
                    print(f"\r  {path}: {done/1e6:.1f}/{total/1e6:.1f} MB", end="")
        tmp.replace(dest)
    if progress:
        print()
    return dest


def stream_lines(path, encoding="utf-8"):
    href = _href(path)
    with _session.get(href, stream=True, timeout=120) as r:
        r.raise_for_status()
        r.raw.decode_content = True
        for raw in r.iter_lines(decode_unicode=False):
            if raw:
                yield raw.decode(encoding, "replace")


def read_text(path, encoding="utf-8-sig"):
    href = _href(path)
    r = _session.get(href, timeout=120)
    r.raise_for_status()
    return r.content.decode(encoding, "replace")


if __name__ == "__main__":
    for it in all_items():
        print(it["type"], it.get("size"), it["path"])
