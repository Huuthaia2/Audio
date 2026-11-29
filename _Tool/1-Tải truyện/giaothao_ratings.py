# Lấy ĐIỂM ĐÁNH GIÁ ("Điểm 3.2 / 5 trên 5 đánh giá") của từng truyện nguồn truyencogiaothao để web sắp xếp "Đánh giá cao".
# Trang này không có lượt đọc / lượt thích ⇒ chỉ có điểm sao + số người đánh giá.
# - Truyện = file trong Truyện/2-truyencogiaothao/<thể loại>/<slug>-<số chương>.txt ⇒ link /truyen/<slug>/
# - Kết quả: _Tool/2-Cập nhật web/giaothao_ratings.json = {"<slug>": [điểm, số đánh giá, "ngày lấy"]}; update_index.py đọc file này
# - Chạy lại: chỉ lấy truyện chưa có / lấy đã quá --days ngày (mặc định 30). --all = lấy lại hết. Lưu dần mỗi 100 truyện
import os
import re
import sys
import json
import time
import argparse
import threading
import urllib.request
import urllib.error
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(HERE))
STORY_DIR = os.path.join(ROOT_DIR, "Truyện", "2-truyencogiaothao")
OUT = os.path.join(os.path.dirname(HERE), "2-Cập nhật web", "giaothao_ratings.json")
BASE = "https://truyencogiaothaox.net/truyen/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
AVG_RE = re.compile(r'id="averagerate"[^>]*>\s*([\d.]+)')
CNT_RE = re.compile(r'id="countrate"[^>]*>\s*(\d+)')


def slug_of(name):
    """Cùng cách update_index.py tra giaothao_meta.json"""
    return re.sub(r"-\d+\.txt$", "", name)


def all_slugs():
    out = set()
    for d in os.listdir(STORY_DIR):
        p = os.path.join(STORY_DIR, d)
        if os.path.isdir(p):
            out |= {slug_of(n) for n in os.listdir(p) if n.endswith(".txt")}
    return sorted(out)


def fetch(slug, delay):
    """⇒ (điểm, số đánh giá); trang không có khối đánh giá ⇒ (0, 0); lỗi mạng / 404 ⇒ None"""
    url = BASE + slug.lstrip("_") + "/"
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                html = r.read().decode("utf-8", "replace")
            time.sleep(delay)
            a, c = AVG_RE.search(html), CNT_RE.search(html)
            return (float(a.group(1)) if a else 0.0, int(c.group(1)) if c else 0)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(5 * (i + 1))
        except Exception:
            time.sleep(5 * (i + 1))
    return None


def save(data):
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    os.replace(tmp, OUT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="lấy lại hết")
    ap.add_argument("--days", type=int, default=30, help="lấy lại truyện đã lấy quá N ngày")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--delay", type=float, default=0.5, help="nghỉ sau mỗi trang (mỗi luồng)")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    slugs = all_slugs()
    try:
        with open(OUT, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {}
    data = {k: v for k, v in data.items() if k in set(slugs)}
    old = (date.today() - timedelta(days=a.days)).isoformat()
    todo = [s for s in slugs if a.all or s not in data or data[s][2] < old]
    print(f"truyencogiaothao: {len(slugs)} truyện | đã có đánh giá {len(data)} | cần lấy {len(todo)}", flush=True)

    lock, done, fail, today = threading.Lock(), 0, 0, date.today().isoformat()
    with ThreadPoolExecutor(a.threads) as ex:
        futs = {ex.submit(fetch, s, a.delay): s for s in todo}
        for fut in as_completed(futs):
            s, r = futs[fut], fut.result()
            with lock:
                done += 1
                if r is None:
                    fail += 1
                else:
                    data[s] = [r[0], r[1], today]
                if done % 100 == 0 or done == len(todo):
                    save(data)
                    print(f"  {done}/{len(todo)} | lỗi {fail}", flush=True)
    save(data)
    rated = sum(1 for v in data.values() if v[1])
    print(f"[OK] đánh giá truyencogiaothao: {len(data)}/{len(slugs)} truyện ({rated} truyện có người đánh giá) | lỗi {fail}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
