# Tải truyện nguồn doctruyen14.net (mục "Truyện Sex Người Lớn") ⇒ ../alicesw/doctruyen14.net/txt/<slug>.txt
# rồi sync_nguon_khac.py nén sang Truyện/8-doctruyen14 cho web (thêm 2026-11-29).
#
#   python leech_doctruyen14.py              ⇒ tải truyện mới + truyện đã có mà trên web có cập nhật (ngày sửa đổi)
#   python leech_doctruyen14.py --limit 20   ⇒ thử 20 truyện
#   python leech_doctruyen14.py --recheck    ⇒ check trùng lại cả truyện lần trước đã bỏ vì trùng
#
# - Danh sách truyện qua WordPress API (/wp-json/wp/v2/posts?categories=2) ⇒ slug, link, ngày sửa, danh mục
# - Mỗi truyện chia nhiều trang /<slug>/2/, /<slug>/3/... (thanh wp-pagenavi ⇒ trang cuối)
# - CHECK TRÙNG TRƯỚC KHI TẢI HẾT: tải trang 1 (+ trang 2 nếu trang 1 ngắn) ⇒ check_trung.Index.check() so với cả kho Truyện/
#   + so với các truyện doctruyen14 đã tải ⇒ trùng (chép y / trùng 1 phần / khác bản dịch) thì BỎ, ghi lý do vào state
# - Bỏ truyện về trẻ vị thành niên (danh mục Học Sinh, Loli + tên có chữ học sinh/nữ sinh...) như các nguồn khác
# - Nhà mạng chặn doctruyen14 (lỗi bắt tay TLS) ⇒ tự bật Cloudflare WARP, xong tắt lại nếu do tool bật
# - State: ../alicesw/doctruyen14.net/state.json {slug: {mod, pages, st: ok|trung|minor|loi, ...}}
import os
import re
import sys
import json
import html
import time
import hashlib
import argparse
import subprocess
import threading
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(HERE))
ALICE_DIR = os.path.join(os.path.dirname(ROOT_DIR), "alicesw")
OUT_DIR = os.path.join(ALICE_DIR, "doctruyen14.net", "txt")
STATE = os.path.join(ALICE_DIR, "doctruyen14.net", "state.json")
WEB_KEY_DIR = "Truyện/8-doctruyen14"   # thư mục web ⇒ loại chính truyện này khi check trùng lúc cập nhật
# Truyện đã gỡ vì trùng (soat_trung_doctruyen14.py --go ghi, commit chung repo) ⇒ mọi máy bỏ qua, không tải lại
REMOVED_JSON = os.path.join(ROOT_DIR, "Truyện", "8-doctruyen14", "removed.json")
BASE = "https://doctruyen14.net"
CAT_MAIN = 2                          # Truyện Sex Người Lớn
CAT_SKIP = {38, 182}                  # Học Sinh, Loli ⇒ không đưa lên web
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
WARP = r"C:\Program Files\Cloudflare\Cloudflare WARP\warp-cli.exe"
MINOR = re.compile(r"loli|lolita|ấu dâm|ấu nữ|trẻ em|trẻ con|học sinh|nữ sinh|nam sinh|cấp (1|2|3)|tiểu học|trung học|"
                   r"shota|vị thành niên|"
                   # tuổi ghi bằng số / chữ (2026-11-29: lọt "Vào đời tuổi 16...", "...Cậu Con Trai 5 Tuổi", "Bé Gái")
                   r"(?<!\d)(?:[1-9]|1[0-7])\s*tuổi|tuổi\s*(?:[1-9]|1[0-7])(?!\d)|tuổi dậy thì|thiếu niên|bé gái|cậu bé|con nít", re.I)
DUP_LEVEL = 3                         # check_trung: 4 TRÙNG, 3 TRÙNG 1 PHẦN, 2 GẦN TRÙNG, 1 nghi. CHỈ gỡ bản SAO (muc>=3):
                                      # khác bản dịch (muc=2) GIỮ lại, để nút "Truyện trùng" bên người đọc lo (anh Thai chốt 2026-11-30)
HEADING = re.compile(r"^\s*(chương|chap|chapter|phần|hồi)\s*\d+", re.I | re.M)

_lock = threading.Lock()


# ---------------------------------------------------------------- mạng
def get(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": BASE + "/"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("utf-8", "replace"), dict(r.headers)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None, {}
            time.sleep(4 * (i + 1))
        except Exception:
            time.sleep(4 * (i + 1))
    return None, {}


def reachable():
    try:
        urllib.request.urlopen(urllib.request.Request(BASE + "/wp-json/", headers={"User-Agent": UA}), timeout=20).read(100)
        return True
    except Exception:
        return False


def ensure_net():
    """⇒ True nếu tool đã tự bật WARP (để tắt lại lúc xong)"""
    if reachable():
        return False
    if not os.path.exists(WARP):
        sys.exit("[!] Không vào được doctruyen14.net (nhà mạng chặn) và máy không có Cloudflare WARP")
    print("[*] Nhà mạng chặn doctruyen14.net ⇒ bật Cloudflare WARP...", flush=True)
    subprocess.run([WARP, "connect"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(30):
        time.sleep(1)
        if reachable():
            return True
    sys.exit("[!] Đã bật WARP mà vẫn không vào được doctruyen14.net")


# ---------------------------------------------------------------- danh sách + trang truyện
def list_posts():
    out, page = [], 1
    while True:
        txt, hd = get(f"{BASE}/wp-json/wp/v2/posts?categories={CAT_MAIN}&per_page=100&page={page}"
                      "&_fields=id,slug,link,modified,date,title,categories,tags")
        if not txt:
            break
        items = json.loads(txt)
        out += items
        total = int(hd.get("X-WP-TotalPages") or hd.get("x-wp-totalpages") or page)
        print(f"    danh sách: trang {page}/{total} ({len(out)} truyện)", flush=True)
        if page >= total or not items:
            break
        page += 1
    return out


def tag_names():
    """{tag_id: tên} của taxonomy "Thể Loại" (WP post_tag) — web chỉ dùng nhóm này (anh Thai chốt 2026-11-30)"""
    out, page = {}, 1
    while True:
        txt, hd = get(f"{BASE}/wp-json/wp/v2/tags?per_page=100&page={page}&_fields=id,name")
        if not txt:
            break
        items = json.loads(txt)
        for t in items:
            out[t["id"]] = html.unescape(t["name"]).strip()
        total = int(hd.get("X-WP-TotalPages") or hd.get("x-wp-totalpages") or page)
        if page >= total or not items:
            break
        page += 1
    return out


def page_text(h):
    """HTML 1 trang truyện ⇒ (chữ, trang cuối, tác giả)"""
    i = h.find('class="entry-content"')
    j = h.find("<!-- .entry-content", i)
    seg = h[i:j if j > 0 else len(h)]
    k = seg.find('<div class="wp-pagenavi"')
    nav, body = (seg[k:], seg[:k]) if k >= 0 else ("", seg)
    body = re.sub(r"<(script|style)\b.*?</\1>", "", body, flags=re.S | re.I)
    body = re.sub(r"<input[^>]*>", "", body)
    body = re.sub(r"<br\s*/?>|</p>|</div>|</h\d>", "\n", body, flags=re.I)
    body = html.unescape(re.sub(r"<[^>]+>", "", body.split(">", 1)[-1]))
    lines = [re.sub(r"[ \t\u00a0]+", " ", l).strip() for l in body.splitlines()]
    text = "\n\n".join(l for l in lines if l)
    last = max([int(n) for n in re.findall(r'href="[^"]*/(\d+)/"', nav)] + [1])
    m = re.search(r"Tác Giả:\s*</[^>]+>.*?<a[^>]*>([^<]+)</a>", h[:h.find('class="entry-content"')], re.S)
    return text, last, html.unescape(m.group(1)).strip() if m else ""


# ---------------------------------------------------------------- check trùng
class Dedup:
    def __init__(self):
        sys.path.insert(0, HERE)
        import check_trung as ct
        self.ct = ct
        print("[*] Nạp chỉ mục check trùng (lần đầu / kho đổi nhiều mất vài phút)...", flush=True)
        self.idx = ct.Index.load_or_build()
        # Tăng tốc (đo 2026-11-29: 1 lần check 6–13s, 96% là khop4 đọc + tách chữ lại toàn văn 40 truyện ứng viên):
        # - so kỹ 6 ứng viên giống nhất thay vì 40. TF-IDF / chép y vẫn xét cả kho. Thử trên 4 truyện trùng thật:
        #   chép y bắt ở bước lọc nhanh (không cần so kỹ); khác bản dịch đứng hạng 2 TF-IDF; từ hạng ~6 là truyện khác hẳn
        # - nhớ cụm 4 chữ của truyện trong kho (truyện dài hay lọt top nhiều lần) ⇒ không tách chữ lại
        ct.RERANK = 6
        from functools import lru_cache
        idx = self.idx

        @lru_cache(maxsize=600)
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
        self.mine = []   # [(slug, tập cụm)] truyện doctruyen14 đã tải ⇒ bắt trang đăng lại cùng truyện

    def add(self, slug, text):
        f = self.ct.features(text)
        if f is not None:
            self.mine.append((slug, set(f["sh"].tolist())))

    def check(self, slug, text):
        """⇒ None (không trùng) hoặc chuỗi lý do"""
        with _lock:
            _, n, res = self.idx.check(text, exclude=None, top=3)
            res = [r for r in res if not r["key"].startswith(WEB_KEY_DIR + "/")]
            if res and res[0]["muc"] >= DUP_LEVEL:
                r = res[0]
                return f"{r['ket_luan']}: {r['title']} ({r['key']})"
            f = self.ct.features(text)
            if f is None:
                return None
            q = set(f["sh"].tolist())
            for s, sh in self.mine:
                if s != slug and q and sh and len(q & sh) / min(len(q), len(sh)) >= self.ct.TRUNG:
                    return f"TRÙNG với truyện doctruyen14 đã tải: {s}"
        return None


# ---------------------------------------------------------------- tải 1 truyện
def story_tags(p, tagmap):
    """Thể Loại (WP tags) của 1 truyện ⇒ list tên, bỏ rỗng / trùng.
    Vài truyện gắn 1 tag kiểu cục hashtag "#truyensex #ngoaitinh ..." ⇒ tách từng hashtag (4% truyện, 2026-11-30)."""
    out = []
    for c in p.get("tags", []):
        t = tagmap.get(c, "")
        parts = t.split() if t.count("#") >= 2 else [t]
        for x in parts:
            x = x.lstrip("#").strip()
            if x and x != "Chưa phân loại" and x not in out:
                out.append(x)
    return out


def write_story(p, tagmap, author, pages, mod):
    # "Tên truyện – Update Chương 29" ⇒ bỏ đuôi cập nhật (đổi theo mỗi chương mới)
    title = re.sub(r"\s*[–\-]\s*(update|cập nhật)\b.*$", "", html.unescape(p["title"]["rendered"]), flags=re.I).strip()
    tags = story_tags(p, tagmap)
    has_head = any(HEADING.search(t) for t in pages)
    parts = []
    for n, t in enumerate(pages, 1):
        if len(pages) > 1 and not has_head:
            parts.append(f"==================== Phần {n} ====================")
        parts.append(t)
    head = ["=" * 60, f"  {title}", f"  Nguồn      : {p['link']}"]
    if author:
        head.append(f"  Tác giả    : {author}")
    head += [f"  Thể loại   : {', '.join(tags)}", f"  Ngày       : {mod[:10]}", "=" * 60, "", ""]
    tmp = os.path.join(OUT_DIR, p["slug"] + ".txt.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(head) + "\n\n".join(parts) + "\n")
    os.replace(tmp, os.path.join(OUT_DIR, p["slug"] + ".txt"))


def job(p, tagmap, dd, state, pool, stop, delay):
    """1 truyện: trang 1 ⇒ check trùng ⇒ các trang còn lại tải SONG SONG qua pool trang (truyện 230 trang không còn chậm)"""
    slug, mod = p["slug"], p["modified"]
    old = state.get(slug, {})

    def page(n):
        if stop.is_set():
            return None
        h, _ = get(p["link"] if n == 1 else p["link"].rstrip("/") + f"/{n}/")
        time.sleep(delay)
        return page_text(h) if h else None

    r1 = page(1)
    if not r1:
        return slug, {"st": "loi" if not stop.is_set() else "dung", "mod": "", "why": "không tải được trang 1"}
    t1, last, author = r1
    pages = [t1]
    # Truyện đã có (st ok) ⇒ chỉ là cập nhật chương mới, không check trùng nữa
    if old.get("st") != "ok":
        sample = t1
        if len(sample) < 3000 and last >= 2:
            r2 = page(2)
            if r2:
                pages.append(r2[0])
                sample = "\n\n".join(pages)
        why = dd.check(slug, sample) if dd else None
        if why:
            return slug, {"st": "trung", "mod": mod, "pages": last, "why": why}
    rest = list(range(len(pages) + 1, last + 1))
    for n, r in zip(rest, pool.map(page, rest)):
        if not r:
            return slug, {"st": "loi" if not stop.is_set() else "dung", "mod": "", "why": f"không tải được trang {n}/{last}"}
        pages.append(r[0])
    if not any(pages):
        return slug, {"st": "loi", "mod": "", "why": "trang rỗng"}
    write_story(p, tagmap, author, pages, mod)
    if dd:
        with _lock:
            dd.add(slug, "\n\n".join(pages[:2]))
    return slug, {"st": "ok", "mod": mod, "pages": last}


class Ui:
    """Báo tiến độ: cửa sổ (mặc định) hoặc dòng lệnh (--nogui)"""
    def __init__(self, q=None):
        self.q = q

    def log(self, s):
        print(s, flush=True) if self.q is None else self.q.put(("log", s))

    def step(self, s):
        print(s, flush=True) if self.q is None else self.q.put(("step", s))

    def prog(self, done, total, cnt, cur=""):
        if self.q is None:
            if done % 25 == 0 or done == total:
                print(f"  {done}/{total} | tải {cnt['ok']} | trùng (bỏ) {cnt['trung']} | lỗi {cnt['loi']}", flush=True)
        else:
            self.q.put(("prog", done, total, dict(cnt), cur))


def write_atomic(path, text):
    """Ghi .tmp + os.replace, retry khi Windows báo PermissionError [WinError 5] (diệt virus / VS Code giữ file)"""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    for i in range(20):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.25)
    os.replace(tmp, path)


WEB_INDEX = os.path.join(ROOT_DIR, "Truyện", "8-doctruyen14", "index.json")


def web_clean(names):
    """Chuẩn hoá tag giống sync_nguon_khac.clean_tags cho tag tiếng Việt (viết hoa đầu, bỏ trùng)."""
    out = []
    for t in names:
        t = t.strip()
        t = t[:1].upper() + t[1:] if t else t
        if t and t not in out:
            out.append(t)
    return out


def run_refresh(a, ui, stop):
    """--refresh-tags: cập nhật Thể Loại (WP tags) cho truyện đã có, KHÔNG tải lại nội dung.
    - Cập nhật thẳng web index.json (id = sha1(link)[:10] như sync) ⇒ web đổi ngay dù máy không có nguồn txt.
    - Nếu máy có file txt nguồn thì ghi lại luôn dòng "Thể loại" trong head cho khớp.
    Anh Thai chốt 2026-11-30: chỉ lấy Thể Loại."""
    import hashlib
    ui.step("Kiểm tra kết nối doctruyen14.net...")
    warp_on = ensure_net()
    if warp_on:
        ui.log("[*] Nhà mạng chặn ⇒ đã bật Cloudflare WARP (xong sẽ tắt lại)")
    try:
        ui.step("Lấy Thể Loại mới từ doctruyen14.net...")
        tagmap = tag_names()
        posts = list_posts()

        try:
            with open(WEB_INDEX, encoding="utf-8") as f:
                index = json.load(f)
        except FileNotFoundError:
            index = None
            ui.log(f"[!] Không thấy web index: {WEB_INDEX} ⇒ chỉ sửa file txt nguồn (nếu có)")

        rx = re.compile(r"(?m)^(\s*Thể loại\s*:\s*).*$")
        done, web_fix, txt_fix = 0, 0, 0
        for p in posts:
            if stop.is_set():
                break
            done += 1
            raw = story_tags(p, tagmap)
            # web index.json
            if index is not None:
                nid = hashlib.sha1(p["link"].encode("utf-8")).hexdigest()[:10]
                info = index.get(nid)
                if info is not None:
                    new_tags = web_clean(raw)
                    if info.get("tags") != new_tags:
                        info["tags"] = new_tags
                        web_fix += 1
            # file txt nguồn (chỉ khi máy có)
            fp = os.path.join(OUT_DIR, p["slug"] + ".txt")
            if os.path.exists(fp):
                with open(fp, encoding="utf-8") as f:
                    text = f.read()
                if rx.search(text):
                    new = rx.sub(lambda m: m.group(1) + ", ".join(raw), text, count=1)
                    if new != text:
                        write_atomic(fp, new)
                        txt_fix += 1
            if done % 200 == 0:
                ui.log(f"  ...đã quét {done} truyện (web {web_fix} · txt {txt_fix})")

        if index is not None and web_fix:
            write_atomic(WEB_INDEX, json.dumps(index, ensure_ascii=False, separators=(",", ":")))

        msg = f"{'Đã dừng' if stop.is_set() else 'Xong'}: quét {done} | sửa web {web_fix} | sửa txt nguồn {txt_fix}"
        ui.step(msg)
        ui.log(f"[OK] {msg}")
        if index is not None and web_fix:
            ui.log(f"     Đã ghi lại {WEB_INDEX} ⇒ mở lại web là thấy Thể Loại mới")
    finally:
        if warp_on:
            subprocess.run([WARP, "disconnect"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            ui.log("[*] Đã tắt lại Cloudflare WARP")
    return 0


def run(a, ui, stop):
    if getattr(a, "refresh_tags", False):
        return run_refresh(a, ui, stop)
    os.makedirs(OUT_DIR, exist_ok=True)
    try:
        with open(STATE, encoding="utf-8") as f:
            state = json.load(f)
    except FileNotFoundError:
        state = {}

    def save():
        tmp = STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=1)
        os.replace(tmp, STATE)

    ui.step("Kiểm tra kết nối doctruyen14.net...")
    warp_on = ensure_net()
    if warp_on:
        ui.log("[*] Nhà mạng chặn ⇒ đã bật Cloudflare WARP (xong sẽ tắt lại)")
    try:
        ui.step("Lấy danh sách truyện...")
        tagmap = tag_names()
        posts = list_posts()
        try:
            with open(REMOVED_JSON, encoding="utf-8") as f:
                removed = set(json.load(f).get("removed", {}))
        except (FileNotFoundError, ValueError):
            removed = set()
        todo, minor, drop = [], 0, 0
        for p in posts:
            title = html.unescape(p["title"]["rendered"])
            if set(p["categories"]) & CAT_SKIP or MINOR.search(title):
                minor += 1
                state[p["slug"]] = {"st": "minor", "mod": p["modified"]}
                continue
            if hashlib.sha1(p["link"].encode("utf-8")).hexdigest()[:10] in removed:
                drop += 1                      # đã gỡ vì trùng ⇒ không tải lại, xoá file nguồn nếu còn
                state[p["slug"]] = {"st": "trung", "mod": p["modified"], "why": "đã gỡ (removed.json)"}
                fp = os.path.join(OUT_DIR, p["slug"] + ".txt")
                if os.path.exists(fp):
                    os.remove(fp)
                continue
            o = state.get(p["slug"], {})
            if o.get("st") == "ok" and o.get("mod") == p["modified"]:
                continue                       # không đổi
            if o.get("st") == "trung" and not a.recheck:
                continue                       # đã check: trùng
            todo.append(p)
        if a.limit:
            todo = todo[:a.limit]
        have = sum(1 for o in state.values() if o.get("st") == "ok")
        ui.log(f"[*] {len(posts)} truyện trên trang | bỏ {minor} vị thành niên | bỏ {drop} đã gỡ (trùng)"
               f" | đã có {have} | cần xử lý {len(todo)}")
        if not todo:
            ui.step("Không có truyện mới / chương mới.")
            return 0

        dd = None
        if not a.no_check:
            ui.step("Nạp chỉ mục check trùng (kho đổi nhiều thì mất vài phút)...")
            dd = Dedup()
            for s, o in state.items():   # truyện đã tải các lần trước ⇒ đưa vào bộ so nội bộ
                fp = os.path.join(OUT_DIR, s + ".txt")
                if o.get("st") == "ok" and os.path.exists(fp):
                    with open(fp, encoding="utf-8") as f:
                        dd.add(s, f.read(20000))

        ui.step(f"Đang tải {len(todo)} truyện ({a.threads} truyện cùng lúc, {a.page_threads} trang cùng lúc)...")
        cnt, done = {"ok": 0, "trung": 0, "loi": 0, "dung": 0}, 0
        ui.prog(0, len(todo), cnt)
        with ThreadPoolExecutor(a.page_threads) as pool, ThreadPoolExecutor(a.threads) as ex:
            futs = [ex.submit(job, p, tagmap, dd, state, pool, stop, a.delay) for p in todo]
            for fut in as_completed(futs):
                if fut.cancelled():
                    continue
                slug, r = fut.result()
                with _lock:
                    if r["st"] != "dung":
                        state[slug] = r
                    cnt[r["st"]] = cnt.get(r["st"], 0) + 1
                    done += 1
                    if r["st"] == "ok":
                        ui.log(f"  + {slug} ({r['pages']} trang)")
                    elif r["st"] != "dung":
                        ui.log(f"  - [{'TRÙNG, bỏ' if r['st'] == 'trung' else 'LỖI'}] {slug}: {r.get('why', '')}")
                    ui.prog(done, len(todo), cnt, slug)
                    if done % 25 == 0:
                        save()
                if stop.is_set():
                    for f in futs:
                        f.cancel()
        save()
        msg = f"{'Đã dừng' if stop.is_set() else 'Xong'}: tải {cnt['ok']} | trùng (bỏ) {cnt['trung']} | lỗi {cnt['loi']}"
        ui.step(msg)
        ui.log(f"[OK] {msg} ⇒ {OUT_DIR}")
        ui.log('     Lý do từng truyện bỏ: state.json (st = trung). Đưa lên web: chạy "2. Cập nhật web.bat"')
    finally:
        if warp_on:
            subprocess.run([WARP, "disconnect"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            ui.log("[*] Đã tắt lại Cloudflare WARP")
    return 0


BG, BG2, BG3, FG, MUTED, ACCENT = "#18181b", "#27272a", "#3f3f46", "#e4e4e7", "#a1a1aa", "#fe628e"  # như update_truyencogiaothao.py


def gui(a):
    import queue
    import tkinter as tk
    from tkinter import ttk
    from tkinter.scrolledtext import ScrolledText
    q, stop = queue.Queue(), threading.Event()
    root = tk.Tk()
    root.title("Tải truyện — doctruyen14")
    root.geometry("860x580")
    root.configure(bg=BG)
    st = ttk.Style(root)
    st.theme_use("clam")
    st.configure("P.Horizontal.TProgressbar", troughcolor=BG2, background=ACCENT, bordercolor=BG2, lightcolor=ACCENT, darkcolor=ACCENT)

    def lbl(text="", fg=FG, size=10, bold=False):
        w = tk.Label(root, text=text, bg=BG, fg=fg, font=("Segoe UI", size, "bold" if bold else "normal"), anchor="w", justify="left")
        w.pack(fill="x", padx=14, pady=(6, 0))
        return w

    lbl(f"Nguồn: doctruyen14.net (Truyện Sex Người Lớn)  →  {os.path.relpath(OUT_DIR, os.path.dirname(ROOT_DIR))}", ACCENT, 11, True)
    step = lbl("Đang khởi động...", FG, 11, True)
    bar = ttk.Progressbar(root, style="P.Horizontal.TProgressbar", mode="determinate")
    bar.pack(fill="x", padx=14, pady=(8, 0))
    cur = lbl("", MUTED)
    counts = lbl("Đã xử lý: 0   ·   Tải mới: 0   ·   Trùng (bỏ): 0   ·   Lỗi: 0", FG)
    btns = tk.Frame(root, bg=BG)
    btns.pack(side="bottom", fill="x", padx=14, pady=(0, 12))
    text = ScrolledText(root, bg=BG2, fg=FG, insertbackground=FG, font=("Consolas", 9), relief="flat", wrap="word", state="disabled")
    text.pack(fill="both", expand=True, padx=14, pady=8)
    bs = dict(bg=BG3, fg=FG, activebackground=ACCENT, activeforeground="#fff", relief="flat", font=("Segoe UI", 10), padx=16, pady=4, cursor="hand2")
    flags = {"closing": False, "t0": None}

    def on_stop():
        if not stop.is_set():
            stop.set()
            stop_btn.config(state="disabled")
            q.put(("log", "[*] Đang dừng: chờ các truyện đang tải dở... (truyện dở không ghi, lần sau tải lại)"))

    def on_close():
        if th.is_alive():
            flags["closing"] = True
            on_stop()
            close_btn.config(state="disabled", text="Đang dừng...")
        else:
            root.destroy()

    close_btn = tk.Button(btns, text="Đóng", command=on_close, **bs)
    close_btn.pack(side="right")
    stop_btn = tk.Button(btns, text="Dừng", command=on_stop, **bs)
    stop_btn.pack(side="right", padx=8)
    root.protocol("WM_DELETE_WINDOW", on_close)

    def work():
        try:
            run(a, Ui(q), stop)
        except SystemExit as e:
            q.put(("step", str(e)))
        except Exception as e:
            import traceback
            q.put(("log", traceback.format_exc()))
            q.put(("step", f"Lỗi: {e}"))
        q.put(("end",))

    def add(line):
        text.config(state="normal")
        text.insert("end", line + "\n")
        text.see("end")
        text.config(state="disabled")

    def poll():
        try:
            while True:
                kind, *x = q.get_nowait()
                if kind == "log":
                    add(x[0])
                elif kind == "step":
                    step.config(text=x[0])
                elif kind == "prog":
                    done, total, c, slug = x
                    if flags["t0"] is None:
                        flags["t0"] = time.time()
                    bar.config(maximum=max(1, total), value=done)
                    el = time.time() - flags["t0"]
                    eta = f"   ·   còn khoảng {int(el / done * (total - done) / 60) + 1} phút" if done >= 5 else ""
                    counts.config(text=f"Đã xử lý: {done}/{total}   ·   Tải mới: {c['ok']}   ·   Trùng (bỏ): {c['trung']}"
                                       f"   ·   Lỗi: {c['loi']}{eta}")
                    if slug:
                        cur.config(text=f"Vừa xong: {slug}")
                elif kind == "end":
                    stop_btn.config(state="disabled")
                    if flags["closing"]:
                        root.destroy()
                        return
        except queue.Empty:
            pass
        root.after(150, poll)

    class W:
        """print() ở chỗ khác (check_trung...) ⇒ vào khung nhật ký"""
        def write(self, s):
            for l in s.splitlines():
                if l.strip():
                    q.put(("log", l.rstrip()))
            return len(s)

        def flush(self):
            pass

    sys.stdout = sys.stderr = W()
    th = threading.Thread(target=work, daemon=True)
    th.start()
    poll()
    root.mainloop()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="chỉ xử lý N truyện (thử)")
    ap.add_argument("--recheck", action="store_true", help="check trùng lại cả truyện lần trước bỏ vì trùng")
    ap.add_argument("--refresh-tags", action="store_true", help="ghi lại dòng Thể loại của truyện đã tải (không tải lại nội dung)")
    ap.add_argument("--no-check", action="store_true", help="KHÔNG check trùng (không nên)")
    ap.add_argument("--threads", type=int, default=12, help="số truyện tải cùng lúc")
    ap.add_argument("--page-threads", type=int, default=32, help="số trang tải cùng lúc (chung mọi truyện)")
    ap.add_argument("--delay", type=float, default=0.1)
    ap.add_argument("--nogui", action="store_true", help="chạy dòng lệnh, không mở cửa sổ")
    a = ap.parse_args()
    if a.nogui:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        return run(a, Ui(), threading.Event())
    gui(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
