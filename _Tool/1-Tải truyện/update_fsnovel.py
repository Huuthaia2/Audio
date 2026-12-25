# Tải + dịch truyện MỚI của fsnovel.com (trang chủ https://fsnovel.com/page/N/, mọi thể loại) ⇒ nguồn 6 (Truyện/6-fsnovel)
# - Dùng lại parser + dịch của alicesw/fsnovel_downloader.py (Google), bỏ qua truyện đã có trong _progress.json (theo link)
# - Đi từ trang --from (mặc định 1439 = trang cuối, truyện cũ nhất) lùi về trang --to (mặc định 1)
# - Truyện lưu vào thư mục thể loại trong alicesw/fsnovel.com/downloaded/<thể loại>/ (sync_nguon_khac.py chỉ đọc thư mục con)
#   Thể loại đoán theo tên gốc chữ Hán + chuyên mục của trang; không khớp ⇒ "khac"
#   Truyện học sinh / thầy cô ⇒ "hoc-sinh-thay-co" (sync_nguon_khac.py bỏ qua, không lên web)
# - Nhớ trang đang làm trong fsnovel_update_state.json ⇒ tắt giữa chừng chạy lại sẽ làm tiếp. --lai-tu-dau = bỏ trang đã nhớ
import os
import re
import sys
import json
import time
import argparse
import threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(HERE))
ALICE_DIR = (os.environ.get("KHO_ALICE_DIR") or os.path.join(os.path.dirname(ROOT_DIR), "alicesw"))
STATE_F = os.path.join(HERE, "fsnovel_update_state.json")
sys.path.insert(0, ALICE_DIR)
import fsnovel_downloader as fs  # noqa: E402

OUT = Path(fs.DEFAULT_OUT)
LOCK = threading.Lock()
_LOCK_F = None
PROGRESS_X = OUT.parent / "_progressX.json"  # truyện đã tải ở đợt khác ⇒ cũng bỏ qua

# (thư mục, regex trên tên gốc) — xét theo thứ tự, khớp cái đầu tiên
CAT_RULES = [
    ("hoc-sinh-thay-co", r"學生|学生|老師|老师|師生|师生|校|班|國中|国中|高中|初中|小學|小学|同學|同学|蘿莉|萝莉|幼"),
    ("me-va-con-trai", r"媽|妈|母子|母親|母亲|娘親|继母|繼母|後母|后母"),
    ("bo-con-gai", r"父女|爸爸|老爸|爹|女兒|女儿"),
    ("bo-me-chong-con-dau-re", r"公公|兒媳|儿媳|媳婦|媳妇|岳母|丈母|女婿|岳父"),
    ("anh-chi-em", r"姐|姊|妹|弟|哥|兄"),
    ("co-di-chu-cau-chau", r"姑|姨|嬸|婶|舅|叔|伯母|表|堂|外甥|侄"),
    ("cuong-hiep", r"強姦|强奸|強暴|强暴|輪姦|轮奸|迷姦|迷奸|姦淫|凌辱"),
    ("thoi-mien-me-thuoc", r"催眠|迷藥|迷药|春藥|春药"),
    ("no-le-sm-dieu-giao", r"調教|调教|奴|SM|虐"),
    ("gai-mai-dam", r"妓|援交|賣淫|卖淫|按摩|小姐"),
    ("bac-si-y-ta-canh-sat", r"醫|医|護士|护士|警"),
    ("minh-tinh-nguoi-mau", r"明星|模特|女星|藝人|艺人"),
    ("ngoai-tinh", r"偷情|外遇|出軌|出轨|紅杏|红杏|綠帽|绿帽"),
    ("hang-xom-dong-nghiep", r"鄰居|邻居|同事|上司|老闆|老板|秘書|秘书|主管|經理|经理"),
    ("ban-gai-nguoi-yeu", r"女友|女朋友|男友|男朋友"),
    ("vo-chong", r"老婆|妻|老公|夫"),
    ("trinh-tiet-lan-dau", r"處女|处女|第一次|初夜|破處|破处"),
    ("noi-cong-cong-du-lich", r"公車|公车|火車|火车|旅|野外|露出|電車|电车"),
    ("sieu-nhien-ma-quy", r"鬼|妖|仙|魔|狐"),
    ("phu-nu-truong-thanh", r"熟女|少婦|少妇|人妻|阿姨"),
]

# Chuyên mục của trang ⇒ thẻ tiếng Việt (bảng dịch sẵn của fsnovel_downloader thiếu mấy mục này)
TAG_VI = {
    "亂倫小說": "Loạn luân", "人妻小說": "Nhân thê", "古典文學": "Cổ điển", "名人明星": "Minh tinh", "教師學生": "Thầy trò",
    "暴力虐待": "Bạo lực", "武俠色情": "Võ hiệp", "武俠玄幻": "Võ hiệp huyền huyễn", "都市生活": "Đô thị", "另類作品": "Khác lạ",
    "多人群交": "Quần giao", "綠帽主題": "Cắm sừng", "公司職場": "Công sở", "經驗故事": "Trải nghiệm", "露出暴露": "Phơi bày",
    "伴侶交換": "Đổi vợ", "編輯推薦": "Biên tập đề cử",
}


def pick_cat(title, site_cats):
    if any("gay" in c.lower() or "同志" in c or "同性" in c for c in site_cats):
        return "dong-tinh"
    if any(c in ("教師學生", "教师学生") for c in site_cats):
        return "hoc-sinh-thay-co"
    for d, rx in CAT_RULES:
        if re.search(rx, title):
            return d
    if any(c in ("人妻小說", "人妻小说") for c in site_cats):
        return "phu-nu-truong-thanh"
    return "khac"


def load_state():
    try:
        with open(STATE_F, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def save_state(st):
    with open(STATE_F, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)


def do_one(url, state, stats):
    key = url.rstrip("/")
    info = fs.get_novel_content(url)
    if not info or not info["paras"]:
        with LOCK:
            state["failed"][key] = "Khong lay duoc noi dung"
            stats["loi"] += 1
        return
    cat = pick_cat(info["title"], info.get("tags", []))
    if cat == "dong-tinh":  # anh Thai chốt: bỏ truyện gay, ghi nhớ để lần sau không mở lại
        with LOCK:
            state["done"][key] = "_bo-qua/gay"
        fs._log(f"  (bo qua gay) {info['title'][:40]}")
        return
    # Thẻ = chuyên mục của trang (bỏ Featured); ghi dòng "Nhãn" riêng vì dòng Tags của file cũ là tag chung cả trang
    info["tags"] = [TAG_VI.get(t, t) for t in info.get("tags", []) if t.lower() != "featured"] or ["Featured"]  # luôn có dòng Nhãn (Featured bị sync bỏ) ⇒ khác truyện cũ
    out_dir = OUT / cat
    out_dir.mkdir(parents=True, exist_ok=True)
    # An toàn: dịch sót đoạn (Google chặn / lỗi mạng) ⇒ đổi IP, dịch lại; vẫn sót ⇒ KHÔNG lưu, không đánh dấu xong (lần sau tải lại)
    for lan in range(3):
        vn_title = fs.apply_glossary(fs.translate_title(info["title"]))
        trans, fail = fs.translate_text("\n\n".join(info["paras"]))
        if not fail and not HAN.search(vn_title):
            break
        bi_chan()
    else:
        with LOCK:
            state["failed"][key] = "Dich loi"
            stats["loi"] += 1
        fs._log(f"  DICH LOI (khong luu, lan sau thu lai): {info['title'][:40]}", "warn")
        return
    with LOCK:
        BLOCK["fail"] = 0
    trans = fs.apply_glossary(trans)
    name = fs.sanitize_filename(vn_title) or fs.sanitize_filename(fs._title_hanviet(info["title"]))
    with LOCK:  # trùng tên file với truyện khác ⇒ thêm số
        path, i = out_dir / f"{name}.txt", 2
        while path.exists():
            path, i = out_dir / f"{name} ({i}).txt", i + 1
        fs.write_novel_file(path, url, info, vn_title, trans.split("\n\n"))
        path.write_text(path.read_text(encoding="utf-8").replace("  Tags       :", "  Nhãn       :", 1), encoding="utf-8")
        state["done"][key] = f"{cat}/{path.name}"
        state["failed"].pop(key, None)
        stats["moi"] += 1
    fs._log(f"  [{cat}] {path.name} ({path.stat().st_size // 1024} KB)", "ok")


BLOCK = {"fail": 0}
HAN = re.compile(r"[一-鿿]")


def bi_chan():
    """Dịch lỗi: 1 luồng đổi IP (VPN Gate / WARP, các luồng khác chờ), mở lại Google nếu đã bị tắt. Lỗi liên tiếp ⇒ nghỉ lâu dần."""
    with LOCK:
        BLOCK["fail"] += 1
        n = BLOCK["fail"]
    if ROTATE.acquire(blocking=False):
        try:
            fs._log(f"Dich bi loi -> doi IP ({fs.VPN_TYPE})...", "warn")
            fs.rotate_ip()
            fs._engine_disabled.clear()
            fs._reset_translate_sessions()
        finally:
            ROTATE.release()
    else:
        with ROTATE:  # chờ luồng kia đổi IP xong
            pass
    time.sleep(min(10 * n, 120))


ROTATE = threading.Lock()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", type=int, default=1439, help="trang bắt đầu (0 = trang cuối hiện tại)")
    ap.add_argument("--to", dest="end", type=int, default=1, help="trang kết thúc")
    ap.add_argument("--threads", type=int, default=5, help="số truyện dịch cùng lúc")
    ap.add_argument("--delay", type=float, default=0.5, help="nghỉ giữa 2 trang danh sách")
    ap.add_argument("--lai-tu-dau", action="store_true", help="bỏ trang đã nhớ, làm lại từ --from")
    a = ap.parse_args()
    # Chỉ 1 cửa sổ chạy: 2 cửa sổ cùng ghi _progress.json ⇒ tải trùng "(2).txt" + mất tiến độ
    import msvcrt
    global _LOCK_F
    _LOCK_F = open(os.path.join(HERE, "update_fsnovel.lock"), "w")
    try:
        msvcrt.locking(_LOCK_F.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        fs._log("Dang co cua so khac chay tool nay - tat cua so do truoc.", "err")
        sys.exit(1)
    fs.DELAY = a.delay
    fs.ENGINE = "google"
    # bị chặn ⇒ đổi IP VPN Gate (anh Thai chốt 2026-12-15: thay WARP); máy không có SoftEther ⇒ WARP như cũ
    fs.VPN_TYPE = "vpngate" if fs.kho_net is not None and fs.kho_net.vpngate_ok() else "warp"
    if fs.kho_net is not None:
        fs.VPN_TYPE = fs.kho_net.chon_vpn(fs.VPN_TYPE)  # ô "Đổi IP bằng" của GUI
    fs._load_glossary()

    start = a.start
    if start <= 0:
        _, tp = fs.get_listing_page("https://fsnovel.com/")
        start = tp
    st = load_state()
    if not a.lai_tu_dau and st.get("from") == start and st.get("to") == a.end and st.get("next"):
        fs._log(f"Lam tiep tu trang {st['next']} (lan truoc dung giua chung)")
        cur = st["next"]
    else:
        cur = start
    step = -1 if start >= a.end else 1

    state = fs.load_progress(OUT)
    try:
        with open(PROGRESS_X, encoding="utf-8") as f:
            skip = {k.rstrip("/") for k in json.load(f)}
    except (FileNotFoundError, ValueError):
        skip = set()
    stats = {"moi": 0, "loi": 0, "co": 0}
    fs._log(f"Tai + dich fsnovel: trang {cur} -> {a.end}, {a.threads} truyen cung luc, luu vao {OUT}")

    # Không chờ hết 1 trang mới sang trang sau: luồng rảnh là nhận truyện tiếp (giữ tối đa threads*2 truyện chờ)
    pending = {}  # trang -> số truyện chưa xong
    slots = threading.Semaphore(a.threads * 2)

    def task(u, page):
        try:
            do_one(u, state, stats)
        except Exception as e:
            fs._log(f"  [Loi] {u[:60]}: {e}", "warn")
        finally:
            with LOCK:
                pending[page] -= 1
                fs.save_progress(OUT, state)
                # trang nhớ để chạy lại = trang cũ nhất còn truyện chưa xong
                left = [p for p, c in pending.items() if c > 0]
                save_state({"from": start, "to": a.end, "next": (max(left) if step < 0 else min(left)) if left else cur})
            slots.release()

    pool = ThreadPoolExecutor(a.threads)
    try:
        while (cur - a.end) * step <= 0:
            url = "https://fsnovel.com/" if cur == 1 else f"https://fsnovel.com/page/{cur}/"
            novels, _ = fs.get_listing_page(url)
            todo = list(dict.fromkeys(n["novel_url"] for n in novels if n["novel_url"].rstrip("/") not in state["done"] and n["novel_url"].rstrip("/") not in skip))
            stats["co"] += len(novels) - len(todo)
            fs._log(f"Trang {cur}: {len(novels)} truyen, {len(todo)} moi")
            with LOCK:
                pending[cur] = len(todo)
            for u in todo:
                slots.acquire()
                pool.submit(task, u, cur)
            cur += step
            if not todo:
                with LOCK:
                    if not any(c > 0 for c in pending.values()):
                        save_state({"from": start, "to": a.end, "next": cur})
            time.sleep(a.delay)
        pool.shutdown(wait=True)
        save_state({})
    except KeyboardInterrupt:
        fs._log("Dung giua chung - chay lai se lam tiep.", "warn")
        pool.shutdown(wait=False, cancel_futures=True)
    with LOCK:
        fs.save_progress(OUT, state)
    fs._log(f"Xong: moi {stats['moi']} | da co {stats['co']} | loi dich/tai {stats['loi']} (chay lai se thu lai)", "ok")


if __name__ == "__main__":
    main()
