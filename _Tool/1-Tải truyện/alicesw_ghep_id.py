# Ghép truyện alicesw đã tải hồi WEB CŨ (ID /novel/<id>.html) với truyện trên WEB MỚI (/books/<book_no>, đổi 2026-11-22).
# Web mới đổi hết ID, không còn link cũ ⇒ phải ghép theo NỘI DUNG (anh Thai chốt 2026-11-29):
#   1. Lấy cả danh sách từ khoá 母子 qua API (~4100 truyện; lọc đúng tag 母子 chỉ ~2200) (số chương, số chữ, lượt xem, lượt thích...)
#   2. Mỗi truyện cũ (đọc bản gốc chữ Hán ở alicesw/downloaded/origin) ⇒ ứng viên: số chữ web ≈ số ký tự bản gốc
#      (đo được: lệch < 1%), số chương bằng (truyện chưa xong thì web ≥ bản cũ)
#   3. Xác minh từng ứng viên bằng danh sách chương (tên chương + số chữ từng chương); truyện 1 chương / chưa chắc
#      ⇒ so đoạn mở đầu chương 1
# Kết quả: alicesw/downloaded/_book_map.json {"old_to_no": {ID cũ: book_no}, "unmatched": [...]} — downloader dùng để
# không tải lại truyện đã có + tải chương mới cho đúng truyện cũ (giữ ID cũ ⇒ không mất lịch sử nghe trên web).
# Ghi kèm số lượt xem / lượt thích: _Tool/2-Cập nhật web/alicesw_stats.json (update_index.py đưa vào stories.json).
# Chạy lại được bất cứ lúc nào: danh sách chương đã tải nằm ở _book_map_cache.json ⇒ lần sau chỉ hỏi truyện chưa ghép.
#   python alicesw_ghep_id.py [--limit N] [--khong-tai-danh-sach]
import os
import re
import sys
import json
import time
import argparse
from difflib import SequenceMatcher

TOOL_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(TOOL_DIR))
ALICE_DIR = os.path.join(os.path.dirname(ROOT_DIR), "alicesw")
OUT = os.path.join(ALICE_DIR, "downloaded")
MAP_FILE = os.path.join(OUT, "_book_map.json")
CACHE_FILE = os.path.join(OUT, "_book_map_cache.json")
CATALOG_FILE = os.path.join(OUT, "_catalog.json")
STATS_FILE = os.path.join(os.path.dirname(TOOL_DIR), "2-Cập nhật web", "alicesw_stats.json")
TAG = "母子"
SEP_CHAPTER = "\n\n" + "─" * 50 + "\n"
MAX_CAND = 4  # tối đa ứng viên xác minh cho 1 truyện cũ

sys.path.insert(0, ALICE_DIR)


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    for _ in range(20):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.25)
    os.replace(tmp, path)


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return default


def han(s):
    return re.sub(r"[^一-鿿]", "", s)


def nospace_len(s):
    return len(re.sub(r"\s", "", s))


def norm_title(t):
    """Tên chương ⇒ chỉ chữ Hán, bỏ "第12章" ở đầu (2 bên hay đánh số khác nhau)"""
    t = re.sub(r"^\s*第\s*[0-9零一二三四五六七八九十百千两]+\s*[章节回]", "", t)
    return han(t)


def read_old():
    """{ID cũ: {n, end, titles, wc: [số ký tự từng chương], chars, ch1}} từ bản gốc. Trùng ID ⇒ bản _end / nhiều chương hơn."""
    old = {}
    odir = os.path.join(OUT, "origin")
    for fn in os.listdir(odir):
        if "_origin" not in fn or not fn.endswith(".txt"):
            continue
        with open(os.path.join(odir, fn), encoding="utf-8", errors="replace") as f:
            t = f.read()
        m = re.search(r"alicesw\.com/novel/(\d+)", t[:2000])
        if not m:
            continue
        titles, wc, ch1 = [], [], ""
        for i, c in enumerate(t.split(SEP_CHAPTER)[1:]):
            first, _, rest = c.partition("\n")
            rest = re.sub(r"^─+\n", "", rest.lstrip("\n"))  # origin: dòng ──── dưới tên chương
            titles.append(first.strip())
            wc.append(nospace_len(rest))
            if i == 0:
                ch1 = han(rest)[:600]
        rec = {"fn": fn, "end": fn.endswith("_end.txt"), "n": len(titles), "titles": titles,
               "wc": wc, "chars": sum(wc), "ch1": ch1}
        cur = old.get(m.group(1))
        if not cur or (rec["end"], rec["n"]) > (cur["end"], cur["n"]):
            old[m.group(1)] = rec
    return old


def fetch_catalog(dl):
    items, page = [], 1
    while True:
        d = dl.api_get("/search/books", {"q": TAG, "sort": "latest", "page": page, "page_size": 100})
        if d is None:
            print(f"[!] Lỗi tải trang danh sách {page} ⇒ dừng (lần sau chạy lại).", flush=True)
            return None
        items += d.get("items", [])
        print(f"  Danh sách: trang {page}/{d.get('total_pages')} ({len(items)} truyện)", end="\r", flush=True)
        if page >= int(d.get("total_pages") or 0):
            break
        page += 1
        time.sleep(dl.DELAY)
    print()
    return items


def grams(s, n=3):
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def cheap_score(o, b):
    """Điểm sơ bộ không cần hỏi web: tên truyện có trong tên chương / đầu chương 1, giới thiệu trùng đầu chương 1"""
    s = 0.0
    text = han("".join(o["titles"][:3])) + o["ch1"][:200]
    t = han(b.get("title", ""))
    if len(t) >= 2 and t in text:
        s += 2
    g1, gs = grams(o["ch1"][:300]), grams(han(b.get("synopsis", ""))[:300])
    if g1 and gs:
        s += 3 * len(g1 & gs) / min(len(g1), len(gs))
    return s - abs(b.get("word_count", 0) - o["chars"]) / max(1, o["chars"])


def candidates(o, cat):
    ch = o["chars"]
    tol = max(30, ch * 0.01)
    c = [b for b in cat if b.get("chapter_count") == o["n"] and abs(b.get("word_count", 0) - ch) <= tol]
    if not o["end"]:  # truyện đang ra: web có thể đã thêm chương
        c += [b for b in cat if b.get("chapter_count", 0) > o["n"] and b.get("word_count", 0) >= ch * 0.99]
    c.sort(key=lambda b: -cheap_score(o, b))
    return c[:MAX_CAND]


def chapters_of(dl, b, cache):
    key = str(b["book_no"])
    if key not in cache or "chs" not in cache[key]:
        data = dl.api_get(f"/books/{b['id']}/chapters")
        time.sleep(dl.DELAY)
        if data is None:
            return None
        data.sort(key=lambda c: c.get("chapter_number") or 0)
        cache.setdefault(key, {})["chs"] = [[c.get("title") or "", c.get("word_count") or 0, c.get("chapter_no")]
                                           for c in data]
    return cache[key]["chs"]


def ch1_of(dl, b, chs, cache):
    key = str(b["book_no"])
    if "ch1" not in cache.get(key, {}):
        if not chs or not chs[0][2]:
            return ""
        d = dl.api_get(f"/chapters/{chs[0][2]}")
        time.sleep(dl.DELAY)
        if d is None:
            return None
        cache.setdefault(key, {})["ch1"] = han(dl._ZW_RE.sub("", d.get("content") or ""))[:600]
    return cache[key]["ch1"]


def same_text(a, b):
    """2 đoạn mở đầu (chữ Hán) giống nhau? (1 bên có thể là phồn thể ⇒ không đòi giống hệt)"""
    if len(a) < 20 or len(b) < 20:
        return False
    return SequenceMatcher(None, a[:300], b[:300], autojunk=False).ratio() >= 0.45


def verify(dl, o, b, cache):
    """True / False / None (lỗi mạng)"""
    chs = chapters_of(dl, b, cache)
    if chs is None:
        return None
    k = min(o["n"], len(chs))
    if k >= 2:
        fw = sum(1 for i in range(k) if abs(chs[i][1] - o["wc"][i]) <= max(5, o["wc"][i] * 0.01)) / k
        ft = sum(1 for i in range(k) if norm_title(chs[i][0]) and norm_title(chs[i][0]) == norm_title(o["titles"][i])) / k
        if fw >= 0.7 or (ft >= 0.7 and fw >= 0.3):
            return True
    c1 = ch1_of(dl, b, chs, cache)
    if c1 is None:
        return None
    return same_text(o["ch1"], c1)


def write_stats(cat, mp, dl=None):
    """Lượt xem / lượt thích / ngày chương cuối theo khoá truyện (ID cũ nếu đã ghép, không thì book_no).
    Mục: [xem, thích, ngày chương cuối, updated_at] — sync_alicesw.py lấy ngày chương cuối làm "t" (không dùng ngày sửa
    file). Ngày chương cuối phải hỏi danh sách chương ⇒ chỉ hỏi truyện có trong kho (dl != None), lưu lại cho lần sau."""
    rev = {v: k for k, v in mp.items()}
    old = load_json(STATS_FILE, {}).get("stats", {})
    def fresh(b):  # đã có ngày chương cuối ứng với updated_at hiện tại
        p = old.get(rev.get(str(b["book_no"]), ""), [])
        return len(p) > 3 and p[3] == (b.get("updated_at") or "")[:16].replace("T", " ") and p[2]
    todo = {str(b["book_no"]) for b in cat if dl and str(b["book_no"]) in rev and not fresh(b)}
    if todo:
        print(f"[*] Lấy ngày ra chương cuối của {len(todo)} truyện (~{len(todo) * (dl.DELAY + 0.4) / 60:.0f} phút)...", flush=True)
    n = 0
    for b in cat:
        bn = str(b["book_no"])
        key = rev.get(bn, bn)
        if dl:
            old[key] = dl.stats_entry(old.get(key), b.get("view_count", 0), b.get("favorite_count", 0),
                                      b.get("updated_at") or "", b.get("id"), bn in rev)
        else:
            old[key] = _stats_entry_nofetch(old.get(key), b)
        if bn in todo:
            n += 1
            if n % 50 == 0:
                print(f"  ngày chương cuối: {n}/{len(todo)}", flush=True)
                save_json(STATS_FILE, {"updated": time.strftime("%Y-%m-%d %H:%M"), "stats": old})
    save_json(STATS_FILE, {"updated": time.strftime("%Y-%m-%d %H:%M"), "stats": old})
    return len(cat)


def _stats_entry_nofetch(prev, b):
    upd = (b.get("updated_at") or "")[:16].replace("T", " ")
    if prev and len(prev) > 3 and prev[3] == upd and prev[2]:
        return [b.get("view_count", 0), b.get("favorite_count", 0), prev[2], upd]
    return [b.get("view_count", 0), b.get("favorite_count", 0), upd[:10], ""]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="chỉ xác minh N truyện cũ (thử)")
    ap.add_argument("--khong-tai-danh-sach", action="store_true", help="dùng danh sách đã lưu (_catalog.json)")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    os.chdir(ALICE_DIR)
    import alicesw_downloader as dl
    dl.VPN_TYPE = "none"

    cat = load_json(CATALOG_FILE, None) if args.khong_tai_danh_sach else None
    if not cat:
        print(f"[*] Tải danh sách từ khoá {TAG} trên web mới...", flush=True)
        cat = fetch_catalog(dl)
        if not cat:
            return 1
        save_json(CATALOG_FILE, cat)
    print(f"[*] Web mới: {len(cat)} truyện (từ khoá {TAG}).", flush=True)

    old = read_old()
    print(f"[*] Truyện cũ có bản gốc: {len(old)}.", flush=True)
    mp_all = load_json(MAP_FILE, {})
    mp = {str(k): str(v) for k, v in mp_all.get("old_to_no", {}).items()}
    cache = load_json(CACHE_FILE, {})
    used = {v: k for k, v in mp.items()}
    todo = [nid for nid in old if nid not in mp]
    if args.limit:
        todo = todo[:args.limit]
    unmatched, no_cand, t0 = [], [], time.time()
    for i, nid in enumerate(todo, 1):
        o = old[nid]
        cands = [b for b in candidates(o, cat) if str(b["book_no"]) not in used]
        hit = None
        for b in cands:
            r = verify(dl, o, b, cache)
            if r:
                hit = b
                break
        if hit:
            mp[nid] = str(hit["book_no"])
            used[str(hit["book_no"])] = nid
        else:
            (unmatched if cands else no_cand).append(nid)
        el = time.time() - t0
        print(f"  [{i}/{len(todo)}] {nid}: {'⇒ ' + str(hit['book_no']) if hit else ('KHÔNG KHỚP' if cands else 'không có ứng viên')}"
              f"  ({len(mp)} đã ghép, ~{el / i * (len(todo) - i) / 60:.0f} phút nữa)", flush=True)
        if i % 20 == 0:
            save_json(CACHE_FILE, cache)
            save_json(MAP_FILE, {"old_to_no": mp, "unmatched": sorted(set(unmatched + no_cand))})
    save_json(CACHE_FILE, cache)
    left = sorted(nid for nid in old if nid not in mp)
    save_json(MAP_FILE, {"old_to_no": mp, "unmatched": left, "updated": time.strftime("%Y-%m-%d %H:%M")})
    n_stats = write_stats(cat, mp, dl)
    print(f"\n[OK] Đã ghép {len(mp)}/{len(old)} truyện cũ. Lần này: không khớp {len(unmatched)}, "
          f"không có ứng viên {len(no_cand)}. Lượt xem / thích: {n_stats} truyện ⇒ {os.path.basename(STATS_FILE)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
