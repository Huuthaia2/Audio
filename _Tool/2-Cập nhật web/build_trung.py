# Tính sẵn "truyện trùng" cho CẢ KHO ⇒ trung.json cho web (nút "Truyện trùng" bên người đọc).
# Với mỗi truyện, tìm các truyện khác trong kho giống nó (dùng check_trung: chép y + cụm 4 chữ), lưu [uid, %] sắp % giảm.
#
#   python build_trung.py              ⇒ quét toàn kho, ghi trung.json (lần đầu ~20-40 phút)
#   python build_trung.py --nguong 5   ⇒ ngưỡng % tối thiểu để liệt kê (mặc định 5)
#   python build_trung.py --top 20     ⇒ tối đa số bản trùng giữ mỗi truyện (mặc định 20)
#
# % = max(chép y, cụm 4 chữ chung) — chép y cao = bản sao; cụm 4 chữ cao = cùng truyện khác bản dịch.
# Key check_trung là ĐƯỜNG DẪN file (Truyện/.../x.txt[.gz]); web dùng uid (nguồn/id) ⇒ map qua stories.json.
# Chỉ xét truyện CÓ trong stories.json (bỏ tóm tắt 3-Tóm tắt). Cache theo (size,mtime)+phiên bản kho ⇒ lần sau chỉ tính truyện đổi.
import os
import sys
import json
import time
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(HERE))
STORIES = os.path.join(ROOT_DIR, "stories.json")
OUT = os.path.join(ROOT_DIR, "trung.json")
CACHE = os.path.join(HERE, "trung_cache.json")
CHECK_DIR = os.path.join(os.path.dirname(HERE), "1-Tải truyện")   # check_trung.py


def uid_to_path(uid, sources):
    """uid 'nguồn/phần' ⇒ key check_trung (Truyện/.../file.txt[.gz]) hoặc None nếu nguồn lạ"""
    name, _, rest = uid.partition("/")
    src = sources.get(name)
    if not src:
        return None
    base = src[0]
    opt = src[2] if len(src) > 2 and isinstance(src[2], dict) else {}
    if opt.get("audio"):                        # book18: file chỉ có link audio ⇒ không so chữ được
        return None
    gz = opt.get("gz")
    return f"{base}/{rest}" + (".gz" if gz else "")


def load_index():
    sys.path.insert(0, CHECK_DIR)
    import check_trung as ct
    print("[*] Nạp chỉ mục check trùng (kho đổi nhiều thì mất vài phút)...", flush=True)
    idx = ct.Index.load_or_build()
    ct.RERANK = 6                               # so kỹ 6 ứng viên (như soat_trung / leech Dedup)
    from functools import lru_cache

    @lru_cache(maxsize=6000)
    def lib_grams(key):
        try:
            g = ct.grams4(ct.read_text(os.path.join(ct.ROOT_DIR, key)))
        except OSError:
            return None
        return g[~ct.np.isin(g, idx.bg, assume_unique=True)]

    def khop4(qg, key):
        g = lib_grams(key)
        if g is None:
            return 0.0
        return float(ct.np.isin(qg, g, assume_unique=True).sum()) / max(min(len(qg), len(g)), 1)
    idx.khop4 = khop4
    return ct, idx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nguong", type=int, default=5, help="ngưỡng %% tối thiểu (mặc định 5)")
    ap.add_argument("--top", type=int, default=20, help="tối đa bản trùng mỗi truyện (mặc định 20)")
    ap.add_argument("--rebuild", action="store_true", help="tính lại TẤT CẢ (bỏ cache) — chạy định kỳ để nối lại chéo đầy đủ")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    with open(STORIES, encoding="utf-8") as f:
        sj = json.load(f)
    sources = sj["sources"]
    # uid ⇔ path, chỉ truyện có file trong kho
    uid2path, path2uid = {}, {}
    for s in sj["stories"]:
        p = uid_to_path(s["uid"], sources)
        if p:
            uid2path[s["uid"]] = p
            path2uid[p] = s["uid"]
    print(f"[*] {len(uid2path)} truyện web | ngưỡng {a.nguong}% | tối đa {a.top} bản/truyện")

    ct, idx = load_index()
    # Cache theo TỪNG truyện (size+mtime của chính nó) ⇒ lần sau chỉ tính truyện mới / đổi.
    # cache = {uid: {"s": sig, "m": [[uid_trùng, %]...]}} — 1 chiều; lúc xuất sẽ làm ĐỐI XỨNG A↔B nên không sót.
    try:
        with open(CACHE, encoding="utf-8") as f:
            cache = {} if a.rebuild else json.load(f).get("docs", {})
    except (FileNotFoundError, ValueError):
        cache = {}

    def sig_of(path):
        """⇒ (size+mtime, size). Chép thư mục / máy khác thì mtime đổi hết ⇒ còn so thêm theo cỡ file (lỗi thật 2026-12-17:
        chỉ so size+mtime ⇒ cả 22k truyện bị tính lại, ~18 giờ). Sửa nội dung (dịch lại, nối chương) gần như luôn đổi cỡ."""
        d = idx.docs.get(path)
        if d:
            return d["size"] + d["mtime"], d["size"]
        try:
            st = os.stat(os.path.join(ROOT_DIR, path))
            return int(st.st_size + st.st_mtime), st.st_size
        except OSError:
            return 0, 0

    new_cache, t0, done, calc = {}, time.time(), 0, 0
    for uid, path in uid2path.items():
        done += 1
        if done % 1000 == 0:
            print(f"    ...{done}/{len(uid2path)} ({time.time()-t0:.0f}s, tính mới {calc})", flush=True)
        sig, size = sig_of(path)
        old = cache.get(uid)
        if old and (old.get("s") == sig or old.get("z") == size):   # truyện không đổi ⇒ dùng lại
            new_cache[uid] = {**old, "s": sig, "z": size}
            continue
        calc += 1
        try:
            text = ct.read_text(os.path.join(ROOT_DIR, path))
        except OSError:
            continue
        _, res = idx.query_text(text, exclude=path, top=a.top + 10)
        matches = []
        for r in res:
            u2 = path2uid.get(r["key"])
            if not u2 or u2 == uid:
                continue
            pct = round(100 * max(r["chua"], r["khop"]))
            if pct >= a.nguong:
                matches.append([u2, pct])
        new_cache[uid] = {"s": sig, "z": size, "m": matches[:a.top]}

    # ĐỐI XỨNG: A trùng B thì B cũng trùng A (giúp truyện cũ vẫn thấy bản mới mà không cần tính lại)
    graph = {}
    for uid, e in new_cache.items():
        for u2, pct in e.get("m", []):
            if u2 in uid2path:
                graph.setdefault(uid, {})[u2] = max(graph.setdefault(uid, {}).get(u2, 0), pct)
                graph.setdefault(u2, {})[uid] = max(graph.setdefault(u2, {}).get(uid, 0), pct)
    out = {}
    for uid, d in graph.items():
        lst = sorted(([u2, pct] for u2, pct in d.items()), key=lambda x: -x[1])[:a.top]
        if lst:
            out[uid] = lst

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    with open(CACHE, "w", encoding="utf-8") as f:
        json.dump({"docs": new_cache}, f, ensure_ascii=False, separators=(",", ":"))
    sz = os.path.getsize(OUT) / 1e6
    print(f"[OK] {len(out)} truyện có bản trùng ⇒ {OUT} ({sz:.1f} MB) | tính mới {calc}/{len(uid2path)} ({time.time()-t0:.0f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
