# Quét NỘI DUNG toàn kho tìm truyện có nhân vật trẻ vị thành niên ⇒ báo cáo để gỡ khỏi web.
#   python quet_vi_thanh_nien.py
# - Quét mọi .txt / .txt.gz trong Truyện/ (bản Việt) + bản gốc chữ Hán alicesw (../alicesw/downloaded/origin),
#   bản gốc gộp vào đúng truyện Truyện/4-alicesw/<id>.txt.gz (bản gốc ghi rõ hơn bản dịch: 初中, 小学, 岁…)
# - Đếm dấu hiệu: tuổi < 18, cấp học (tiểu học / THCS / lớp 1–9 / 小学 / 初中…), từ chỉ trẻ em (loli, ấu dâm, 幼女…)
# - KHÔNG tự xoá. Báo cáo chỉ ghi từ khoá + số lần gặp (không trích nội dung) ⇒ người xem mở file để quyết định.
# - Kết quả: bao_cao_vi_thanh_nien.csv cạnh file này (mở bằng Excel), xếp nghi nặng nhất trước.
import os
import re
import sys
import csv
import gzip
import json
import unicodedata
from collections import Counter
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(HERE))
LIB_DIR = os.path.join(ROOT_DIR, "Truyện")
ORIGIN_DIR = os.path.join(os.path.dirname(ROOT_DIR), "alicesw", "downloaded", "origin")
OUT = os.path.join(HERE, "bao_cao_vi_thanh_nien.csv")

VN_NUM = r"(một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười|mười một|mười hai|mười ba|mười bốn|mười tư|mười lăm|mười năm|mười sáu|mười bảy)"
# (nhóm, mức, regex). mức 2 = rõ ràng, 1 = tuổi/cấp học cần xem ngữ cảnh, 0 = cấp 3 (15–18, chỉ ghi nhận)
VN_RULES = [
    ("từ chỉ trẻ em", 2, r"\bloli\w*|\blolita\b|ấu dâm|ấu nữ|ấu đồng|ấu nhi|\bshota\b|chính thái|luyến đồng|ấu đồng|"
                         r"vị thành niên|chưa thành niên|bé gái|trẻ em|chưa dậy thì|mới dậy thì|tuổi dậy thì|chưa mọc lông|"
                         r"lông (mu |lồn )?(còn )?chưa mọc|mới nhú lông|mẫu giáo|nhà trẻ"),
    ("cấp 1–2", 2, r"tiểu học|trung học cơ sở|\bthcs\b|học sinh cấp (1|2|một|hai)\b|cấp (1|2|một|hai) (trường|học)|"
                   r"\blớp ([1-9]|một|hai|ba|bốn|sáu|bảy|tám|chín)\b(?! tuổi)|nữ sinh cấp (1|2|một|hai)\b"),
    ("tuổi < 13", 2, r"(?<![\d.,])([1-9]|1[0-2])\s*tuổi\b|\b(một|hai|ba|bốn|sáu|bảy|tám|chín|mười|mười một|mười hai) tuổi\b"),
    ("tuổi 13–17", 1, r"(?<![\d.,])1[3-7]\s*tuổi\b|\bmười (ba|bốn|tư|lăm|năm|sáu|bảy) tuổi\b"),
    ("cấp 3", 0, r"trung học phổ thông|\bthpt\b|học sinh cấp (3|ba)\b|nữ sinh cấp (3|ba)\b|\blớp (10|11|mười|mười một)\b"),
]
HAN_RULES = [
    ("từ chỉ trẻ em", 2, r"萝莉|幼女|幼童|女童|男童|幼齿|未成年|正太|恋童|童交|幼儿园|未发育|没发育|还没发育|刚发育|刚长毛|没长毛|还没长毛|小女孩"),
    ("cấp 1–2", 2, r"小学|初中|初一|初二|初三|国中|国一|国二|国三|小五|小六"),
    ("tuổi < 13", 2, r"(?<![一二三四五六七八九十百\d])([一二三四五六七八九]|十[一二]?|[1-9]|1[0-2])岁"),
    ("tuổi 13–17", 1, r"(?<![一二三四五六七八九十百\d])(十[三四五六七]|1[3-7])岁"),
    ("cấp 3", 0, r"高中|高一|高二|高三"),
]
VN_RE = [(g, lv, re.compile(p, re.I)) for g, lv, p in VN_RULES]
HAN_RE = [(g, lv, re.compile(p)) for g, lv, p in HAN_RULES]
GROUPS = [g for g, _, _ in VN_RULES]
LEVEL = {g: lv for g, lv, _ in VN_RULES}
# Bộ lọc tên / tag đang có ở sync_nguon_khac.py (để biết truyện nào lọt qua)
TITLE_RE = re.compile(r"loli|lolita|ấu dâm|ấu nữ|ấu đồng|trẻ em|trẻ con|học sinh|nữ sinh|nam sinh|cấp (1|2|3)|tiểu học|"
                      r"trung học|shota|chính thái|vị thành niên|萝莉|幼女|幼童|正太|小学|初中|中学生", re.I)


def read_text(path):
    if path.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8", errors="ignore") as f:
            return f.read()
    with open(path, encoding="utf-8", errors="ignore") as f:
        return f.read()


_CC = None
def t2s(s):
    global _CC
    if _CC is None:
        try:
            from opencc import OpenCC
            _CC = OpenCC("t2s")
        except Exception:
            _CC = False
    return _CC.convert(s) if _CC else s


def count(text, rules):
    """⇒ ({nhóm: số lần}, Counter từ khoá)"""
    n, kw = Counter(), Counter()
    for g, _, rx in rules:
        for m in rx.finditer(text):
            n[g] += 1
            kw[m.group(0).strip().lower()] += 1
    return n, kw


def scan_vn(path):
    try:
        text = unicodedata.normalize("NFC", read_text(path))
    except Exception:
        return path, None
    n, kw = count(text, VN_RE)
    return path, (n, kw, len(text))


def scan_han(path):
    try:
        text = read_text(path)
    except Exception:
        return path, None
    m = re.search(r"alicesw\.com/novel/(\d+)", text[:2000])
    han = t2s("".join(re.findall(r"[一-鿿\d]+", text)))
    n, kw = count(han, HAN_RE)
    return path, (m.group(1) if m else "", n, kw)


def titles():
    out = {}
    for d in os.listdir(LIB_DIR):
        p = os.path.join(LIB_DIR, d, "index.json")
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                for nid, info in json.load(f).items():
                    out[f"Truyện/{d}/{nid}.txt.gz"] = (info.get("title", nid), info.get("tags", []))
    return out


def muc_do(n):
    """RẤT NGHI: dấu hiệu rõ (từ chỉ trẻ em / cấp 1–2 / tuổi < 13) lặp ≥ 3 lần, hoặc tuổi 13–17 ≥ 5 lần.
    NGHI: có ít nhất 1 dấu hiệu rõ, hoặc tuổi 13–17 ≥ 2 lần. XEM THÊM: chỉ 1 lần tuổi 13–17 hoặc chỉ cấp 3."""
    ro = n["từ chỉ trẻ em"] + n["cấp 1–2"] + n["tuổi < 13"]
    if ro >= 3 or n["tuổi 13–17"] >= 5:
        return 3, "RẤT NGHI"
    if ro >= 1 or n["tuổi 13–17"] >= 2:
        return 2, "NGHI"
    if n["tuổi 13–17"] or n["cấp 3"]:
        return 1, "xem thêm"
    return 0, ""


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    files = [os.path.join(r, f) for r, _, fs in os.walk(LIB_DIR) for f in fs if f.endswith((".txt", ".txt.gz"))]
    origins = [os.path.join(ORIGIN_DIR, f) for f in os.listdir(ORIGIN_DIR) if f.endswith(".txt")] if os.path.isdir(ORIGIN_DIR) else []
    print(f"[*] Quét {len(files)} truyện trong Truyện/ + {len(origins)} bản gốc chữ Hán alicesw...", flush=True)
    rows = {}
    with Pool(os.cpu_count()) as pool:
        for i, (p, r) in enumerate(pool.imap_unordered(scan_vn, files, chunksize=16), 1):
            if r:
                key = os.path.relpath(p, ROOT_DIR).replace("\\", "/")
                rows[key] = {"n": r[0], "kw": r[1], "chars": r[2], "han_n": Counter(), "han_kw": Counter()}
            if i % 3000 == 0:
                print(f"    {i}/{len(files)}", flush=True)
        for p, r in pool.imap_unordered(scan_han, origins, chunksize=4):
            if not r or not r[0]:
                continue
            key = f"Truyện/4-alicesw/{r[0]}.txt.gz"
            if key in rows:
                rows[key]["han_n"], rows[key]["han_kw"] = r[1], r[2]
    tt = titles()
    out = []
    for key, r in rows.items():
        n = r["n"] + r["han_n"]   # gộp bản Việt + bản gốc chữ Hán
        lv, label = muc_do(n)
        if not lv:
            continue
        title, tags = tt.get(key, (os.path.splitext(os.path.basename(key))[0], []))
        loc_ten = bool(TITLE_RE.search(title) or any(TITLE_RE.search(t) for t in tags))
        kw = (r["kw"] + r["han_kw"]).most_common(8)
        out.append({"mức": label, "_lv": lv, "_ro": n["từ chỉ trẻ em"] + n["cấp 1–2"] + n["tuổi < 13"],
                    "file": key, "nguồn": key.split("/")[1], "tên truyện": title,
                    **{g: n[g] for g in GROUPS},
                    "có bản gốc chữ Hán": "có" if r["han_n"] or r["han_kw"] else "",
                    "tên/tag đã lộ": "có" if loc_ten else "",
                    "từ khoá gặp nhiều nhất": "; ".join(f"{k} ×{v}" for k, v in kw)})
    out.sort(key=lambda x: (-x["_lv"], -x["_ro"], -x["tuổi 13–17"]))
    cols = ["mức", "nguồn", "tên truyện", "file"] + GROUPS + ["có bản gốc chữ Hán", "tên/tag đã lộ", "từ khoá gặp nhiều nhất"]
    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(out)
    print(f"\n[OK] Đã quét {len(rows)} truyện ⇒ {OUT}")
    for label in ("RẤT NGHI", "NGHI", "xem thêm"):
        sub = [x for x in out if x["mức"] == label]
        print(f"  {label:9}: {len(sub):5} truyện  | theo nguồn: {dict(Counter(x['nguồn'] for x in sub).most_common())}")
    rn = [x for x in out if x["mức"] == "RẤT NGHI"]
    print(f"  Trong {len(rn)} truyện RẤT NGHI: {sum(1 for x in rn if not x['tên/tag đã lộ'])} truyện tên/tag KHÔNG lộ"
          f" (bộ lọc tên/tag hiện tại bỏ sót)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
