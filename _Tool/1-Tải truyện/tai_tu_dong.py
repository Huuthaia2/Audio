# -*- coding: utf-8 -*-
"""Tải truyện TỰ ĐỘNG mỗi đêm trên PC (anh Thai chốt 2026-12-25) — Task Scheduler "Kho Truyen - tai truyen moi dem".

Dùng chung danh sách nguồn với tool 4 (kho_truyen_gui.SOURCES): từng nguồn lần lượt, mỗi nguồn tối đa LIMIT phút (hết giờ
⇒ dừng, tool đã lưu tiến độ, đêm sau làm tiếp) ⇒ đồng bộ web ⇒ stories.json + trung.json ⇒ commit + push (chỉ phần truyện)
⇒ A10 tự lấy về trong 30 phút.
Chốt an toàn: số truyện của nguồn nào tụt quá MAX_DROP so với trước khi chạy ⇒ KHÔNG commit / push, ghi rõ trong nhật ký.

    python tai_tu_dong.py                      chạy đủ
    python tai_tu_dong.py --nguon doctruyen14  chỉ vài nguồn (cách nhau dấu phẩy)
    python tai_tu_dong.py --khong-push         không commit / push
    python tai_tu_dong.py --chi-day            chỉ đẩy lên GitHub (bat 2). Lịch mỗi đêm đã TẮT 2026-12-25: anh Thai quét tay bằng tool 4
Nhật ký: tu_dong.log (cạnh file này). Không tự tải khi tool 4 đang chạy fsnovel / 18mh (tool con có khoá riêng).
"""
import argparse
import json
import msvcrt
import os
import subprocess
import sys
import tempfile
import threading
import time

import kho_truyen_gui as G

#region Fields
LIMIT = 60            # phút / nguồn
GRACE = 10            # phút chờ thêm cho nguồn dừng được sau truyện đang tải
MAX_DROP = 20
# 2026-12-25: alicesw đòi "vé đọc", 18mh dựng trang kiểm tra trình duyệt ⇒ tool không lấy được chương, chạy chỉ tốn giờ + gõ cửa
# trang cả đêm. Trang mở lại thì bỏ khỏi đây (gọi thẳng --nguon <khoá> vẫn chạy).
SKIP = ("alice", "18mh")
LOG = os.path.join(G.TOOL_DIR, "tu_dong.log")
STOP = os.path.join(tempfile.gettempdir(), "tai_tu_dong.stop")   # riêng, không dùng chung cờ dừng của cửa sổ tool 4
WARP = r"C:\Program Files\Cloudflare\Cloudflare WARP\warp-cli.exe"
#endregion


#region Private
def log(s):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + s + "\n")
    if sys.stdout:
        print(s, flush=True)


def run(cmd, cwd, limit, graceful=False):
    """Chạy 1 lệnh con, ghi nhật ký (bỏ dòng tiến độ) ⇒ mã thoát, None = hết giờ."""
    if os.path.exists(STOP):
        os.remove(STOP)
    env = G.child_env(STOP, G.load_settings().get("vpn", ""))
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                         encoding="utf-8", errors="replace", cwd=cwd, env=env, creationflags=G.NOWIN)

    def read():
        for line in p.stdout:
            s = line.strip()
            if s and not s.startswith("@@") and not G.PROGRESS.search(s):
                log("    " + s[:300])
    t = threading.Thread(target=read, daemon=True)
    t.start()
    late = False
    try:
        p.wait(limit * 60)
    except subprocess.TimeoutExpired:
        late = True
        log(f"[*] Hết {limit} phút ⇒ dừng, lần sau làm tiếp")
        if graceful:
            open(STOP, "w").close()
            try:
                p.wait(GRACE * 60)
            except subprocess.TimeoutExpired:
                pass
        if p.poll() is None:
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=G.NOWIN)
    t.join(10)
    return None if late else p.returncode


def git(*a, timeout=600):
    r = subprocess.run(["git", "-c", "safe.directory=" + G.ROOT_DIR.replace("\\", "/"), "-c", "core.quotepath=false", *a],
                       cwd=G.ROOT_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                       creationflags=G.NOWIN, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    return r.returncode, (r.stdout + r.stderr).strip()


def counts():
    return {s["dir"]: G.count_files(s["dir"]) for s in G.SOURCES}


def public_ip():
    import requests
    try:
        return requests.get("https://api.ipify.org", timeout=10).text.strip()
    except requests.RequestException:
        return ""


def vpn_off(ip0):
    """IP khác lúc bắt đầu ⇒ tool tải truyện đã đổi IP ⇒ ngắt VPN, trả mạng máy về như cũ."""
    ip = public_ip()
    if ip and ip == ip0:
        return
    log("[*] Ngắt VPN do tool tải truyện bật")
    subprocess.run([WARP, "disconnect"], capture_output=True, creationflags=G.NOWIN)
    sys.path.insert(0, G.ALICE_DIR)
    try:
        import kho_net
        import veepn
        kho_net._ngat_softether()
        veepn.ngat()
    except Exception as e:
        log(f"[!] Ngắt VPN: {type(e).__name__}: {e}")


def merge():
    """Ghép origin/main. stories.json / trung.json (1 dòng, A10 cũng ghi) đụng nhau ⇒ lấy tạm bản PC rồi lập lại chỉ mục:
    truyện A10 thêm nằm ở file riêng + a10.json nên không mất. Đụng file khác ⇒ bỏ, để người xem."""
    rc, m = git("merge", "--no-edit", "origin/main")
    if rc:
        bad = [x for x in git("diff", "--name-only", "--diff-filter=U")[1].splitlines() if x]
        if not bad or set(bad) - {"stories.json", "trung.json"}:
            git("merge", "--abort")
            log(f"[!] Không ghép được với GitHub (đêm sau thử lại): {', '.join(bad[:5])} {m[-300:]}")
            return False
        git("checkout", "--ours", "--", *bad)
        git("add", "--", *bad)
        rc, m = git("commit", "-q", "--no-edit")
        if rc:
            git("merge", "--abort")
            log("[!] Ghép với GitHub lỗi: " + m[-300:])
            return False
    for s in ("sync_nguon_khac.py", "update_index.py"):
        run(*G.web(s), 30)
    git("add", "-A", "--", "stories.json", "Truyện")
    if git("diff", "--cached", "--quiet", "--", "stories.json", "Truyện")[0]:
        git("commit", "-q", "-m", "Lap lai chi muc sau khi ghep truyen A10", "--", "stories.json", "Truyện")
    return True


def pull():
    git("fetch", "-q", "origin")
    if git("rev-list", "--count", "HEAD..origin/main")[1] == "0":
        return
    rc, m = git("merge", "--ff-only", "origin/main")
    if rc:
        log("[*] Chưa kéo được bản GitHub trước khi chạy (sẽ ghép lúc đẩy): " + m[-200:])


def push(msg):
    paths = ["stories.json", "trung.json", "Truyện"]
    git("add", "-A", "--", *paths)
    git("add", "-u", "--", "_Tool/1-Tải truyện/*.json", "_Tool/2-Cập nhật web/*.json")   # tiến độ / thông tin truyện
    names = [x for x in git("diff", "--cached", "--name-only")[1].splitlines()
             if x in paths or x.startswith(("Truyện/", "_Tool/1-Tải truyện/", "_Tool/2-Cập nhật web/"))]
    if names:
        spec = os.path.join(tempfile.gettempdir(), "tai_tu_dong_paths.txt")
        with open(spec, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(names))
        rc, out = git("commit", "-q", "-m", msg, "--pathspec-from-file=" + spec)   # không kéo theo file đang làm dở khác
        if rc:
            log("[!] commit lỗi: " + out[-400:])
            return
        log(f"[*] Đã commit {len(names)} file")
    elif git("rev-list", "--count", "origin/main..HEAD")[1] == "0":
        log("[*] Không có gì mới để đẩy")
        return
    for _ in range(3):
        rc, out = git("push", "origin", "main", timeout=1800)
        if not rc:
            log("[OK] Đã đẩy lên GitHub, A10 tự lấy về trong 30 phút")
            return
        git("fetch", "-q", "origin")          # A10 vừa đẩy link mới ⇒ ghép rồi đẩy lại
        if not merge():
            return
    log("[!] push lỗi: " + out[-400:])
#endregion


#region Public
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nguon", default="")
    ap.add_argument("--phut", type=float, default=LIMIT)
    ap.add_argument("--khong-push", action="store_true")
    ap.add_argument("--chi-day", action="store_true", help="chỉ commit + ghép bản A10 + push (bat 2 gọi)")
    a = ap.parse_args()
    lock = open(os.path.join(tempfile.gettempdir(), "tai_tu_dong.lock"), "w")
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        return 1
    if os.path.exists(LOG) and os.path.getsize(LOG) > 2_000_000:
        os.replace(LOG, LOG + ".cu.log")
    if a.chi_day:
        push("Cap nhat truyen moi")
        return 0
    want = [x for x in a.nguon.split(",") if x]
    srcs = [s for s in G.SOURCES if (s["key"] in want if want else not s["key"].startswith(SKIP))]
    log(f"\n===== {time.strftime('%d/%m/%Y')} tải truyện tự động: {', '.join(s['key'] for s in srcs)} =====")
    if not a.khong_push:
        pull()                       # A10 đẩy truyện nó tự tải trong ngày ⇒ lấy về trước khi quét, khỏi tải lại / lập chỉ mục thiếu
    before, ip0 = counts(), public_ip()
    # fsnovel: chỉ các trang đầu (truyện mới đăng); quét cả 1.439 trang thì dùng tool 4
    opt = {"threads": max(1, int(G.load_settings().get("threads", 1))), "link": G.load_settings().get("link", "")}
    syncs = []
    for s in srcs:
        log(f"--- {s['name']}")
        for cmd, cwd in s["run"](opt):
            if s["key"] == "fsnovel":
                cmd = [("15" if x == "1439" else x) for x in cmd]
            if not os.path.isdir(cwd):
                log(f"[!] Không thấy {cwd} ⇒ bỏ qua nguồn này")
                break
            rc = run(cmd, cwd, a.phut, s.get("graceful", False))
            if rc:
                log(f"[!] {s['name']} báo lỗi (mã {rc})")
        else:
            syncs += [c for c in s["sync"] if c not in syncs]
    vpn_off(ip0)
    log("--- đồng bộ web")
    for cmd, cwd in syncs + [G.web("update_index.py")]:
        if run(cmd, cwd, 30):
            log(f"[!] {os.path.basename(cmd[2])} lỗi")
    after = counts()
    log("Số truyện: " + ", ".join(f"{d} {before[d]}→{n}" for d, n in after.items()))
    drop = [d for d, n in after.items() if n < before[d] - MAX_DROP]
    if drop:
        log(f"[!!] Số truyện tụt bất thường ở {', '.join(drop)} ⇒ KHÔNG đẩy lên GitHub. Lấy lại: git checkout -- Truyện stories.json")
        return 1
    run(*G.web("build_trung.py"), 60)
    if not a.khong_push:
        new = sum(max(0, n - before[d]) for d, n in after.items())
        push(f"Cap nhat truyen moi (tu dong): +{new} truyen")
    log("===== xong =====")
    return 0
#endregion


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        import traceback
        log("[LỖI] " + traceback.format_exc())
        sys.exit(1)
