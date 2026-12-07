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
HAN = re.compile(r"[4e00-9fff]")


def bi_chan():
    """Dịch lỗi: 1 luồng đổi IP qua WARP (các luồng khác chờ), mở lại Google nếu đã bị tắt. Lỗi liên tiếp ⇒ nghỉ lâu dần."""
    with LOCK:
        BLOCK["fail"] += 1
        n = BLOCK["fail"]
    if ROTATE.acquire(blocking=False):
        try:
            fs._log("Dich bi loi -> doi IP (WARP)...", "warn")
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
    fs.DELAY = a.delay
    fs.ENGINE = "google"
    fs.VPN_TYPE = "warp"  # bị chặn ⇒ đổi IP như tool alicesw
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
            todo = [n["novel_url"] for n in novels if n["novel_url"].rstrip("/") not in state["done"] and n["novel_url"].rstrip("/") not in skip]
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
