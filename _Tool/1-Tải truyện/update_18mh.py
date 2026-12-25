# Tải + dịch truyện 18mh.net (mặc định mục 家庭乱伦: https://18mh.net/novel/all/jtll) ⇒ nguồn 9 (Truyện/9-18mh)
# - Lưu vào alicesw/18mh.net/txt/<tên dịch>.txt, dòng mốc "==== Chương N: tên ====" (web chia chương theo mốc)
# - 2 loại phân nhóm của trang: "Phân loại" (分类, vd 家庭乱伦) + "Nhãn" (标签, vd 母子, 人妻) ⇒ dịch, ghi cả 2 vào dòng Tags
#   (Phân loại đứng đầu ⇒ thành 📁 thể loại trên web), lọc được bằng tag trên web
# - Lượt xem / lượt thích / ngày cập nhật ở trang danh sách ⇒ Truyện/9-18mh/views.json (web sắp "Đọc nhiều", "Yêu thích")
# - Chương mới đăng bị KHOÁ (chỉ hiện trích đoạn, đoạn cuối "……") ⇒ chỉ lưu chương đủ, nhớ số chương đã lưu;
#   lần chạy sau tự tải nối chương mới / chương đã mở khoá (truyện đang ra cũng vậy)
# - Dịch từng 10 chương rồi ghi nối vào file + nhớ tiến độ ⇒ tắt giữa chừng chạy lại làm tiếp, không mất phần đã dịch
# - Lần đầu quét hết các trang danh sách; các lần sau (danh sách xếp theo mới cập nhật) gặp trang không còn gì mới thì dừng
import os
import re
import sys
import json
import html
import time
import hashlib
import argparse
import threading
from concurrent.futures import ThreadPoolExecutor

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(HERE))
ALICE_DIR = (os.environ.get("KHO_ALICE_DIR") or os.path.join(os.path.dirname(ROOT_DIR), "alicesw"))
OUT_DIR = os.path.join(ALICE_DIR, "18mh.net", "txt")
STATE_F = os.path.join(HERE, "18mh_state.json")
TAGS_F = os.path.join(HERE, "18mh_tags.json")
VIEWS_F = os.path.join(ROOT_DIR, "Truyện", "9-18mh", "views.json")
BASE = "https://18mh.net"
sys.path.insert(0, ALICE_DIR)
import fsnovel_downloader as fs  # noqa: E402  (dịch Google + đổi IP WARP + glossary)

# Phân loại của trang ⇒ tiếng Việt (家庭乱伦 = "Loạn luân" cho khớp tag nguồn khác)
CAT_VI = {
    "家庭乱伦": "Loạn luân", "穿越重生": "Xuyên không trùng sinh", "东方玄幻": "Huyền huyễn", "都市激情": "Đô thị",
    "经典武侠": "Võ hiệp", "科学幻想": "Khoa học viễn tưởng", "历史架空": "Lịch sử giả tưởng", "同人改编": "Đồng nhân",
    "乡村爱情": "Thôn quê", "西方魔幻": "Ma huyễn phương Tây", "系统异能": "Hệ thống dị năng", "校园春色": "Học đường",
    "贤者小说": "Hiền giả", "娱乐明星": "Minh tinh",
}
HAN = re.compile(r"[一-鿿]")
LOCK = threading.Lock()
ROTATE = threading.Lock()
BLOCK = {"fail": 0, "ok_at": 0.0}  # ok_at: lúc đổi được IP gần nhất
BATCH = 10  # số chương dịch xong thì ghi nối vào file 1 lần
http = requests.Session()
http.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"})


def load_json(p, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return default


def save_json(p, data):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    for _ in range(20):  # file đang bị mở (diệt virus / VS Code) ⇒ thử lại
        try:
            os.replace(tmp, p)
            return
        except PermissionError:
            time.sleep(0.25)
    os.replace(tmp, p)


def get(url):
    for lan in range(4):
        try:
            r = http.get(url, timeout=25)
            if r.status_code == 404:
                return None
            if r.status_code == 403:  # 18mh chặn IP (trang truyện / chương, 2026-12-15) ⇒ đổi IP ngay rồi thử lại
                fs._log(f"  [Bi chan 403] {url[-50:]} (lan {lan + 1}) -> doi IP", "warn")
                doi_ip()
                continue
            r.raise_for_status()
            r.encoding = "utf-8"
            return r.text
        except Exception as e:
            fs._log(f"  [Loi tai] {url[-50:]} (lan {lan + 1}): {str(e)[:60]}", "warn")
            time.sleep(3 * (lan + 1))
            if lan == 2:
                doi_ip()
    return None


def num(s):
    s = s.strip().upper().replace(",", "")
    m = re.match(r"([\d.]+)\s*([KW万]?)", s)
    if not m:
        return 0
    return int(float(m.group(1)) * {"K": 1000, "W": 10000, "万": 10000}.get(m.group(2), 1))


def cat_of(s):
    """Link trang danh sách (https://18mh.net/novel/all/jtll/3?x=1) hoặc mã (jtll) ⇒ mã phân loại (jtll)."""
    s = s.strip()
    m = re.search(r"/novel/all/([^?#]+)", s)
    if m:
        s = m.group(1)
    return re.sub(r"/\d+/?$", "", s).strip("/")


def get_listing(cat, page):
    """Trang danh sách ⇒ ([{nid, t, v, f}], trang cuối)."""
    t = get(f"{BASE}/novel/all/{cat}" + (f"/{page}" if page > 1 else ""))
    if t is None:
        return None, 0
    items = []
    for card in t.split('<li class="jm-card">')[1:]:
        m = re.search(r'href="/novel/detail/(\d+)"', card)
        if not m:
            continue
        v = re.search(r'title="观看">.*?</svg>([^<]+)', card, re.S)
        f = re.search(r'title="喜欢">.*?</svg>([^<]+)', card, re.S)
        d = re.search(r'datetime="(\d{4}-\d{2}-\d{2})T([\d:]+)', card)
        items.append({"nid": m.group(1), "v": num(v.group(1)) if v else 0, "f": num(f.group(1)) if f else 0,
                      "t": d.group(1) if d else "", "ts": f"{d.group(1)} {d.group(2)}" if d else ""})
    last = max([int(x) for x in re.findall(rf'/novel/all/{cat}/(\d+)"', t)] + [page])
    return items, last


def get_detail(nid):
    t = get(f"{BASE}/novel/detail/{nid}")
    if not t:
        return None
    m = re.search(r'data-novel-info="([^"]+)"', t)
    if not m:
        return None
    info = json.loads(html.unescape(m.group(1)))
    i = t.find('class="jm-dt-title"')
    hero = t[i:t.find("jm-dt-desc", i)] if i >= 0 else ""
    au = re.search(r'href="/novel/all/author/[^"]*">(?:<svg.*?</svg>)?([^<]+)', hero, re.S)
    chs = [(int(n), html.unescape(tt).strip()) for n, tt in re.findall(
        r'data-chapter-no="(\d+)">.*?jm-dt-ch__t">([^<]*)', t, re.S)]
    chs = sorted(dict(chs).items())
    return {
        "title": html.unescape(info.get("novel_title", "")).strip(),
        "cat": info.get("novel_type_name", "").strip(),
        "tags": [x.strip() for x in info.get("novel_tag_name", "").split(",") if x.strip()],
        "done": info.get("content_status") not in ("serializing", ""),
        "author": html.unescape(au.group(1)).strip() if au else "",
        "chapters": chs,  # [(số chương trong link, tên)]
    }


def get_chapter(nid, no):
    """⇒ (danh sách đoạn, bị khoá?) hoặc None nếu lỗi."""
    t = get(f"{BASE}/novel_chapter/{nid}/{no}.html")
    if t is None:
        return None
    i = t.find("data-rd-text")
    if i < 0:
        return None
    body = t[i:t.find("</div>", i)]
    paras = [html.unescape(re.sub(r"<[^>]+>", "", p)).strip() for p in re.findall(r"<p>(.*?)</p>", body, re.S)]
    paras = [p for p in paras if p]
    locked = bool(paras) and paras[-1] in ("……", "...", "…")
    return paras, locked


def doi_ip():
    """Lỗi liên tiếp / bị chặn: 1 luồng đổi IP (VPN Gate qua alicesw/kho_net.py — anh Thai chốt 2026-12-15; máy không có
    SoftEther ⇒ WARP), luồng khác chờ; tool / luồng khác vừa đổi < 30s thì thôi; mở lại Google, nghỉ lâu dần."""
    with LOCK:
        BLOCK["fail"] += 1
        n = BLOCK["fail"]
    ok = False
    if ROTATE.acquire(blocking=False):
        try:
            ok = fs.rotate_ip()
            if ok:
                BLOCK["ok_at"] = time.time()
                http.close()  # bỏ kết nối keep-alive của mạng cũ
                fs._engine_disabled.clear()
        finally:
            ROTATE.release()
    else:
        with ROTATE:
            ok = time.time() - BLOCK["ok_at"] < 30  # luồng kia vừa đổi được IP
    if not ok:  # đổi được IP (kho_net đã thử vào 18mh được) ⇒ chạy tiếp luôn
        time.sleep(min(10 * n, 120))


def dich(text):
    """Dịch bằng cổng web Chrome (gweb, nhanh ~3-6 lần, tên riêng ra Hán Việt; lỗi ⇒ Google cũ qua fsnovel), vẫn lỗi
    ⇒ đổi IP dịch lại (3 lần). Hỏng hẳn ⇒ None."""
    for _ in range(3):
        try:
            out = fs.kho_net.gweb_translate(text)  # mỗi đoạn 1 câu ⇒ giữ nguyên chỗ xuống dòng
        except Exception as e:
            fs._log_once(f"[gweb] {str(e)[:60]} -> dung Google cu", "warn")
            out, fail = fs.translate_text(text)
            if fail:
                out = None
        if out is not None:
            with LOCK:
                BLOCK["fail"] = 0
            return fs.apply_glossary(out)
        doi_ip()
    return None


def dich_ten(text):
    for _ in range(3):
        out = fs.apply_glossary(fs.translate_title(text)).strip()  # translate_title: gweb trước rồi engine cũ
        if out and not HAN.search(out):
            return out
        doi_ip()
    return None


TAG_CACHE = {}
# Nhãn hay gặp mà Google dịch dở ⇒ đặt sẵn (thêm / sửa trong 18mh_tags.json)
TAG_SEED = {"反差": "Hai mặt", "端庄": "Đoan trang", "纯爱": "Thuần ái", "骨科": "Loạn luân anh chị em", "无绿": "Không cắm sừng",
            "异世界": "Dị giới", "绿帽": "Cắm sừng", "NTR": "Cắm sừng", "后宫": "Hậu cung", "调教": "Điều giáo", "剧情": "Cốt truyện",
            "制服": "Đồng phục", "母子": "Mẹ con", "人妻": "Nhân thê", "熟女": "Phụ nữ chín chắn"}


def tag_vi(t):
    with LOCK:
        if t in TAG_CACHE:
            return TAG_CACHE[t]
    if t in fs._TAG_MAP:
        return fs._TAG_MAP[t]
    v = dich_ten(t) or fs._title_hanviet(t)
    v = v[:1].upper() + v[1:]
    with LOCK:
        TAG_CACHE[t] = v
        save_json(TAGS_F, TAG_CACHE)
    return v


def header(title_vi, nid, d, ch, day):
    cat = CAT_VI.get(d["cat"]) or (tag_vi(d["cat"]) if d["cat"] else "")
    tags = []
    for x in [cat] + [tag_vi(t) for t in d["tags"]]:
        if x and x not in tags:
            tags.append(x)
    return ("=" * 60 + "\n"
            f"  {title_vi}\n"
            f"  Nguồn      : {BASE}/novel/detail/{nid}\n"
            f"  Tác giả    : {d['author']}\n"
            f"  Phân loại  : {cat}\n"
            f"  Nhãn       : {', '.join(tags[1:])}\n"
            f"  Tags       : {', '.join(tags)}\n"
            f"  Tình trạng : {'Hoàn thành' if d['done'] else 'Đang ra'}\n"
            f"  Số chương  : {ch}\n"
            f"  Ngày       : {day}\n"
            + "=" * 60 + "\n\n")


def write_file(path, head, add=""):
    """Thay khối đầu file + nối thêm chương mới."""
    old = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            old = f.read()
        m = re.match(r"\s*={20,}\n.*?\n={20,}\n\n", old, re.S)
        old = old[m.end():] if m else old
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(head + old + add)
    os.replace(tmp, path)


def do_one(nid, li, state, stats):
    d = get_detail(nid)
    if not d or not d["chapters"]:
        with LOCK:
            state["failed"][nid] = "Khong lay duoc trang truyen"
            stats["loi"] += 1
        return
    rec = state["novels"].get(nid, {})
    # Số chương trên trang hay nhảy cóc (…1431, 1433…) ⇒ so theo SỐ CỦA TRANG (rec["no"]), không theo số chương đã lưu
    # (cũ: so với "full" ⇒ tải lặp chương, 2026-12-15). Bản ghi cũ chưa có "no" ⇒ suy từ chương thứ "full".
    if rec.get("full") and "no" not in rec:
        with LOCK:
            rec["full"] = min(rec["full"], len(d["chapters"]))
            rec["no"] = d["chapters"][rec["full"] - 1][0]
    todo = [c for c in d["chapters"] if c[0] > rec.get("no", 0)]
    if not todo and rec.get("file"):
        with LOCK:
            rec.update(total=len(d["chapters"]), **{k: li[k] for k in ("v", "f", "t", "ts") if li.get(k)})
        return
    if not rec.get("file"):
        tv = dich_ten(d["title"])
        if not tv:
            with LOCK:
                state["failed"][nid] = "Dich ten loi"
                stats["loi"] += 1
            return
        name = fs.sanitize_filename(tv) or nid
        with LOCK:
            path, i = os.path.join(OUT_DIR, f"{name}.txt"), 2
            while os.path.exists(path):
                path, i = os.path.join(OUT_DIR, f"{name} ({i}).txt"), i + 1
            open(path, "w").close()  # giữ chỗ tên file cho luồng khác
            rec = state["novels"][nid] = {"file": os.path.basename(path), "title": tv, "full": 0}
    path = os.path.join(OUT_DIR, rec["file"])
    day = li.get("t") or rec.get("t") or time.strftime("%Y-%m-%d")
    buf, locked, saved = [], False, rec["full"]
    cur_no = rec.get("no", 0)
    cur = saved  # số chương đã dịch (kể cả chưa ghi); rec["full"] chỉ tăng khi đã ghi vào file

    def flush():
        nonlocal buf
        if not buf:
            return
        write_file(path, header(rec["title"], nid, d, cur, day), "".join(buf))
        with LOCK:
            rec["full"], rec["no"] = cur, cur_no
            state["failed"].pop(nid, None)
            save_json(STATE_F, state)
        buf = []

    # Tải trước 1 chương trong lúc dịch chương hiện tại (vẫn chỉ 1 request tới trang cùng lúc cho mỗi truyện)
    truoc = ThreadPoolExecutor(1)
    nxt = truoc.submit(get_chapter, nid, todo[0][0]) if todo else None
    for k, (no, ten) in enumerate(todo):
        print(f"@@cur {rec['title'][:60]} — chương {k + 1}/{len(todo)}", flush=True)  # dòng "đang làm" ở GUI
        if k and k % 50 == 0:
            fs._log(f"  {rec['title'][:40]}: da xong {k}/{len(todo)} chuong")
        r = nxt.result()
        nxt = truoc.submit(get_chapter, nid, todo[k + 1][0]) if k + 1 < len(todo) else None
        if r is None:
            break
        paras, locked = r
        if locked or not paras:
            break  # chương khoá (trích đoạn) ⇒ dừng, lần sau tải tiếp
        stt = cur + 1
        if re.fullmatch(r"全\s*\d+\s*章|第?\s*\d+\s*章?", ten or ""):
            ten = ""  # "全1章" / chỉ có số ⇒ không phải tên chương
        tv = dich("\n\n".join([ten or f"第{stt}章"] + paras))
        if tv is None:
            fs._log(f"  DICH LOI chuong {stt}: {rec['title'][:40]} (lan sau dich tiep)", "warn")
            break
        parts = tv.split("\n\n", 1)
        ten_vi = re.sub(r"^\s*(Chương|Chapter)\s*\d+\s*[:：.\-]?\s*", "", parts[0].strip(), flags=re.I) if ten else ""
        ten_vi = ten_vi[:1].upper() + ten_vi[1:]
        mark = f"Chương {stt}" + (f": {ten_vi}" if ten_vi and len(ten_vi) < 80 else "")
        buf.append(f"==================== {mark} ====================\n\n{(parts[1] if len(parts) > 1 else '').strip()}\n\n")
        cur, cur_no = stt, no
        if len(buf) >= BATCH:
            flush()
    truoc.shutdown(wait=False, cancel_futures=True)
    flush()
    with LOCK:
        rec.update(total=len(d["chapters"]), locked=locked, **{k: li[k] for k in ("v", "f", "t", "ts") if li.get(k)})
        if rec["full"] == 0:  # không có chương nào dùng được ⇒ bỏ file rỗng
            state["novels"].pop(nid, None)
            if os.path.exists(path) and os.path.getsize(path) == 0:
                os.remove(path)
        elif rec["full"] > saved:
            stats["moi" if saved == 0 else "noi"] += 1
    if rec["full"] > saved:
        fs._log(f"  {rec['file']}: +{rec['full'] - saved} chuong ({rec['full']}/{len(d['chapters'])}"
                f"{', con chuong khoa' if locked else ''})", "ok")


def write_views(state):
    out = {}
    for nid, r in state["novels"].items():
        if r.get("full"):
            key = hashlib.sha1(f"{BASE}/novel/detail/{nid}".encode("utf-8")).hexdigest()[:10]  # = id của sync_nguon_khac.py
            out[key] = [r.get("v", 0), r.get("t", ""), r.get("f", 0)]
    save_json(VIEWS_F, out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cat", default="jtll", help="mã phân loại hoặc link trang danh sách (https://18mh.net/novel/all/jtll), "
                                                  "nhiều cái cách nhau dấu phẩy (jtll = 家庭乱伦)")
    ap.add_argument("--threads", type=int, default=5, help="số truyện dịch cùng lúc")
    ap.add_argument("--quet-het", action="store_true", help="quét hết mọi trang danh sách (không dừng sớm)")
    a = ap.parse_args()
    import msvcrt
    lock_f = open(os.path.join(HERE, "update_18mh.lock"), "w")
    try:
        msvcrt.locking(lock_f.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        fs._log("Dang co cua so khac chay tool nay - tat cua so do truoc.", "err")
        sys.exit(1)
    fs.ENGINE = "google"
    fs.VPN_TYPE = "vpngate" if fs.kho_net is not None and fs.kho_net.vpngate_ok() else "warp"  # bị chặn ⇒ VPN Gate thay WARP
    if fs.kho_net is not None:
        fs.VPN_TYPE = fs.kho_net.chon_vpn(fs.VPN_TYPE)  # ô "Đổi IP bằng" của GUI
        fs.kho_net.CHECK_URL = f"{BASE}/novel/detail/34320"  # trang truyện: chỗ 18mh hay chặn IP
    fs._load_glossary()
    TAG_CACHE.update(TAG_SEED)
    TAG_CACHE.update(load_json(TAGS_F, {}))
    os.makedirs(OUT_DIR, exist_ok=True)
    state = load_json(STATE_F, {})
    state.setdefault("novels", {})
    state.setdefault("failed", {})
    state.setdefault("scanned", {})
    stats = {"moi": 0, "noi": 0, "loi": 0}
    slots = threading.Semaphore(a.threads * 2)
    pool = ThreadPoolExecutor(a.threads)
    queued = set()

    def task(nid, li):
        try:
            do_one(nid, li, state, stats)
        except Exception as e:
            fs._log(f"  [Loi] truyen {nid}: {e}", "warn")
        finally:
            slots.release()

    def submit(nid, li):
        if nid in queued:
            return
        queued.add(nid)
        slots.acquire()
        pool.submit(task, nid, li)

    try:
        for cat in [cat_of(c) for c in a.cat.split(",") if cat_of(c)]:
            full_scan = a.quet_het or not state["scanned"].get(cat)
            page, last = 1, 1
            fs._log(f"Phan loai {cat}: {'quet het' if full_scan else 'chi truyen moi cap nhat'}")
            while page <= last:
                items, last = get_listing(cat, page)
                if items is None:
                    fs._log(f"Khong tai duoc trang {page}", "warn")
                    break
                new = 0
                for li in items:
                    r = state["novels"].get(li["nid"])
                    if r and r.get("ts") == li["ts"] and r.get("full", 0) >= r.get("total", 0) and not r.get("locked"):
                        with LOCK:
                            r.update(v=li["v"], f=li["f"])
                        continue
                    new += 1
                    submit(li["nid"], li)
                fs._log(f"[{cat}] Trang {page}/{last}: {len(items)} truyen, {new} can tai")
                if not new and not full_scan:
                    break
                page += 1
            else:
                with LOCK:
                    state["scanned"][cat] = True
        # Truyện còn chương khoá / lỗi lần trước nằm sâu hơn trang đã dừng ⇒ thử lại
        for nid, r in list(state["novels"].items()):
            if r.get("locked") or r.get("full", 0) < r.get("total", 0):
                submit(nid, {})
        for nid in list(state["failed"]):
            submit(nid, {})
        pool.shutdown(wait=True)
    except KeyboardInterrupt:
        fs._log("Dung giua chung - chay lai se lam tiep.", "warn")
        pool.shutdown(wait=False, cancel_futures=True)
    with LOCK:
        save_json(STATE_F, state)
        write_views(state)
    fs._log(f"Xong: truyen moi {stats['moi']} | noi chuong {stats['noi']} | loi {stats['loi']} (chay lai se thu lai)", "ok")


if __name__ == "__main__":
    main()
