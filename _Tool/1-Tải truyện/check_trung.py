# Check truyện TRÙNG / GẦN TRÙNG với toàn bộ kho Truyện/ (cả .txt lẫn .txt.gz của mọi nguồn).
#
#   python check_trung.py <file hoặc thư mục> [...]     ⇒ in danh sách truyện giống nhất trong kho
#   python check_trung.py --rebuild                     ⇒ lập lại chỉ mục từ đầu
#
# 2 lớp so:
#   1. TRÙNG (cùng bản dịch / chép lại): so cụm 8 chữ liên tiếp (lấy mẫu 1/64).
#      "chứa" = tỷ lệ cụm của truyện ngắn hơn có trong truyện kia ⇒ bắt cả truyện bị cắt, gộp, đăng 1 phần.
#   2. GẦN TRÙNG (khác bản dịch cùng 1 truyện gốc, vd bản Việt dịch tay vs bản Trung dịch Google):
#      a. lọc nhanh: TF-IDF trên chữ + cặp chữ ⇒ lấy 40 truyện giống nhất
#      b. so kỹ 40 truyện đó trên toàn văn: tỷ lệ cụm 4 chữ chung, sau khi bỏ "cụm sáo rỗng" (cụm gặp ở nhiều truyện
#         ngẫu nhiên như "thở dài một hơi"). 2 bản dịch khác nhau vẫn giữ nhiều cụm riêng của truyện.
#      Đã thử: "Xem Vợ Và Con Trai Loạn Luân" bản Việt vs bản alicesw (Google-Trung) = 0.16–0.18; truyện khác ≤ 0.04.
#
# Truyện mới là TIẾNG TRUNG (≥ 30% chữ Hán) ⇒ so ở BẢN GỐC CHỮ HÁN (học từ alicesw/novel_manager.py), đổi phồn thể ⇒
# giản thể (opencc) trước khi so:
#   3. với toàn văn gốc alicesw (../alicesw/downloaded/origin): cụm 10 chữ Hán (lấy mẫu 1/32) ⇒ chép y / 1 phần
#   4. với registry các nguồn fsnovel / langyou / 18av / sosing (../alicesw/downloaded/downloaded_registry.json, mỗi
#      truyện lưu 200 chữ Hán đầu): tìm "vân tay" đó Ở BẤT KỲ ĐÂU trong toàn văn truyện mới (không chỉ ở đầu) ⇒ có
#      lời dẫn / quảng cáo ở đầu vẫn bắt được. + trùng nguyên tên gốc chữ Hán.
#   Truyện tiếng Trung KHÔNG so được với truyện chỉ có bản Việt (truyencogiaothao, Text Mp3) – không có chữ Hán.
# Kết quả ở nguồn Trung kèm NHÓM trong registry: tên gốc chữ Hán, mọi link, mọi tên Việt đã gặp.
#
# Chỉ mục lưu ở check_trung_cache.pkl cạnh file này (không đẩy lên git). Lần sau chỉ đọc truyện mới / đã sửa.
# Dùng trong tool khác:  from check_trung import Index;  idx = Index.load_or_build();  idx.check(text)
import os
import re
import sys
import gzip
import json
import math
import time
import zlib
import pickle
import hashlib
import argparse
import urllib.parse
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(HERE))
LIB_DIR = os.path.join(ROOT_DIR, "Truyện")
CACHE = os.path.join(HERE, "check_trung_cache.pkl")
VERSION = 1
HAN_VERSION = 2        # đổi cách đọc file gốc alicesw ⇒ tăng số này để lập lại chỉ mục chữ Hán
ALICE_DIR = os.path.join(os.path.dirname(ROOT_DIR), "alicesw")
ORIGIN_DIR = os.path.join(ALICE_DIR, "downloaded", "origin")
REGISTRY = os.path.join(ALICE_DIR, "downloaded", "downloaded_registry.json")
REG_SOURCES = ["5-18av", "6-fsnovel", "7-langyou"]   # thư mục Truyện/ có trong registry (sosing đã gộp vào 7-langyou)

SKIP_DIRS = {"10-book18"}   # nguồn audio: file chỉ chứa link, không có chữ truyện ⇒ không so trùng

# Lớp chữ Hán
HAN_SH = 10            # số chữ Hán 1 cụm (so toàn văn alicesw gốc)
HAN_SAMPLE = 32
HAN_MIN = 100          # ít hơn 100 chữ Hán ⇒ không so
HAN_RATIO = 0.30       # ≥ 30% ký tự là chữ Hán ⇒ coi là truyện tiếng Trung
REG_N = 12             # cụm 12 chữ Hán liền nhau để dò vân tay registry (cụm 5 chữ báo nhầm: câu tả cảnh sáo rỗng
                       # rải rác trong truyện dài cũng phủ được 66% vân tay)
REG_TRUNG = 0.50       # ≥ 50% cụm của vân tay có trong truyện mới ⇒ trùng
REG_NGHI = 0.20        # 20–50% ⇒ nghi

SHINGLE = 8            # số chữ 1 cụm
SAMPLE = 64            # giữ 1/64 số cụm
MASK = (1 << 22) - 1   # số "ô" từ vựng (chữ + cặp chữ băm vào)
TOP_RAW = 1000         # mỗi truyện giữ 1000 từ nhiều nhất để tính TF-IDF
TOP_VEC = 300          # vector cuối mỗi truyện: 300 từ nặng ký nhất
MIN_TOKENS = 150       # truyện ngắn hơn ⇒ không so được

RERANK = 40           # số truyện so kỹ toàn văn
BG_SAMPLE = 400       # số truyện ngẫu nhiên để tìm cụm sáo rỗng
BG_MIN = 3            # cụm gặp ở ≥ 3/400 truyện ngẫu nhiên = sáo rỗng

# Ngưỡng (đã thử trên kho 11/2026)
TRUNG = 0.50           # chứa ≥ 50% cụm 8 chữ ⇒ trùng
TRUNG_1PHAN = 0.15     # 15–50% ⇒ trùng 1 phần (gộp / trích)
GAN_TRUNG = 0.10       # cụm 4 chữ riêng chung ≥ 10% ⇒ gần trùng (khác bản dịch)
NGHI = 0.05            # 5–10% ⇒ nghi, nên mở ra xem

U64 = np.uint64
P1, P2 = U64(1000003), U64(0x9E3779B97F4A7C15)
TOKEN_RE = re.compile(r"[^\W\d_]+")
HEAD_RE = re.compile(r"\A\s*={10,}.*?\n\s*={10,}[^\n]*\n", re.S)
MARK_RE = re.compile(r"^\s*(=+.*=+|(chương|chuong|phần|phan|chapter|quyển|hồi|tập)\s*[\divxlc]+\b.{0,40}|[-*_~ .·]+)\s*$", re.I | re.M)


# ---------------------------------------------------------------- đặc trưng 1 truyện
def clean(text):
    text = HEAD_RE.sub("", text[:5000], count=1) + text[5000:]
    return MARK_RE.sub("", text).lower()


_TOK_HASH = {}
def tokens_hash(text):
    get, cache = _TOK_HASH.get, _TOK_HASH
    out = []
    for t in TOKEN_RE.findall(text):
        h = get(t)
        if h is None:
            h = cache[t] = zlib.crc32(t.encode("utf-8")) * 2654435761 + len(t)
        out.append(h)
    return np.array(out, dtype=U64)


def mix(x):
    x = x ^ (x >> U64(31))
    x = x * P2
    return x ^ (x >> U64(29))


def features(text):
    """⇒ dict(n, sh = cụm 8 chữ lấy mẫu, ids/cnt = từ nhiều nhất, uniq = mọi ô từ vựng có mặt) hoặc None nếu quá ngắn."""
    h = tokens_hash(clean(text))
    n = len(h)
    if n < MIN_TOKENS:
        return None
    with np.errstate(over="ignore"):
        s = np.zeros(n - SHINGLE + 1, dtype=U64)
        for k in range(SHINGLE):
            s = s * P1 + h[k:n - SHINGLE + 1 + k]
        s = mix(s)
        sh = np.unique((s[s % U64(SAMPLE) == 0] >> U64(32)).astype(np.uint32))
        uni = mix(h) & U64(MASK)
        bi = mix(h[:-1] * P1 + h[1:] + U64(7)) & U64(MASK)
    ids, cnt = np.unique(np.concatenate([uni, bi]).astype(np.uint32), return_counts=True)
    top = np.argsort(-cnt, kind="stable")[:TOP_RAW]
    return {"n": n, "sh": sh, "uniq": ids, "ids": ids[top], "cnt": np.minimum(cnt[top], 65535).astype(np.uint16)}


def grams4(text):
    """Mọi cụm 4 chữ (đã băm) của truyện"""
    h = tokens_hash(clean(text))
    if len(h) < 4:
        return np.zeros(0, dtype=U64)
    with np.errstate(over="ignore"):
        s = np.zeros(len(h) - 3, dtype=U64)
        for k in range(4):
            s = s * P1 + h[k:len(h) - 3 + k]
        return np.unique(mix(s + U64(11)))


def _work_bg(path):
    try:
        return grams4(read_text(path))
    except Exception:
        return np.zeros(0, dtype=U64)


# ---------------------------------------------------------------- lớp chữ Hán
HAN_RE = re.compile(r"[一-鿿]+")
_CC = None
_CC_WARNED = False


def cc_ok():
    """Máy có opencc dùng được không. Chỉ mục chữ Hán lưu kèm cờ này (khoá "hcc") ⇒ cài opencc xong, lần nạp sau TỰ dựng lại
    phần chữ Hán (bản dựng lúc chưa có opencc giữ nguyên phồn thể ⇒ so với truyện mới đã đổi giản thể sẽ lệch)."""
    global _CC
    if _CC is None:
        try:
            from opencc import OpenCC
            _CC = OpenCC("t2s")
        except Exception:
            _CC = False
    return bool(_CC)


def t2s(s):
    """Phồn thể ⇒ giản thể (opencc). Không có opencc ⇒ giữ nguyên (chỉ khớp được cùng hệ chữ)."""
    global _CC_WARNED
    if not cc_ok():
        if not _CC_WARNED:
            print("[!] Chưa có opencc (pip install opencc) ⇒ phồn thể và giản thể sẽ không khớp nhau", flush=True)
            _CC_WARNED = True
        return s
    return _CC.convert(s)


def han_text(text):
    return t2s("".join(HAN_RE.findall(text)))


def is_chinese(text):
    s = re.sub(r"\s+", "", text[:20000])
    return len(s) > 0 and sum(len(m) for m in HAN_RE.findall(s)) >= HAN_RATIO * len(s)


def char_grams(hs, n):
    """Mọi cụm n chữ Hán (đã băm) của chuỗi chữ Hán hs"""
    if len(hs) < n:
        return np.zeros(0, dtype=U64)
    c = np.frombuffer(hs.encode("utf-32-le"), dtype=np.uint32).astype(U64)
    with np.errstate(over="ignore"):
        s = np.zeros(len(c) - n + 1, dtype=U64)
        for k in range(n):
            s = s * P1 + c[k:len(c) - n + 1 + k]
        return mix(s + U64(n * 101))


def han_features(hs):
    if len(hs) < HAN_MIN:
        return None
    g = char_grams(hs, HAN_SH)
    return {"n": len(hs), "sh": np.unique((g[g % U64(HAN_SAMPLE) == 0] >> U64(32)).astype(np.uint32))}


def _work_han(path):
    """1 file gốc alicesw ⇒ (path, đặc trưng, id truyện, tên Việt). File gốc không lưu tên chữ Hán của truyện
    (dòng chữ Hán đầu thân là tên chương "第1章…") ⇒ lấy tên Việt ở dòng đầu khối thông tin."""
    try:
        text = read_text(path)
    except Exception:
        return path, None, "", ""
    m = re.search(r"alicesw\.com/(?:novel|books)/(\d+)", text[:2000])
    head = HEAD_RE.match(text[:5000])
    title = next((l.strip() for l in (head.group(0).splitlines() if head else []) if l.strip() and "=" not in l), "")
    body = text[head.end():] if head else text
    return path, han_features(han_text(body)), (m.group(1) if m else ""), title


def gz_key(src_dir, nid):
    return f"Truyện/{src_dir}/{nid}.txt.gz"


class Registry:
    """downloaded_registry.json của alicesw: mỗi mục = 1 truyện (nhiều link / nhiều tên Việt) + 200 chữ Hán đầu"""
    def __init__(self, path=REGISTRY):
        with open(path, encoding="utf-8") as f:
            self.e = json.load(f)
        self.ids = list(self.e)
        grams, owner = [], []
        self.title = {}
        for i, nid in enumerate(self.ids):
            e = self.e[nid]
            fp = han_text(e.get("dau_van_tay_noi_dung", {}).get("doan_mau_chu_han", "") or "")
            if len(fp) >= 40:
                g = np.unique(char_grams(fp, REG_N))
                grams.append(g)
                owner.append(np.full(len(g), i, dtype=np.int32))
            t = han_text(e.get("ten_goc_han", "") or "")
            if len(t) >= 2:
                self.title.setdefault(t, nid)
        self.g = np.concatenate(grams) if grams else np.zeros(0, dtype=U64)
        self.owner = np.concatenate(owner) if owner else np.zeros(0, dtype=np.int32)
        self.cnt = np.bincount(self.owner, minlength=len(self.ids))
        # registry ⇔ file .gz trong Truyện/ (id .gz = 10 ký tự đầu sha1 của link nguồn, xem sync_nguon_khac.py)
        have = {}
        for d in REG_SOURCES:
            p = os.path.join(LIB_DIR, d, "index.json")
            if os.path.isfile(p):
                with open(p, encoding="utf-8") as f:
                    for k in json.load(f):
                        have[k] = d
        self.gz2nid, self.nid2gz = {}, {}
        for nid, e in self.e.items():
            for l in e.get("links", []):
                for v in {l, urllib.parse.unquote(l), urllib.parse.quote(urllib.parse.unquote(l), safe=":/%?=&")}:
                    h = hashlib.sha1(v.encode("utf-8")).hexdigest()[:10]
                    if h in have:
                        k = gz_key(have[h], h)
                        self.gz2nid[k] = nid
                        self.nid2gz.setdefault(nid, set()).add(k)

    def match(self, hs, title_han=""):
        """⇒ [(nid, độ phủ vân tay, lý do)] độ phủ ≥ REG_NGHI, cao trước"""
        out = {}
        if len(self.g) and len(hs) >= REG_N:
            q = np.unique(char_grams(hs, REG_N))
            hit = np.bincount(self.owner[np.isin(self.g, q, assume_unique=False)], minlength=len(self.ids))
            cov = hit / np.maximum(self.cnt, 1)
            for i in np.nonzero(cov >= REG_NGHI)[0]:
                out[self.ids[i]] = (float(cov[i]), "vân tay chữ Hán")
        t = han_text(title_han)
        if len(t) >= 2 and t in self.title and self.title[t] not in out:
            out[self.title[t]] = (0.0, f"trùng tên gốc {t}")
        return sorted(((k, c, r) for k, (c, r) in out.items()), key=lambda x: -x[1])

    def info(self, nid):
        e = self.e[nid]
        return {"nid": nid, "han": e.get("ten_goc_han", ""), "vi": e.get("ten_viet_lien_quan", []),
                "links": [urllib.parse.unquote(l) for l in e.get("links", [])], "gz": sorted(self.nid2gz.get(nid, []))}


_REG = None
def registry():
    global _REG
    if _REG is None:
        _REG = Registry() if os.path.isfile(REGISTRY) else False
    return _REG or None


def read_text(path):
    if path.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8", errors="ignore") as f:
            return f.read()
    with open(path, encoding="utf-8", errors="ignore") as f:
        return f.read()


def _work(path):
    try:
        f = features(read_text(path))
    except Exception as e:  # file hỏng ⇒ bỏ qua
        print(f"[!] Không đọc được {path}: {e}", flush=True)
        f = None
    return path, f


# ---------------------------------------------------------------- liệt kê kho
def txt_title(path):
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            head = f.read(400)
        m = re.search(r"TITLE:\s*(.+)", head)
        if m:
            return m.group(1).strip()
    except OSError:
        pass
    return re.sub(r"-\d{3,4}$", "", os.path.splitext(os.path.basename(path))[0])


def list_library():
    """⇒ {đường dẫn tương đối: (đường dẫn đầy đủ, size, mtime)}"""
    out = {}
    for root, dirs, files in os.walk(LIB_DIR):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if f.endswith(".txt") or f.endswith(".txt.gz"):
                p = os.path.join(root, f)
                st = os.stat(p)
                out[os.path.relpath(p, ROOT_DIR).replace("\\", "/")] = (p, st.st_size, int(st.st_mtime))
    return out


def gz_titles():
    """Tên truyện các nguồn .gz lấy từ index.json của từng thư mục"""
    out = {}
    for d in os.listdir(LIB_DIR):
        p = os.path.join(LIB_DIR, d, "index.json")
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                for nid, info in json.load(f).items():
                    out[f"Truyện/{d}/{nid}.txt.gz"] = info.get("title", nid)
    return out


# ---------------------------------------------------------------- chỉ mục
class Index:
    def __init__(self):
        self.N, self.df, self.docs = 0, np.zeros(MASK + 1, dtype=np.int32), {}
        self.bg = None   # cụm 4 chữ sáo rỗng (đã sắp xếp)
        self.han = {}    # bản gốc chữ Hán alicesw: {tên file: {size, mtime, n, sh, id, title}}
        self._flat = self._flat_han = None

    # ---- lưu / nạp
    def save(self):
        tmp = CACHE + ".tmp"
        with open(tmp, "wb") as f:
            pickle.dump({"v": VERSION, "N": self.N, "df": self.df, "docs": self.docs, "bg": self.bg, "han": self.han,
                         "hv": HAN_VERSION, "hcc": cc_ok()}, f, protocol=5)
        os.replace(tmp, CACHE)

    def build_bg(self, workers=None):
        import random
        keys = sorted(k for k, d in self.docs.items() if d["n"])
        sample = random.Random(7).sample(keys, min(BG_SAMPLE, len(keys)))
        print(f"[*] Tìm cụm sáo rỗng từ {len(sample)} truyện ngẫu nhiên...", flush=True)
        with Pool(workers or os.cpu_count()) as pool:
            allg = np.concatenate(pool.map(_work_bg, [os.path.join(ROOT_DIR, k) for k in sample], chunksize=8))
        u, c = np.unique(allg, return_counts=True)
        self.bg = u[c >= BG_MIN]
        self.save()

    @classmethod
    def load_or_build(cls, rebuild=False, workers=None):
        idx = cls()
        if not rebuild and os.path.exists(CACHE):
            with open(CACHE, "rb") as f:
                d = pickle.load(f)
            if d.get("v") == VERSION:
                idx.N, idx.df, idx.docs, idx.bg = d["N"], d["df"], d["docs"], d.get("bg")
                # Phần chữ Hán dựng lại khi đổi cách đọc (HAN_VERSION) hoặc khi máy vừa cài / gỡ opencc (bản cũ không có
                # khoá "hcc" = dựng lúc chưa có opencc)
                same_cc = d.get("hcc", False) == cc_ok()
                idx.han = (d.get("han") or {}) if d.get("hv") == HAN_VERSION and same_cc else {}
        full = idx.update(workers)
        if full or idx.bg is None:
            idx.build_bg(workers)
        idx.update_han(workers)
        return idx

    # ---- bản gốc chữ Hán alicesw
    def update_han(self, workers=None):
        if not os.path.isdir(ORIGIN_DIR):
            return
        lib = {}
        for f in os.listdir(ORIGIN_DIR):
            if f.endswith(".txt"):
                st = os.stat(os.path.join(ORIGIN_DIR, f))
                lib[f] = (st.st_size, int(st.st_mtime))
        gone = [k for k in self.han if k not in lib]
        todo = [k for k, (sz, mt) in lib.items()
                if k not in self.han or self.han[k]["size"] != sz or self.han[k]["mtime"] != mt]
        for k in gone:
            del self.han[k]
        if todo:
            print(f"[*] Lập chỉ mục bản gốc chữ Hán alicesw: {len(todo)} truyện...", flush=True)
            t0 = time.time()
            with Pool(workers or os.cpu_count()) as pool:
                for path, f, nid, title in pool.imap_unordered(_work_han, [os.path.join(ORIGIN_DIR, k) for k in todo], chunksize=4):
                    k = os.path.basename(path)
                    sz, mt = lib[k]
                    self.han[k] = {"size": sz, "mtime": mt, "n": f["n"] if f else 0, "sh": f["sh"] if f else None,
                                   "id": nid, "title": title}
            print(f"[*] Xong bản gốc chữ Hán ({time.time() - t0:.0f}s)", flush=True)
        if todo or gone:
            self._flat_han = None
            self.save()

    def _flatten_han(self):
        if self._flat_han is None:
            keys = [k for k, d in self.han.items() if d["n"]]
            sh = np.concatenate([self.han[k]["sh"] for k in keys]) if keys else np.zeros(0, dtype=np.uint32)
            shd = np.repeat(np.arange(len(keys)), [len(self.han[k]["sh"]) for k in keys])
            nsh = np.array([len(self.han[k]["sh"]) for k in keys])
            self._flat_han = (keys, sh, shd, nsh)
        return self._flat_han

    def nhom(self, key):
        """Truyện trong Truyện/ thuộc nguồn Trung ⇒ thông tin nhóm (tên gốc chữ Hán, link, tên Việt)"""
        m = re.match(r"Truyện/4-alicesw/(\d+)\.txt\.gz$", key)
        if m:
            return {"han": "", "vi": [], "gz": [key],
                    "links": [f"https://www.alicesw.com/novel/{m.group(1)}.html"]}
        reg = registry()
        if reg and key in reg.gz2nid:
            return reg.info(reg.gz2nid[key])
        return None

    def query_han(self, text, exclude=None, top=10):
        """Truyện tiếng Trung ⇒ (số chữ Hán, [kết quả]) so với toàn văn gốc alicesw + vân tay registry"""
        body = HEAD_RE.sub("", text[:5000], count=1) + text[5000:]
        hs = han_text(body)
        f = han_features(hs)
        if f is None:
            return len(hs), []
        out = []
        keys, sh, shd, nsh = self._flatten_han()
        if keys:
            hit = np.bincount(shd[np.isin(sh, f["sh"])], minlength=len(keys))
            nq = max(len(f["sh"]), 1)
            chua = np.where(np.minimum(nq, nsh) >= 5, hit / np.maximum(np.minimum(nq, nsh), 1), 0)
            for i in np.argsort(-chua)[:top + 1]:
                k = keys[i]
                if os.path.join(ORIGIN_DIR, k) == exclude or chua[i] < TRUNG_1PHAN / 3:
                    continue
                c = float(chua[i])
                d = self.han[k]
                kl = "TRÙNG" if c >= TRUNG else "TRÙNG 1 PHẦN" if c >= TRUNG_1PHAN else "nghi - nên mở xem"
                gz = gz_key("4-alicesw", d["id"]) if d["id"] else ""
                out.append({"key": gz if gz in self.docs else f"../alicesw/downloaded/origin/{k}",
                            "title": d["title"] or k, "n": d["n"], "chua": c, "a_trong_b": float(hit[i] / nq),
                            "b_trong_a": float(hit[i] / max(nsh[i], 1)), "ket_luan": kl,
                            "muc": 4 if c >= TRUNG else 3 if c >= TRUNG_1PHAN else 1, "cach": "toàn văn gốc alicesw",
                            "nhom": {"han": "", "vi": [], "gz": [gz] if gz in self.docs else [],
                                     "links": [f"https://www.alicesw.com/novel/{d['id']}.html"] if d["id"] else []}})
        reg = registry()
        if reg:
            first = next((l.strip() for l in body.splitlines()[:30] if HAN_RE.search(l) and len(l.strip()) <= 80), "")
            for nid, cov, why in reg.match(hs, first)[:top]:
                info = reg.info(nid)
                kl, lv = (("TRÙNG", 4) if cov >= REG_TRUNG else ("nghi - nên mở xem", 1))
                name = info["han"] if info["han"] and info["han"] != "Chưa rõ" else (info["vi"][0] if info["vi"] else nid)
                out.append({"key": info["gz"][0] if info["gz"] else f"registry #{nid}", "title": name,
                            "n": 0, "chua": cov, "a_trong_b": 0.0, "b_trong_a": cov, "ket_luan": kl, "muc": lv,
                            "cach": f"registry: {why}", "nhom": info})
        out.sort(key=lambda r: (-r["muc"], -r["chua"]))
        return len(hs), out[:top]

    def check(self, text, exclude=None, top=10):
        """Tự chọn lớp so theo ngôn ngữ ⇒ (ngôn ngữ 'han'/'viet', số chữ, kết quả)"""
        if is_chinese(text):
            n, res = self.query_han(text, exclude, top)
            return "han", n, res
        n, res = self.query_text(text, exclude, top)
        for r in res:
            if r["muc"] >= 1:
                r["nhom"] = self.nhom(r["key"])
        return "viet", n, res

    def idf(self):
        return np.log((self.N + 1) / (self.df.astype(np.float32) + 1)).astype(np.float32)

    def vector(self, ids, cnt, idf, top=TOP_VEC):
        w = (1 + np.log(cnt.astype(np.float32))) * idf[ids]
        o = np.argsort(-w, kind="stable")[:top]
        ids, w = ids[o], w[o]
        nrm = float(np.sqrt((w * w).sum())) or 1.0
        return ids.astype(np.uint32), (w / nrm).astype(np.float32)

    # ---- cập nhật theo kho hiện tại
    def update(self, workers=None):
        lib = list_library()
        titles = gz_titles()
        gone = [k for k in self.docs if k not in lib]
        todo = [k for k, (p, sz, mt) in lib.items()
                if k not in self.docs or self.docs[k]["size"] != sz or self.docs[k]["mtime"] != mt]
        for k in gone:
            del self.docs[k]
        if not todo:
            if gone:
                self.save()
            return False
        full = not self.docs or len(todo) > 0.3 * len(lib)
        if full:
            self.N, self.df, self.docs = 0, np.zeros(MASK + 1, dtype=np.int32), {}
            todo = list(lib)
        print(f"[*] {'Lập chỉ mục kho' if full else 'Cập nhật chỉ mục'}: đọc {len(todo)} truyện"
              f" ({workers or os.cpu_count()} luồng)... lần đầu mất vài phút", flush=True)
        t0, raw, done = time.time(), {}, 0
        paths = {lib[k][0]: k for k in todo}
        with Pool(workers or os.cpu_count()) as pool:
            for path, f in pool.imap_unordered(_work, list(paths), chunksize=8):
                done += 1
                if done % 1000 == 0:
                    print(f"    {done}/{len(todo)}  ({time.time() - t0:.0f}s)", flush=True)
                if f is None:
                    continue
                k = paths[path]
                self.df[f.pop("uniq")] += 1
                self.N += 1
                raw[k] = f
        idf = self.idf()
        for k, f in raw.items():
            p, sz, mt = lib[k]
            ti, tw = self.vector(f["ids"], f["cnt"], idf)
            self.docs[k] = {"size": sz, "mtime": mt, "n": f["n"], "sh": f["sh"], "ti": ti, "tw": tw,
                            "title": titles.get(k) or (txt_title(p) if k.endswith(".txt") else os.path.basename(k))}
        # file quá ngắn / hỏng: ghi nhận để lần sau khỏi đọc lại
        for k in todo:
            if k not in raw:
                p, sz, mt = lib[k]
                self.docs[k] = {"size": sz, "mtime": mt, "n": 0, "sh": None, "ti": None, "tw": None, "title": os.path.basename(k)}
        print(f"[*] Xong: {self.N} truyện trong chỉ mục ({time.time() - t0:.0f}s)", flush=True)
        self._flat = None
        self.save()
        return full

    # ---- so 1 truyện với cả kho
    def _flatten(self):
        if self._flat is None:
            keys = [k for k, d in self.docs.items() if d["n"]]
            ti = np.concatenate([self.docs[k]["ti"] for k in keys])
            tw = np.concatenate([self.docs[k]["tw"] for k in keys])
            off = np.cumsum([0] + [len(self.docs[k]["ti"]) for k in keys[:-1]])
            sh = np.concatenate([self.docs[k]["sh"] for k in keys])
            shd = np.repeat(np.arange(len(keys)), [len(self.docs[k]["sh"]) for k in keys])
            nsh = np.array([len(self.docs[k]["sh"]) for k in keys])
            self._flat = (keys, ti, tw, off, sh, shd, nsh)
        return self._flat

    def khop4(self, qg, key):
        """Tỷ lệ cụm 4 chữ riêng (không sáo rỗng) chung, chia cho truyện ít cụm hơn"""
        try:
            g = grams4(read_text(os.path.join(ROOT_DIR, key)))
        except OSError:
            return 0.0
        g = g[~np.isin(g, self.bg, assume_unique=True)]
        return float(np.isin(qg, g, assume_unique=True).sum()) / max(min(len(qg), len(g)), 1)

    def query_text(self, text, exclude=None, top=10):
        """⇒ (số chữ, [dict(key, title, n, chua, a_trong_b, b_trong_a, tfidf, khop, ket_luan)]) giống nhất trước"""
        f = features(text)
        if f is None:
            return 0, []
        qg = grams4(text)
        qg = qg[~np.isin(qg, self.bg, assume_unique=True)]
        keys, ti, tw, off, sh, shd, nsh = self._flatten()
        qi, qw = self.vector(f["ids"], f["cnt"], self.idf(), top=TOP_RAW)
        dense = np.zeros(MASK + 1, dtype=np.float32)
        dense[qi] = qw
        cos = np.add.reduceat(dense[ti] * tw, off)
        hit = np.bincount(shd[np.isin(sh, f["sh"])], minlength=len(keys))
        nq = max(len(f["sh"]), 1)
        a_in_b = hit / nq                          # truyện cần check nằm trong truyện kho
        b_in_a = hit / np.maximum(nsh, 1)          # truyện kho nằm trong truyện cần check
        chua = np.where(np.minimum(nq, nsh) >= 5, hit / np.maximum(np.minimum(nq, nsh), 1), 0)
        score = np.maximum(chua * 1.5, cos)
        out = []
        for i in np.argsort(-score):
            k = keys[i]
            if k == exclude:
                continue
            c, t = float(chua[i]), float(cos[i])
            kh = self.khop4(qg, k)
            if c >= TRUNG:
                kl, lv = "TRÙNG", 4
            elif c >= TRUNG_1PHAN:
                kl, lv = "TRÙNG 1 PHẦN", 3
            elif kh >= GAN_TRUNG:
                kl, lv = "GẦN TRÙNG (khác bản dịch)", 2
            elif kh >= NGHI:
                kl, lv = "nghi - nên mở xem", 1
            else:
                kl, lv = "khác", 0
            d = self.docs[k]
            out.append({"key": k, "title": d["title"], "n": d["n"], "chua": c, "a_trong_b": float(a_in_b[i]),
                        "b_trong_a": float(b_in_a[i]), "tfidf": t, "khop": kh, "ket_luan": kl, "muc": lv})
            if len(out) >= RERANK:
                break
        out.sort(key=lambda r: (-r["muc"], -max(r["chua"], r["khop"]), -r["tfidf"]))
        return f["n"], out[:top]


# ---------------------------------------------------------------- dòng lệnh
def print_nhom(g):
    if not g:
        return
    if g.get("han") and g["han"] != "Chưa rõ":
        print(f"    ↳ tên gốc: {g['han']}")
    if g.get("vi"):
        print(f"    ↳ tên đã gặp: {' | '.join(g['vi'][:5])}")
    for l in g.get("links", [])[:4]:
        print(f"    ↳ link: {l}")
    if len(g.get("links", [])) > 4:
        print(f"    ↳ ... và {len(g['links']) - 4} link khác")
    if len(g.get("gz", [])) > 1:
        print(f"    ↳ có trong kho: {', '.join(g['gz'])}")


def print_result(path, lang, n, res):
    print("\n" + "=" * 100)
    print(f"Truyện: {path}  ({n:,} {'chữ Hán - so bản gốc' if lang == 'han' else 'chữ'})")
    print("=" * 100)
    if not n:
        print("  (quá ngắn, không so được)")
        return
    for i, r in enumerate(res, 1):
        print(f"{i:2}. [{r['ket_luan']}]  {r['title']}")
        print(f"    {r['key']}" + (f"  ({r['n']:,} chữ)" if r["n"] else ""))
        if lang == "han":
            print(f"    {r['cach']}: {r['chua']:.0%}" + (f" (truyện này trong kia {r['a_trong_b']:.0%},"
                  f" kia trong này {r['b_trong_a']:.0%})" if r["cach"].startswith("toàn văn") else " của vân tay 200 chữ"))
        else:
            print(f"    chép y: {r['chua']:.0%} (truyện này trong kia {r['a_trong_b']:.0%}, kia trong này {r['b_trong_a']:.0%})"
                  f"  |  cụm 4 chữ chung: {r['khop']:.1%}  |  TF-IDF {r['tfidf']:.2f}")
        print_nhom(r.get("nhom"))
    worst = res[0]["ket_luan"] if res else "khác"
    print("-" * 100)
    print("Kết luận:", "KHÔNG thấy truyện trùng trong kho" if worst == "khác" else f"có truyện {worst} - xem mục 1")
    if lang == "han":
        print(f"(Ngưỡng: toàn văn ≥{TRUNG:.0%} = TRÙNG, ≥{TRUNG_1PHAN:.0%} = TRÙNG 1 PHẦN; vân tay registry ≥{REG_TRUNG:.0%}"
              f" = TRÙNG, ≥{REG_NGHI:.0%} = nghi. Truyện chỉ có bản Việt không so được với truyện tiếng Trung.)")
    else:
        print(f"(Ngưỡng: chép y ≥{TRUNG:.0%} = TRÙNG, ≥{TRUNG_1PHAN:.0%} = TRÙNG 1 PHẦN;"
              f" cụm 4 chữ ≥{GAN_TRUNG:.0%} = GẦN TRÙNG, ≥{NGHI:.0%} = nghi)")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Check truyện trùng / gần trùng với kho Truyện/")
    ap.add_argument("paths", nargs="*", help="file .txt/.txt.gz hoặc thư mục")
    ap.add_argument("--rebuild", action="store_true", help="lập lại chỉ mục từ đầu")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--workers", type=int, default=None)
    a = ap.parse_args()
    idx = Index.load_or_build(a.rebuild, a.workers)
    files = []
    for p in a.paths:
        if os.path.isdir(p):
            files += [os.path.join(r, f) for r, _, fs in os.walk(p) for f in fs if f.endswith((".txt", ".txt.gz"))]
        else:
            files.append(p)
    for p in files:
        text = read_text(p)
        ab = os.path.abspath(p)
        rel = os.path.relpath(ab, ROOT_DIR).replace("\\", "/")
        lang, n, res = idx.check(text, exclude=ab if is_chinese(text) else rel, top=a.top)
        print_result(p, lang, n, res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
