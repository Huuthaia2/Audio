# Lấy LƯỢT ĐỌC ("1,580 次閱讀") của từng truyện nguồn fsnovel (Truyện/6-fsnovel) để web sắp xếp "Đọc nhiều".
# fsnovel không có lượt thích; trang danh sách cũng không hiện lượt đọc ⇒ phải mở từng trang truyện.
# - Link truyện lấy từ dòng "Nguồn :" ở đầu file gốc (alicesw/fsnovel.com/downloaded/...), id khớp index.json
# - Kết quả: Truyện/6-fsnovel/views.json = {"<id>": [lượt đọc, "ngày lấy"]}; update_index.py đọc file này
# - Chạy lại: chỉ lấy truyện chưa có / lấy đã quá --days ngày (mặc định 7). --all = lấy lại hết
# - Lưu dần mỗi 100 truyện ⇒ tắt giữa chừng chạy lại sẽ làm tiếp
import os
import re
import sys
import json
import time
import argparse
import threading
import urllib.request
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(HERE))
ALICE_DIR = (os.environ.get("KHO_ALICE_DIR") or os.path.join(os.path.dirname(ROOT_DIR), "alicesw"))
FS_DIR = os.path.join(ROOT_DIR, "Truyện", "6-fsnovel")
OUT = os.path.join(FS_DIR, "views.json")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
VIEWS_RE = re.compile(r'class="article-views"[^>]*>\s*([\d.,]+)\s*(萬|万)?\s*次')


def source_url(rel):
    try:
        with open(os.path.join(ALICE_DIR, rel), encoding="utf-8", errors="replace") as f:
            head = f.read(2000)
    except OSError:
        return ""
    m = re.search(r"^\s*Nguồn\s*:\s*(\S+)", head, re.M)
    return m.group(1) if m else ""


def fetch_views(url, delay):
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://fsnovel.com"})
            with urllib.request.urlopen(req, timeout=30) as r:
                html = r.read().decode("utf-8", "replace")
            time.sleep(delay)
            m = VIEWS_RE.search(html)
            if not m:
                return None
            n = float(m.group(1).replace(",", ""))
            return int(n * 10000) if m.group(2) else int(n)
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
    ap.add_argument("--days", type=int, default=7, help="lấy lại truyện đã lấy quá N ngày")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--delay", type=float, default=0.5, help="nghỉ sau mỗi trang (mỗi luồng)")
    a = ap.parse_args()

    with open(os.path.join(FS_DIR, "index.json"), encoding="utf-8") as f:
        idx = json.load(f)
    try:
        with open(OUT, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {}
    data = {k: v for k, v in data.items() if k in idx}  # truyện đã bỏ khỏi web ⇒ bỏ luôn
    old = (date.today() - timedelta(days=a.days)).isoformat()
    todo = [nid for nid in idx if a.all or nid not in data or data[nid][1] < old]
    print(f"fsnovel: {len(idx)} truyện | đã có lượt đọc {len(data)} | cần lấy {len(todo)}")

    lock, done, fail, today = threading.Lock(), 0, 0, date.today().isoformat()

    def job(nid):
        url = source_url(idx[nid]["file"])
        return nid, (fetch_views(url, a.delay) if url else None)

    with ThreadPoolExecutor(a.threads) as ex:
        for fut in as_completed([ex.submit(job, n) for n in todo]):
            nid, v = fut.result()
            with lock:
                done += 1
                if v is None:
                    fail += 1
                else:
                    data[nid] = [v, today]
                if done % 100 == 0 or done == len(todo):
                    save(data)
                    print(f"  {done}/{len(todo)} | lỗi {fail}", flush=True)
    save(data)
    print(f"[OK] lượt đọc fsnovel: {len(data)}/{len(idx)} truyện | lỗi {fail} ⇒ {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
