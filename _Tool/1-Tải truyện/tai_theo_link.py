# Tải truyện THEO LINK (cửa sổ) — anh Thai chốt 2026-11-30: dán 1 hoặc nhiều link ⇒ tải ⇒ tự cập nhật web trên máy.
# Chạy bằng "_Tool/1. Tải truyện mới.bat". Ô link nhớ giữa các lần mở (tai_theo_link.json); mặc định có 2 LINK TRANG NGUỒN
# (truyencogiaothaox.net, doctruyen14.net/truyen-sex-nguoi-lon/) = quét cả nguồn: truyện mới đăng + chương mới.
#   - Trang nguồn truyencogiaothao ⇒ đúng luồng bat 4 (update_truyencogiaothao.Updater.run).
#   - Trang nguồn doctruyen14 ⇒ lấy danh sách bài chuyên mục, so với truyện ĐANG CÓ trên web (index.json; lần đầu lấy ngày t
#     làm mốc), chỉ tải truyện mới / bài có sửa. Truyện mới vẫn gỡ BẢN SAO y hệt (check_trung, DUP_LEVEL 3).
# Link truyện lẻ:
#   - truyencogiaothao (https://truyencogiaothaox.net): dán link truyện hoặc link chương đều được.
#     Truyện chưa có ⇒ tải mới (leech_truyencogiaothao.leech_story). Đã có ⇒ CHỈ nối chương mới (Updater.do_append của
#     update_truyencogiaothao.py — ghi `was` = uid cũ để web không mất lịch sử nghe khi file đổi tên slug-NNNN.txt).
#     Ghi ngày / tag / tác giả vào giaothao_meta.json (web dùng để xếp "Mới nhất" + hiện tag).
#   - doctruyen14 (https://doctruyen14.net): tìm bài qua WordPress API theo slug trong link ⇒ tải (leech_doctruyen14.job)
#     ⇒ ghi THẲNG 1 file <id>.txt.gz + gộp vào Truyện/8-doctruyen14/index.json (đúng định dạng sync_nguon_khac).
#     ⚠️ KHÔNG chạy sync_nguon_khac: sync xoá mọi .gz không có trong thư mục nguồn alicesw/doctruyen14.net/txt ⇒ máy chưa có
#     đủ nguồn (vd máy này) mà tạo thư mục với 1 truyện rồi sync là MẤT SẠCH ~1.700 truyện doctruyen14 trên web.
#     Vì vậy chỉ lưu txt vào thư mục nguồn khi máy ĐÃ CÓ thư mục đó; không có thì tải ra thư mục tạm rồi xoá.
#   - Bỏ truyện về trẻ vị thành niên và truyện doctruyen14 đã gỡ vì trùng (removed.json).
#     Không check trùng toàn kho (người dùng tự chọn truyện; bản dịch khác đã có nút "Bản trùng" trên web lo).
# Xong tự chạy auto_sort_giaothao.py (chia thể loại, khi có truyện giaothao) + update_index.py (làm lại stories.json).
# KHÔNG push — muốn đưa lên web online thì chạy "2. Cập nhật web.bat".
import os
import re
import sys
import json
import gzip
import html
import time
import queue
import shutil
import hashlib
import tempfile
import threading
import subprocess
import webbrowser
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

TOOL_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_TOOL_DIR = os.path.join(os.path.dirname(TOOL_DIR), "2-Cập nhật web")
sys.path.insert(0, TOOL_DIR)
sys.path.insert(0, WEB_TOOL_DIR)
import leech_truyencogiaothao as L      # noqa: E402  tải truyện giaothao
import update_truyencogiaothao as U     # noqa: E402  nối chương, meta, chạy script cập nhật web, GUI QueueWriter
import leech_doctruyen14 as D           # noqa: E402  WARP, Thể loại, tải 1 truyện doctruyen14
import sync_nguon_khac as S             # noqa: E402  đọc khối đầu txt ⇒ thông tin web (id, tag, ngày...)

DT_WEB_DIR = os.path.join(L.ROOT_DIR, "Truyện", "8-doctruyen14")
DT_INDEX = os.path.join(DT_WEB_DIR, "index.json")
# Nhớ giữa các lần mở tool: {"links": chữ trong ô link, "dt14_mod": {slug: ngày sửa trên web lúc tải}}
# ⇒ mở lại tool điền sẵn link lần trước (anh Thai chốt 2026-11-30), bấm Tải lại chỉ lấy phần mới
STATE_FILE = os.path.join(TOOL_DIR, "tai_theo_link.json")
_state_lock = threading.Lock()
BG, BG2, BG3, FG, MUTED, ACCENT = U.BG, U.BG2, U.BG3, U.FG, U.MUTED, U.ACCENT


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def update_state(**kv):
    """Ghi vài khoá vào file nhớ (GUI ghi links, luồng tải ghi dt14_mod ⇒ khoá chung cho khỏi ghi đè nhau)"""
    with _state_lock:
        d = load_state()
        d.update(kv)
        D.write_atomic(STATE_FILE, json.dumps(d, ensure_ascii=False, indent=1))


# =====================================================================
# Đọc link
# =====================================================================
DT_CAT_SLUG = "truyen-sex-nguoi-lon"          # chuyên mục doctruyen14 mà leech_doctruyen14 tải (CAT_MAIN = 2)
# Link mặc định trong ô (anh Thai chốt 2026-11-30) = 2 trang nguồn ⇒ bấm Tải là quét cả nguồn: truyện mới + chương mới
DEFAULT_LINKS = f"{U.SITE}/\n{D.BASE}/{DT_CAT_SLUG}/"


def parse_links(text):
    """Chữ trong ô dán ⇒ [(nguồn, khoá, link chuẩn | [slug ứng viên], link gốc)] bỏ trùng; nguồn None = không hỗ trợ.
    Link chương truyencogiaothao (…/truyen/<slug>/chuong-5/) ⇒ quy về link truyện. doctruyen14 trang n (…/<slug>/2/) ⇒ bỏ số.
    Link TRANG NGUỒN ⇒ "gt_all" (trang chủ / trang danh sách truyencogiaothao), "dt_all" (trang chủ / chuyên mục
    Truyện Sex Người Lớn của doctruyen14) = quét cả nguồn."""
    out, seen = [], set()
    for tok in re.split(r"[\s,]+", text):
        tok = tok.strip().strip("\"'<>()[]")
        if not tok or ("." not in tok and "http" not in tok):
            continue
        u = tok if re.match(r"https?://", tok, re.I) else "https://" + tok
        pr = urllib.parse.urlparse(u)
        host = pr.netloc.lower()
        parts = [urllib.parse.unquote(p) for p in pr.path.split("/") if p]
        if "truyencogiaothao" in host:
            if "truyen" in parts and parts.index("truyen") + 1 < len(parts):
                slug = parts[parts.index("truyen") + 1]
                item = ("gt", slug, f"{U.SITE}/truyen/{slug}/", tok)   # tên miền cũ đã chết ⇒ luôn dùng tên miền hiện tại
            elif not parts or parts[0] == "page":
                item = ("gt_all", "*", U.SITE + "/", tok)
            else:
                item = (None, tok, None, tok)
        elif "doctruyen14" in host:
            slugs = [p for p in parts if not p.isdigit()]
            if not parts or DT_CAT_SLUG in parts:
                item = ("dt_all", "*", None, tok)
            else:
                item = ("dt", slugs[-1], slugs, tok) if slugs else (None, tok, None, tok)
        else:
            item = (None, tok, None, tok)
        key = (item[0], item[1])
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def list_dt_posts(after=None):
    """Bài chuyên mục Truyện Sex Người Lớn (như leech_doctruyen14.list_posts) — có `after` (YYYY-MM-DD) ⇒ chỉ bài SỬA từ
    ngày đó (WP modified_after) ⇒ 1 trang thay vì ~19. Trang web bỏ qua tham số thì vẫn đúng (lọc theo nhớ từng truyện)."""
    out, page = [], 1
    q = f"&modified_after={after}T00:00:00" if after else ""
    while True:
        txt, hd = D.get(f"{D.BASE}/wp-json/wp/v2/posts?categories={D.CAT_MAIN}&per_page=100&page={page}{q}"
                        "&_fields=id,slug,link,modified,date,title,categories,tags")
        if not txt:
            return None            # lỗi mạng (không có bài mới thì trang trả "[]", không phải rỗng) ⇒ KHÔNG được dời mốc
        items = json.loads(txt)
        out += items
        total = int(hd.get("X-WP-TotalPages") or hd.get("x-wp-totalpages") or page)
        print(f"    danh sách: trang {page}/{max(total, 1)} ({len(out)} truyện)", flush=True)
        if page >= total or not items:
            break
        page += 1
    return out


def last_run_text(mem):
    """Dòng "lần quét trót lọt gần nhất" của 2 nguồn (như bat 5 alicesw)"""
    return (f"Lần quét cả nguồn trót lọt gần nhất: truyencogiaothao {mem.get('gt_last_run') or 'chưa có'}  ·  "
            f"doctruyen14 {mem.get('dt14_last_run') or 'chưa có'}")


def replace_retry(tmp, dst):
    """os.replace thử lại khi Windows báo PermissionError [WinError 5] (diệt virus / VS Code giữ file) — như playbook"""
    for _ in range(20):
        try:
            os.replace(tmp, dst)
            return
        except PermissionError:
            time.sleep(0.25)
    os.replace(tmp, dst)


# =====================================================================
# Luồng chạy (luồng nền, báo GUI qua ui(kind, *args): log / step / prog / cur / count)
# =====================================================================
class LinkWorker:
    def __init__(self, ui):
        self.ui = ui
        self.up = U.Updater(ui)        # dùng lại: do_append (nối chương + was), run_script, bộ đếm, cờ dừng
        self.stop = self.up.stop
        self.full = False              # True = quét cả danh sách, bỏ mốc lần trước (--quet-het)

    def log(self, msg):
        self.ui("log", msg)

    def bump(self, k, n=1):
        self.up.bump(k, n)

    def run(self, items):
        self.stop.clear()
        self.up.count = {"new": 0, "upd": 0, "chap": 0, "skip": 0, "err": 0}
        self.up.retry_err = 0
        self.ui("count", dict(self.up.count))
        gt = [it for it in items if it[0] == "gt"]
        dt = [it for it in items if it[0] == "dt"]
        gt_all = any(it[0] == "gt_all" for it in items)
        dt_all = any(it[0] == "dt_all" for it in items)
        for it in items:
            if it[0] is None:
                self.log(f"[!] Không nhận ra link truyện (chỉ hỗ trợ truyencogiaothao, doctruyen14): {it[3]}")
                self.bump("err")
        self.need_sort = self.need_index = False
        if gt_all:
            # Trang nguồn truyencogiaothao ⇒ đúng luồng mục truyencogiaothao của "4. Tải và cập nhật truyện.bat" (nối chương mới cho truyện đã có
            # + tải truyện mới đăng, dừng sớm khi gặp trang không có gì mới). Bước cuối đã tự chạy auto_sort + update_index.
            self.log("[*] truyencogiaothao: quét cả nguồn (truyện mới + chương mới)...")
            start = time.strftime("%Y-%m-%d %H:%M")
            self.up.full = self.full
            self.up.run()
            if U.load_meta().get("_done"):        # Updater ghi _done = quét hết, không lỗi, không bấm Dừng
                update_state(gt_last_run=start)
                self.log(f"[*] Ghi mốc lần quét truyencogiaothao: {start}")
            else:
                self.log("[*] truyencogiaothao có lỗi / chưa quét đủ ⇒ giữ mốc cũ để lần sau quét lại.")
        if gt and not self.stop.is_set():
            self.run_giaothao(gt)
        if (dt or dt_all) and not self.stop.is_set():
            self.run_doctruyen14(dt, dt_all)

        # Cập nhật web: luôn chạy khi đã ghi gì (kể cả bấm Dừng giữa chừng) — file giaothao đổi tên khi nối chương
        # ⇒ stories.json phải theo, không thì web trỏ file cũ đã xoá
        if self.need_index:
            self.ui("step", "Cập nhật web trên máy: chia thể loại + làm lại stories.json...")
            self.ui("cur", "")
            if self.need_sort:
                self.up.run_script(os.path.join(WEB_TOOL_DIR, "auto_sort_giaothao.py"))
            self.up.run_script(os.path.join(WEB_TOOL_DIR, "update_index.py"))
        c = self.up.count
        self.ui("step", ("Đã dừng" if self.stop.is_set() else "Xong") + f" — {c['new']} truyện mới, {c['upd']} truyện có chương mới, "
                f"{c['skip']} bỏ qua, {c['err']} lỗi")
        if self.need_index:
            self.log("[OK] Web trên máy đã cập nhật. Muốn đưa lên web online: chạy \"2. Cập nhật web.bat\" (bước push).")

    # ---------------------------------------------------------------- truyencogiaothao
    def run_giaothao(self, items):
        meta = U.load_meta()
        self.ui("step", "truyencogiaothao: quét kho truyện...")
        kho, known = U.scan_kho()
        indexed = False
        n = len(items)
        for i, (_, slug_hint, url, _raw) in enumerate(items):
            if self.stop.is_set():
                break
            self.ui("prog", i, n)
            self.ui("step", f"truyencogiaothao {i + 1}/{n}: đọc trang truyện")
            self.ui("cur", url)
            try:
                info = L.fetch_story(url)
            except Exception as ex:
                info = None
                self.log(f"[!] Lỗi đọc trang truyện {url}: {ex}")
            if not info or info["guessed"] or not info["chapters"]:
                if info:
                    self.log(f"[!] {url}: không đọc được danh sách chương — thử lại sau.")
                self.bump("err")
                continue
            slug, ch = info["slug"], info["chapters"]
            e = {"slug": slug, "title": info["title"], "last": ch[-1]["url"], "date": info.get("updated")}
            self.ui("cur", info["title"])
            try:
                if slug in kho:
                    old_n = kho[slug][0]
                    if len(ch) > old_n:
                        self.ui("step", f"truyencogiaothao {i + 1}/{n}: nối {len(ch) - old_n} chương mới")
                        before = self.up.count["upd"]
                        self.up.do_append(meta, e, info, kho[slug])   # tự log + đếm + ghi was
                        if self.up.count["upd"] > before:
                            self.need_sort = self.need_index = True
                    else:
                        U.set_meta(meta, e, info)                    # cập nhật ngày / tag nếu trang đổi
                        self.need_index = True
                        self.bump("skip")
                        self.log(f"[=] {info['title']}: đã đủ {old_n} chương, không có chương mới.")
                elif slug in known:
                    self.bump("skip")
                    self.log(f"[-] {info['title']}: đã có trong kho nhưng là file lỗi / đánh dấu trùng (tên bắt đầu bằng _ "
                             f"hoặc nằm thư mục z…) ⇒ không tự cập nhật.")
                else:
                    if not indexed:
                        self.ui("step", "truyencogiaothao: lập bảng check trùng tên / nội dung (1 lần)...")
                        L.pre_scan_storage()
                        indexed = True
                    self.ui("step", f"truyencogiaothao {i + 1}/{n}: tải truyện mới ({len(ch)} chương)")
                    name = L.leech_story(url, info)
                    U.set_meta(meta, e, info)
                    if name:
                        known.add(slug)
                        self.need_sort = self.need_index = True
                        self.bump("new")
                        self.bump("chap", len(ch))
                        if name.startswith("_"):
                            self.bump("err")
                            self.log(f"[!] {name}: có chương tải lỗi (file tên bắt đầu bằng _).")
                    else:
                        self.bump("skip")                            # leech đã in lý do (trùng tên / trùng nội dung)
            except Exception as ex:
                self.log(f"[!] Lỗi tải {slug}: {ex}")
                self.bump("err")
            U.save_meta(meta)
        self.ui("prog", n, n)

    # ---------------------------------------------------------------- doctruyen14
    def run_doctruyen14(self, items, crawl):
        """items = link truyện lẻ; crawl = có link trang nguồn ⇒ quét cả chuyên mục Truyện Sex Người Lớn.
        So với truyện ĐANG CÓ trên web (index.json) — máy không có thư mục nguồn / state.json vẫn chạy đúng."""
        n_job = len(items) + (1 if crawl else 0)
        if not os.path.exists(DT_INDEX):
            # Không có index web ⇒ ghi mới chỉ 1 truyện sẽ làm web mất cả nguồn ⇒ dừng
            self.log(f"[!] Không thấy {DT_INDEX} ⇒ không tải doctruyen14 (tránh ghi đè danh sách truyện trên web).")
            self.bump("err", n_job)
            return
        warp_on, tmp_dir, orig_out = False, None, D.OUT_DIR
        try:
            self.ui("step", "doctruyen14: kiểm tra kết nối...")
            try:
                warp_on = D.ensure_net()
            except SystemExit as ex:                                  # không vào được trang, không có WARP
                self.log(str(ex))
                self.bump("err", n_job)
                return
            if warp_on:
                self.log("[*] Nhà mạng chặn doctruyen14.net ⇒ đã bật Cloudflare WARP (xong sẽ tắt lại).")
            self.ui("step", "doctruyen14: lấy danh sách Thể loại...")
            tagmap = D.tag_names()
            tmap = S.load_tag_map()
            try:
                with open(D.REMOVED_JSON, encoding="utf-8") as f:
                    removed = json.load(f).get("removed", {})
            except (FileNotFoundError, ValueError):
                removed = {}
            have_src = os.path.isdir(D.OUT_DIR)                       # máy có đủ thư mục nguồn txt?
            if have_src:
                out_dir = D.OUT_DIR
                try:
                    with open(D.STATE, encoding="utf-8") as f:
                        state = json.load(f)
                except (FileNotFoundError, ValueError):
                    state = {}
            else:
                # tạm phải CÙNG Ổ với S.ALICE_DIR: read_info gọi relpath(path, ALICE_DIR) — Temp ở C: ⇒ lỗi "path is on mount 'C:'"
                out_dir = tmp_dir = tempfile.mkdtemp(prefix="doctruyen14_", dir=os.path.dirname(S.ALICE_DIR))
                state = {}
            with open(DT_INDEX, encoding="utf-8") as f:
                index = json.load(f)
            mem = load_state()
            local_mod = mem.get("dt14_mod", {})      # slug ⇒ ngày sửa trên trang lúc đã đưa lên web (máy không có state.json)
            local_dup = mem.get("dt14_trung", {})    # slug ⇒ ngày sửa lúc check thấy là bản sao ⇒ lần sau khỏi tải / check lại
            D.OUT_DIR = out_dir                                       # write_story của leech ghi vào đây

            # Gom việc: (bài WordPress, link gốc — None nếu lấy từ quét chuyên mục)
            work, seen = [], set()
            for _, _key, slugs, raw in items:
                if self.stop.is_set():
                    break
                self.ui("step", "doctruyen14: tìm truyện theo link...")
                self.ui("cur", raw)
                p = self.find_post(slugs)
                if not p:
                    self.log(f"[!] Không tìm thấy truyện doctruyen14 theo link: {raw}")
                    self.bump("err")
                elif p["slug"] not in seen:
                    seen.add(p["slug"])
                    work.append((p, raw))
            crawl_start, posts = time.strftime("%Y-%m-%d %H:%M"), None
            if crawl and not self.stop.is_set():
                last = mem.get("dt14_last_run")
                after = None
                if last and not self.full:   # như bat 5: lùi 1 ngày so với lần quét trót lọt gần nhất cho thư thả
                    after = time.strftime("%Y-%m-%d", time.localtime(time.mktime(time.strptime(last[:10], "%Y-%m-%d")) - 86400))
                self.log(f"[*] doctruyen14: lần quét trót lọt gần nhất {last or 'chưa có'} ⇒ "
                         + (f"chỉ lấy bài sửa từ {after}." if after else "lấy cả danh sách."))
                self.ui("step", "doctruyen14: lấy danh sách truyện chuyên mục Truyện Sex Người Lớn...")
                posts = list_dt_posts(after)
                if posts is None:
                    self.log("[!] doctruyen14: không lấy được danh sách truyện — thử lại sau.")
                    self.bump("err")
                for p in posts or []:
                    if p["slug"] not in seen:
                        seen.add(p["slug"])
                        work.append((p, None))

            # Lọc trước khi tải. Truyện từ quét chuyên mục thì chỉ ghi tổng (không in 1.700 dòng "không đổi")
            todo, quiet, base_new = [], {"minor": 0, "removed": 0, "same": 0, "dup": 0}, False
            for p, raw in work:
                title = html.unescape(p["title"]["rendered"])
                nid = hashlib.sha1(p["link"].encode("utf-8")).hexdigest()[:10]
                why = None
                if set(p.get("categories", [])) & D.CAT_SKIP or D.MINOR.search(title):
                    why = ("minor", f"[-] {title}: truyện về trẻ vị thành niên ⇒ không đưa lên web.")
                elif nid in removed:
                    why = ("removed", f"[-] {title}: đã gỡ vì trùng ({removed[nid]}) ⇒ bỏ qua.")
                elif local_dup.get(p["slug"]) == p["modified"]:
                    why = ("dup", f"[-] {title}: là bản sao truyện đã có (đã check lần trước) ⇒ bỏ qua.")
                elif nid in index:
                    known = state.get(p["slug"], {}).get("mod") or local_mod.get(p["slug"])
                    if not known and p["modified"][:10] == index[nid].get("t"):
                        # Máy này chưa từng ghi ngày sửa ⇒ lấy ngày t trên web (= ngày sửa lúc tải) làm mốc,
                        # khỏi tải lại cả ~1.700 truyện ở lần quét đầu
                        known = local_mod[p["slug"]] = p["modified"]
                        base_new = True
                    if known == p["modified"]:
                        why = ("same", f"[=] {title}: không có cập nhật mới.")
                if why:
                    if raw is not None:
                        self.log(why[1])
                        self.bump("skip")
                    else:
                        quiet[why[0]] += 1
                    continue
                todo.append((p, title, nid, raw))
            if base_new:
                update_state(dt14_mod=local_mod)
            if crawl:
                self.log(f"[*] doctruyen14: {len(work)} truyện | chưa đổi {quiet['same']} | bỏ {quiet['minor']} vị thành niên, "
                         f"{quiet['removed']} đã gỡ, {quiet['dup']} bản sao | cần tải {len(todo)}")

            dd, n = None, len(todo)
            bad, stop_at = [], n      # ngày sửa của truyện quét chuyên mục bị lỗi | vị trí dừng giữa chừng ⇒ tính mốc lần sau
            with ThreadPoolExecutor(32) as pool:
                for i, (p, title, nid, raw) in enumerate(todo):
                    if self.stop.is_set():
                        stop_at = i
                        break
                    self.ui("prog", i, n)
                    self.ui("cur", title)
                    is_new, e0 = nid not in index, self.up.count["err"]
                    # Truyện MỚI từ quét chuyên mục ⇒ vẫn gỡ BẢN SAO y hệt truyện đã có (luật cũ DUP_LEVEL 3; khác bản dịch
                    # thì giữ, nút "Bản trùng" lo). Link anh tự dán ⇒ không check (anh đã chọn truyện).
                    use_dd = None
                    if is_new and raw is None:
                        if dd is None:
                            self.ui("step", "doctruyen14: nạp chỉ mục check trùng (1 lần)...")
                            dd = D.Dedup()
                        use_dd = dd
                    self.ui("step", f"doctruyen14 {i + 1}/{n}: tải {'truyện mới' if is_new else 'bản cập nhật'}")
                    slug, r = D.job(p, tagmap, use_dd, state, pool, self.stop, 0.1)
                    if r["st"] == "dung":
                        stop_at = i
                        break
                    if r["st"] == "trung":
                        local_dup[p["slug"]] = p["modified"]
                        update_state(dt14_trung=local_dup)
                        self.log(f"[-] {title}: {r.get('why', '')} ⇒ bỏ (bản sao).")
                        self.bump("skip")
                        continue
                    if r["st"] != "ok":
                        self.log(f"[!] Lỗi tải {slug}: {r.get('why', '')}")
                        self.bump("err")
                        if raw is None:
                            bad.append(p["modified"])
                        continue
                    try:
                        is_upd = self.publish(slug, nid, out_dir, have_src, tmap, index)
                    except Exception as ex:
                        self.log(f"[!] Lỗi ghi lên web {slug}: {ex}")
                        self.bump("err")
                        if raw is None:
                            bad.append(p["modified"])
                        continue
                    if is_upd is None:
                        if raw is None and self.up.count["err"] > e0:   # publish báo lỗi (nội dung rỗng)
                            bad.append(p["modified"])
                        continue
                    if have_src:
                        state[slug] = r
                        D.write_atomic(D.STATE, json.dumps(state, ensure_ascii=False, indent=1))
                    local_mod[p["slug"]] = p["modified"]
                    update_state(dt14_mod=local_mod)
                    self.need_index = True
                    self.bump("upd" if is_upd else "new")
                    self.log(f"[+] {title} ({r['pages']} trang) ⇒ {'cập nhật' if is_upd else 'thêm'} lên web (id {nid})")
            self.ui("prog", n, n)
            if crawl:
                if posts is None:
                    self.log("[*] doctruyen14 chưa lấy được danh sách ⇒ giữ mốc cũ để lần sau quét lại.")
                else:
                    # Có lỗi / dừng giữa chừng ⇒ vẫn dời mốc, nhưng chỉ tới ngày sửa SỚM NHẤT của truyện lỗi / chưa tải
                    # ⇒ lần sau lấy lại đúng mấy truyện đó, không lật lại cả ~1.900 bài từ 2020 (anh Thai chốt 2026-12-11)
                    bad += [t[0]["modified"] for t in todo[stop_at:] if t[3] is None]
                    mark = min(bad)[:16].replace("T", " ") if bad else crawl_start
                    update_state(dt14_last_run=mark)
                    self.log(f"[*] Ghi mốc lần quét doctruyen14: {mark}"
                             + (f" ({len(bad)} truyện lỗi / chưa tải ⇒ lần sau lấy lại)" if bad else "")
                             + " — lần sau chỉ lấy bài sửa từ hôm trước ngày này.")
        finally:
            D.OUT_DIR = orig_out
            if warp_on:
                subprocess.run([D.WARP, "disconnect"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                self.log("[*] Đã tắt lại Cloudflare WARP.")
            if tmp_dir:
                shutil.rmtree(tmp_dir, ignore_errors=True)

    def find_post(self, slugs):
        """Slug trong link ⇒ bài WordPress (thử slug cuối trước, rồi các đoạn trước đó)"""
        for s in reversed(slugs):
            txt, _ = D.get(f"{D.BASE}/wp-json/wp/v2/posts?slug={urllib.parse.quote(s)}"
                           "&_fields=id,slug,link,modified,date,title,categories,tags")
            if txt:
                try:
                    arr = json.loads(txt)
                except ValueError:
                    continue
                if arr:
                    return arr[0]
        return None

    def publish(self, slug, nid, out_dir, have_src, tmap, index):
        """txt vừa tải ⇒ <id>.txt.gz + mục index.json, y hệt sync_nguon_khac.sync_one làm cho 1 truyện.
        ⇒ True = cập nhật truyện đã có, False = truyện mới, None = bỏ (vị thành niên / rỗng)"""
        path = os.path.join(out_dir, slug + ".txt")
        info = S.read_info(path, "doctruyen14", "", tmap)
        if not have_src:
            info["file"] = f"doctruyen14.net/txt/{slug}.txt"         # như thể nằm trong thư mục nguồn (sync ghi vậy)
            os.remove(path)
        if S.MINOR.search(info["title"]) or any(S.MINOR.search(t) for t in info["tags"]):
            self.log(f"[-] {info['title']}: truyện về trẻ vị thành niên ⇒ không đưa lên web.")
            self.bump("skip")
            return None
        body = info.pop("_body")
        if not body.strip():
            self.log(f"[!] {slug}: nội dung rỗng.")
            self.bump("err")
            return None
        if info["id"] != nid:                                         # id = sha1(link Nguồn) — phải khớp cách tính ở trên
            self.log(f"[!] {slug}: id lệch ({info['id']} ≠ {nid}) ⇒ dùng id theo link Nguồn.")
            nid = info["id"]
        web = S.body_for_web(body)
        if not info["ch"]:
            info["ch"] = S.count_ch(web)
        data = web.encode("utf-8")
        gz = os.path.join(DT_WEB_DIR, nid + ".txt.gz")
        with open(gz + ".tmp", "wb") as f:
            with gzip.GzipFile(fileobj=f, mode="wb", compresslevel=9, mtime=0) as z:
                z.write(data)
        replace_retry(gz + ".tmp", gz)
        info["size"] = len(data)
        is_upd = nid in index
        index[nid] = {k: v for k, v in info.items() if k != "id"}
        D.write_atomic(DT_INDEX, json.dumps(dict(sorted(index.items())), ensure_ascii=False, separators=(",", ":")))
        return is_upd


# =====================================================================
# GUI
# =====================================================================
class App:
    def __init__(self, root):
        import tkinter as tk
        from tkinter import ttk
        from tkinter.scrolledtext import ScrolledText
        self.tk, self.root, self.q = tk, root, queue.Queue()
        self.closing, self.thread = False, None
        self.worker = LinkWorker(lambda *a: self.q.put(a))
        root.title("Tải truyện theo link — truyencogiaothao · doctruyen14")
        root.geometry("880x660")
        root.configure(bg=BG)
        st = ttk.Style(root)
        st.theme_use("clam")
        st.configure("P.Horizontal.TProgressbar", troughcolor=BG2, background=ACCENT, bordercolor=BG2, lightcolor=ACCENT, darkcolor=ACCENT)
        font = ("Segoe UI", 10)

        def lbl(text="", fg=FG, size=10, bold=False):
            w = tk.Label(root, text=text, bg=BG, fg=fg, font=("Segoe UI", size, "bold" if bold else "normal"), anchor="w", justify="left")
            w.pack(fill="x", padx=14, pady=(6, 0))
            return w

        rel = lambda p: os.path.relpath(p, L.ROOT_DIR)   # noqa: E731
        lbl(f"Nguồn: truyencogiaothao — {U.SITE}  →  {rel(L.OUT_DIR)}", ACCENT, 11, True)
        lbl(f"           doctruyen14 — {D.BASE}  →  {rel(DT_WEB_DIR)}", ACCENT, 11, True)
        hint = lbl("Link TRANG NGUỒN (có sẵn) ⇒ quét cả nguồn: truyện mới đăng + chương mới. Link TRUYỆN (link chương cũng được) "
                   "⇒ chỉ truyện đó; truyện đã có thì chỉ lấy chương mới. Mỗi dòng 1 link. Tải xong tự cập nhật web trên máy "
                   "(chưa push).", MUTED)
        root.bind("<Configure>", lambda e: hint.config(wraplength=max(200, root.winfo_width() - 30)))  # dài thì xuống dòng
        self.box = tk.Text(root, height=6, bg=BG2, fg=FG, insertbackground=FG, font=("Consolas", 10), relief="flat", wrap="none", undo=True)
        self.box.pack(fill="x", padx=14, pady=(8, 0))
        # Chữ gợi ý mờ (tk.Text không có placeholder) ⇒ nhãn đè lên ô, ô có chữ thì ẩn. Không nằm trong nội dung ô
        # ⇒ không bao giờ bị tải nhầm (anh Thai chốt 2026-11-30: gợi ý + nút mở trang nguồn, không điền sẵn link)
        self.ph = tk.Label(self.box, text=f"Dán link truyện vào đây, mỗi dòng 1 link. Ví dụ:\n{U.SITE}/truyen/ten-truyen/\n"
                                          f"{D.BASE}/ten-truyen/", bg=BG2, fg="#71717a", font=("Consolas", 10),
                           justify="left", anchor="nw", cursor="xterm")
        self.ph.bind("<Button-1>", lambda e: self.box.focus_set())
        self.box.bind("<<Modified>>", self.on_box_change)
        self.update_ph()
        row = tk.Frame(root, bg=BG)
        row.pack(fill="x", padx=14, pady=(8, 0))
        btn = dict(bg=BG3, fg=FG, activebackground=ACCENT, activeforeground="#fff", relief="flat", font=font, padx=16, pady=4, cursor="hand2")
        self.go_btn = tk.Button(row, text="Tải & cập nhật web", command=self.on_go, **{**btn, "bg": ACCENT, "fg": "#fff",
                                                                                     "font": ("Segoe UI", 10, "bold")})
        self.go_btn.pack(side="left")
        tk.Button(row, text="Dán link", command=self.on_paste, **btn).pack(side="left", padx=8)
        tk.Button(row, text="Xoá ô link", command=lambda: self.box.delete("1.0", "end"), **btn).pack(side="left")
        # Mở trang nguồn bằng trình duyệt ⇒ chọn truyện, copy link về dán (xếp từ phải sang)
        tk.Button(row, text="Mở doctruyen14", command=lambda: webbrowser.open(D.BASE + "/"), **btn).pack(side="right")
        tk.Button(row, text="Mở truyencogiaothao", command=lambda: webbrowser.open(U.SITE + "/"), **btn).pack(side="right", padx=8)

        self.step = lbl("Dán link rồi bấm “Tải & cập nhật web”.", FG, 11, True)
        self.bar = ttk.Progressbar(root, style="P.Horizontal.TProgressbar", mode="determinate")
        self.bar.pack(fill="x", padx=14, pady=(8, 0))
        self.cur = lbl("", MUTED)
        self.counts = lbl("", FG)
        self.show_count({"new": 0, "upd": 0, "chap": 0, "skip": 0, "err": 0})
        bottom = tk.Frame(root, bg=BG)                     # hàng nút xếp trước khung nhật ký ⇒ thu nhỏ cửa sổ không bị che
        bottom.pack(side="bottom", fill="x", padx=14, pady=(0, 12))
        self.text = ScrolledText(root, bg=BG2, fg=FG, insertbackground=FG, font=("Consolas", 9), relief="flat", wrap="word", state="disabled")
        self.text.pack(fill="both", expand=True, padx=14, pady=8)
        self.close_btn = tk.Button(bottom, text="Đóng", command=self.on_close, **btn)
        self.close_btn.pack(side="right")
        self.stop_btn = tk.Button(bottom, text="Dừng", command=self.on_stop, state="disabled", **btn)
        self.stop_btn.pack(side="right", padx=8)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        # Điền sẵn: link lần trước; ô trống ⇒ 2 link trang nguồn mặc định. Máy đã lưu link từ bản trước (chưa có mặc định)
        # ⇒ thêm 2 link trang nguồn lên đầu ĐÚNG 1 LẦN (anh xoá đi thì lần sau không tự thêm lại)
        mem = load_state()
        text = (mem.get("links") or "").strip()
        if not text:
            text = DEFAULT_LINKS
        elif not mem.get("default_added"):
            have = {(it[0], it[1]) for it in parse_links(text)}
            add = [l for l in DEFAULT_LINKS.split("\n") if (parse_links(l)[0][0], "*") not in have]
            text = "\n".join(add + [text])
        if not mem.get("default_added"):
            update_state(default_added=True)
        self.box.insert("1.0", text + "\n")
        items = parse_links(text)
        n_src = sum(1 for it in items if it[0] in ("gt_all", "dt_all"))
        n_story = len(items) - n_src
        self.step.config(text=f"Đã điền sẵn {n_src} trang nguồn (quét cả nguồn) + {n_story} link truyện — bấm “Tải & cập nhật web”.")
        self.add_log(last_run_text(load_state()))
        self.update_ph()
        self.box.focus_set()
        self.poll()

    def save_links(self):
        try:
            update_state(links=self.box.get("1.0", "end").strip())
        except OSError:
            pass

    def show_count(self, c):
        self.counts.config(text=f"Truyện mới: {c['new']}   ·   Có chương mới: {c['upd']}   ·   Chương đã tải: {c['chap']}"
                                f"   ·   Bỏ qua: {c.get('skip', 0)}   ·   Lỗi: {c['err']}")

    def add_log(self, line):
        self.text.config(state="normal")
        self.text.insert("end", line + "\n")
        self.text.see("end")
        self.text.config(state="disabled")

    def update_ph(self):
        if self.box.get("1.0", "end-1c").strip():
            self.ph.place_forget()
        else:
            self.ph.place(x=4, y=2)

    def on_box_change(self, _e=None):
        self.box.edit_modified(False)     # bật lại cờ ⇒ lần sửa sau vẫn phát <<Modified>> (gõ, Ctrl+V, nút Dán / Xoá)
        self.update_ph()

    def on_paste(self):
        try:
            s = self.root.clipboard_get()
        except self.tk.TclError:
            return
        cur = self.box.get("1.0", "end").strip()
        self.box.insert("end", ("\n" if cur else "") + s.strip() + "\n")

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def on_go(self):
        if self.running():
            return
        items = parse_links(self.box.get("1.0", "end"))
        if not items:
            self.step.config(text="Chưa có link nào — dán link truyện vào ô trên.")
            return
        self.save_links()
        self.go_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.bar.config(value=0)
        self.add_log(f"\n===== Đợt mới: {len(items)} link =====")
        self.thread = threading.Thread(target=self._run, args=(items,), daemon=True)
        self.thread.start()

    def _run(self, items):
        try:
            self.worker.run(items)
        except Exception as ex:
            import traceback
            self.q.put(("log", traceback.format_exc()))
            self.q.put(("step", f"Lỗi: {ex}"))
        self.q.put(("end",))

    def poll(self):
        try:
            while True:
                kind, *a = self.q.get_nowait()
                if kind == "log": self.add_log(a[0])
                elif kind == "step": self.step.config(text=a[0])
                elif kind == "cur": self.cur.config(text=a[0][:150])
                elif kind == "count": self.show_count(a[0])
                elif kind == "prog": self.bar.config(maximum=max(1, a[1]), value=a[0])
                elif kind == "end":
                    self.stop_btn.config(state="disabled")
                    self.go_btn.config(state="normal")
                    if self.closing:
                        self.root.destroy()
                        return
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def on_stop(self):
        if self.running():
            self.worker.stop.set()
            self.stop_btn.config(state="disabled")
            self.add_log("[*] Sẽ dừng sau truyện đang tải (vẫn cập nhật web cho phần đã tải)...")

    def on_close(self):
        self.save_links()                 # sửa ô link mà chưa bấm Tải ⇒ vẫn nhớ cho lần mở sau
        # Đang tải ⇒ dừng sau truyện đang tải rồi mới đóng (tắt ngang lúc ghi file ⇒ file truyện dở dang)
        if self.running():
            self.closing = True
            self.on_stop()
            self.close_btn.config(state="disabled", text="Đang dừng...")
        else:
            self.root.destroy()


def run_cli(links):
    """--cli <link...>: chạy không cửa sổ (tool 4, tai_tu_dong.py) — in như update_truyencogiaothao.run_cli, cũng dừng an
    toàn bằng file KHO_STOP_FILE (dừng sau truyện đang tải, có tắt lại WARP)."""
    def ui(kind, *a):
        if kind == "log":
            print(a[0], flush=True)
        elif kind in ("step", "cur"):
            print(f"@@{kind} {a[0]}", flush=True)
        elif kind == "prog":
            print(f"@@prog {a[0]} {a[1]}", flush=True)
    w = LinkWorker(ui)
    w.full = "--quet-het" in links
    stop_f = os.environ.get("KHO_STOP_FILE")

    def watch():
        while not (stop_f and os.path.exists(stop_f)):
            time.sleep(1)
        w.stop.set()
        print("[*] Sẽ dừng sau truyện đang tải...", flush=True)
    threading.Thread(target=watch, daemon=True).start()
    w.run(parse_links("\n".join(x for x in links if x != "--quet-het")))
    c = w.up.count
    print(f"[OK] {c['new']} truyện mới, {c['upd']} truyện có chương mới, {c['skip']} bỏ qua, {c['err']} lỗi", flush=True)
    return 0


def main():
    if "--cli" in sys.argv:
        return run_cli(sys.argv[sys.argv.index("--cli") + 1:])
    import tkinter as tk
    root = tk.Tk()
    app = App(root)
    sys.stdout = U.QueueWriter(app.q)     # print() của tool leech ⇒ khung nhật ký; dòng \r ⇒ dòng "đang tải"
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
