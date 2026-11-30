# Soát truyện TRÙNG trong Truyện/8-doctruyen14 so với cả kho (dùng chỉ mục check_trung), gỡ bản trùng.
# doctruyen14 là nguồn thêm sau ⇒ nếu 1 truyện doctruyen14 trùng truyện nguồn khác thì GỠ bản doctruyen14 (giữ bản gốc);
# nếu trùng 1 truyện doctruyen14 khác thì giữ bản DÀI hơn.
#
#   python soat_trung_doctruyen14.py            ⇒ chỉ QUÉT + in danh sách (không xóa)
#   python soat_trung_doctruyen14.py --go       ⇒ gỡ thật: xoá .gz + index.json + ghi removed.json, rồi nhắc chạy update_index
#   python soat_trung_doctruyen14.py --gan 0.07 ⇒ đổi ngưỡng gần trùng (mặc định 0.07; khác bản dịch cùng truyện)
#
# Gỡ khi: top khớp là TRÙNG / TRÙNG 1 PHẦN (chép y ≥15%) HOẶC cụm 4 chữ chung ≥ --gan (mặc định 7%, cùng truyện khác bản dịch).
# removed.json (commit chung repo) = {"removed": {nid: lý do}} ⇒ leech_doctruyen14.py + sync_nguon_khac.py bỏ qua ở MỌI máy.
import os
import sys
import json
import gzip
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(HERE))
WEB_DIR = os.path.join(ROOT_DIR, "Truyện", "8-doctruyen14")
INDEX = os.path.join(WEB_DIR, "index.json")
REMOVED = os.path.join(WEB_DIR, "removed.json")
WEB_KEY = "Truyện/8-doctruyen14"
CHECK_DIR = os.path.join(os.path.dirname(HERE), "1-Tải truyện")   # check_trung.py


def load_index():
    sys.path.insert(0, CHECK_DIR)
    import check_trung as ct
    print("[*] Nạp chỉ mục check trùng (kho đổi nhiều thì mất vài phút)...", flush=True)
    idx = ct.Index.load_or_build()
    # Tăng tốc như leech_doctruyen14.Dedup: so kỹ 6 ứng viên + nhớ cụm 4 chữ của truyện trong kho
    ct.RERANK = 6
    from functools import lru_cache

    @lru_cache(maxsize=4000)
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
    ap.add_argument("--go", action="store_true", help="gỡ thật (mặc định chỉ quét in ra)")
    ap.add_argument("--gan", type=float, default=0.07, help="ngưỡng cụm 4 chữ coi là trùng khác bản dịch (mặc định 0.07)")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    with open(INDEX, encoding="utf-8") as f:
        index = json.load(f)
    gz = sorted(n[:-7] for n in os.listdir(WEB_DIR) if n.endswith(".txt.gz"))
    print(f"[*] {len(gz)} truyện doctruyen14 | ngưỡng gần trùng {a.gan:.0%}")

    ct, idx = load_index()
    size = {nid: os.path.getsize(os.path.join(WEB_DIR, nid + ".txt.gz")) for nid in gz}

    hits = []   # (nid, match_key, match_title, chua, khop, muc, lý do)
    for i, nid in enumerate(gz, 1):
        key = f"{WEB_KEY}/{nid}.txt.gz"
        with gzip.open(os.path.join(WEB_DIR, nid + ".txt.gz"), "rt", encoding="utf-8", errors="replace") as f:
            text = f.read()
        _, n, res = idx.check(text, exclude=key, top=3)
        res = [r for r in res if r["key"] != key]
        if i % 100 == 0:
            print(f"    ...{i}/{len(gz)} (gỡ {len(hits)})", flush=True)
        if not res:
            continue
        r = res[0]
        is_dup = r["muc"] >= 3 or r["khop"] >= a.gan        # chép y/1 phần, hoặc khác bản dịch cùng truyện
        if not is_dup:
            continue
        # Trùng truyện doctruyen14 khác ⇒ chỉ gỡ bản NGẮN hơn (giữ bản dài)
        if r["key"].startswith(WEB_KEY + "/"):
            other = r["key"].split("/")[-1][:-7]
            if size.get(nid, 0) >= size.get(other, 0):
                continue
        why = r["ket_luan"] if r["muc"] >= 3 else f"khác bản dịch (cụm 4 chữ {r['khop']:.0%})"
        hits.append((nid, r["key"], r["title"], r["chua"], r["khop"], r["muc"], why))

    print("\n" + "=" * 90)
    print(f"GỠ {len(hits)} / {len(gz)} truyện doctruyen14 (trùng truyện đã có):")
    print("=" * 90)
    for nid, mkey, mtitle, chua, khop, muc, why in hits:
        print(f"  - {index.get(nid, {}).get('title', nid)}")
        print(f"      ↳ trùng: {mtitle}  [{mkey}]")
        print(f"      ↳ chép y {chua:.0%} · cụm 4 chữ {khop:.0%} · {why}")

    if not a.go:
        print(f"\n(Chỉ QUÉT — chưa xóa. Chạy lại với --go để gỡ thật {len(hits)} truyện.)")
        return 0
    if not hits:
        print("\nKhông có gì để gỡ.")
        return 0

    # Gỡ thật: xoá .gz + bỏ khỏi index.json + ghi removed.json
    try:
        with open(REMOVED, encoding="utf-8") as f:
            removed = json.load(f).get("removed", {})
    except (FileNotFoundError, ValueError):
        removed = {}
    for nid, mkey, mtitle, chua, khop, muc, why in hits:
        removed[nid] = f"{why} — {mtitle}"
        index.pop(nid, None)
        p = os.path.join(WEB_DIR, nid + ".txt.gz")
        if os.path.exists(p):
            os.remove(p)
    with open(INDEX, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, separators=(",", ":"))
    with open(REMOVED, "w", encoding="utf-8") as f:
        json.dump({"removed": removed}, f, ensure_ascii=False, indent=1)
    print(f"\n[OK] Đã gỡ {len(hits)} truyện ⇒ {WEB_KEY}/ | ghi removed.json ({len(removed)} truyện)")
    print('     Chạy "2. Cập nhật web.bat" (update_index.py) để dồn vào stories.json.')
    return 0


if __name__ == "__main__":
    sys.exit(main())
