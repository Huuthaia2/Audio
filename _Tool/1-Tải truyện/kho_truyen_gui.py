# -*- coding: utf-8 -*-
"""Tải + cập nhật MỌI nguồn truyện trong 1 cửa sổ (anh Thai chốt 2026-12-15, thay bat 4-8 cũ) — bố cục giống tool 9
"Lấy link video ảnh": trái = danh sách nguồn (giữ Ctrl chọn nhiều) + tuỳ chọn + nút; phải = nhật ký.
Chạy bằng "_Tool/4. Tải và cập nhật truyện.bat".

- Các nguồn chọn chạy LẦN LƯỢT (alicesw tải + dịch ghi chung file trạng thái ⇒ không chạy song song), mỗi bước là 1 tiến
  trình con (tool cũ giữ nguyên, vẫn chạy riêng được).
- Xong (hoặc bấm Dừng) ⇒ luôn đồng bộ web: sync của từng nguồn đã chạy + update_index.py 1 lần (KHÔNG push).
- Nguồn tiếng Trung (alicesw, fsnovel, 18mh) dịch bằng Google cổng web Chrome (gweb), bị chặn ⇒ tự đổi IP bằng VPN
  chọn ở ô "Đổi IP bằng" (VeePN / VPN Gate / WARP — alicesw/kho_net.py, gửi qua biến môi trường KHO_VPN).
- Dừng: truyencogiaothao dừng sau truyện đang tải (file cờ KHO_STOP_FILE); nguồn khác tắt ngay tiến trình (tool tự lưu
  tiến độ, chạy lại sẽ làm tiếp).
"""
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText

TOOL_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(TOOL_DIR))
# Repo tải + dịch: cạnh repo Audio; không có (ổ D exFAT không nối thư mục được) ⇒ bản trong Documents
ALICE_DIR = os.path.join(os.path.dirname(ROOT_DIR), "alicesw")
if not os.path.isdir(ALICE_DIR):
    ALICE_DIR = os.path.join(os.path.expanduser("~"), "Documents", "zzz", "alicesw")
WEB_DIR = os.path.join(os.path.dirname(TOOL_DIR), "2-Cập nhật web")
SETTINGS = os.path.join(TOOL_DIR, "kho_truyen_gui.json")  # ô số luồng, link 18mh, nguồn đang chọn — nhớ cho lần sau
STOP_FILE = os.path.join(tempfile.gettempdir(), "kho_truyen_gui.stop")
VPNS = [("VeePN", "veepn"), ("VPN Gate", "vpngate"), ("Cloudflare WARP", "warp"), ("Không đổi IP", "none")]
LINK_18MH = "https://18mh.net/novel/all/jtll"
# Dòng tiến độ in đè (\r) ⇒ hiện ở dòng "đang làm", không đổ vào nhật ký
PROGRESS = re.compile(r"\[\s*\d+/\s*\d+\]|^Progress:|Dang tai trang|Dang dich|\(da xong\)")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_py = sys.executable
if os.path.basename(_py).lower() == "pythonw.exe" and os.path.exists(os.path.join(os.path.dirname(_py), "python.exe")):
    _py = os.path.join(os.path.dirname(_py), "python.exe")  # bat chạy qua pythonw ⇒ tiến trình con dùng python (có stdout)
PY = [_py, "-u"]


def child_env(stop_file, vpn):
    """Biến môi trường cho tool con: chỗ repo alicesw + gweb.py (kho_net của alicesw import, tìm cạnh nó thì không thấy)"""
    tts = os.path.join(os.path.dirname(TOOL_DIR), "6-Đọc truyện TTS")
    return {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", "KHO_STOP_FILE": stop_file, "KHO_VPN": vpn,
            "KHO_ALICE_DIR": ALICE_DIR, "PYTHONPATH": os.pathsep.join(x for x in (tts, os.environ.get("PYTHONPATH")) if x)}


def tool(name, *args):
    return PY + [os.path.join(TOOL_DIR, name), *args]


def web(name, *args):
    return (PY + [os.path.join(WEB_DIR, name), *args], ROOT_DIR)


def full(o, flag="--quet-het"):
    """Ô "Quét lại tất cả" đang tích ⇒ thêm cờ bỏ mốc lần quét trước (tai_tu_dong.py không truyền khoá này ⇒ quét thường)"""
    return [flag] if o.get("full") else []


# Mỗi nguồn: tên, mô tả, thư mục truyện (đếm), run(opt) ⇒ [(lệnh, cwd)], sync = [(lệnh, cwd)] chạy sau cùng
SOURCES = [
    dict(key="giaothao", name="truyencogiaothao", lang="Việt", dir="2-truyencogiaothao", graceful=True,
         desc="https://truyencogiaothaox.net — nối chương mới + tải truyện mới, chia thể loại",
         run=lambda o: [(tool("update_truyencogiaothao.py", "--cli", *full(o)), TOOL_DIR)],
         sync=[]),  # tool tự chạy auto_sort_giaothao.py + update_index.py
    # doctruyen14 (anh Thai 2026-12-25): ghi thẳng Truyện/8-doctruyen14, KHÔNG sync (máy không có thư mục nguồn txt)
    dict(key="doctruyen14", name="doctruyen14", lang="Việt", dir="8-doctruyen14", graceful=True,
         desc="https://doctruyen14.net — truyện mới + chương mới, bỏ bản sao (nhà mạng chặn ⇒ tự bật WARP rồi tắt)",
         run=lambda o: [(tool("tai_theo_link.py", "--cli", "https://doctruyen14.net/truyen-sex-nguoi-lon/", *full(o)), TOOL_DIR)],
         sync=[]),
    # Tải xong mới dịch, 2 lệnh nối nhau (anh Thai gộp 2026-12-25); tải lỗi / bị chặn ⇒ vẫn dịch nốt bản gốc đã có
    dict(key="alicesw", name="alicesw — tải + dịch", lang="Trung", dir="4-alicesw",
         desc="https://www.alicesw.com (tag 母子) — tải truyện mới + chương mới rồi dịch (gweb, lỗi ⇒ Google cũ)",
         run=lambda o: [(tool("update_alicesw.py", "--tai", "--vpn", "auto", *full(o)), ALICE_DIR),
                        (PY + ["alicesw_translate.py", "--file-workers", str(o["threads"]), "--engine", "google", "--retry-failed",
                               "--vpn", "auto"], ALICE_DIR)],
         sync=[web("sync_alicesw.py")]),
    dict(key="fsnovel", name="fsnovel — tải + dịch", lang="Trung", dir="6-fsnovel",
         desc="https://fsnovel.com — tải + dịch truyện mới (nhớ trang đang làm)",
         run=lambda o: [(tool("update_fsnovel.py", "--from", "1439", "--to", "1", "--threads", str(o["threads"]),
                             *full(o, "--lai-tu-dau")), TOOL_DIR)],
         sync=[(tool("tag_cu_fsnovel.py"), TOOL_DIR), web("sync_nguon_khac.py"),
               (tool("fsnovel_views.py", "--days", "30"), TOOL_DIR)]),
    dict(key="18mh", name="18mh — tải + dịch", lang="Trung", dir="9-18mh",
         desc="https://18mh.net — tải + dịch theo link trang danh sách (ô Link 18mh)",
         run=lambda o: [(tool("update_18mh.py", "--cat", o["link"] or LINK_18MH, "--threads", str(o["threads"]), *full(o)), TOOL_DIR)],
         sync=[web("sync_nguon_khac.py")]),
]


def count_files(d):
    n = 0
    for _, _, fs in os.walk(os.path.join(ROOT_DIR, "Truyện", d)):
        n += sum(f.endswith((".txt", ".txt.gz")) for f in fs)
    return n


def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.proc = None
        self.graceful = False
        self.stop_ev = threading.Event()
        self.worker = None
        self.lock = threading.Lock()
        st = load_settings()

        root.title("Tải + cập nhật truyện — Kho Truyện")
        root.geometry("1100x700")
        self.head = tk.StringVar(value="Chọn nguồn bên trái (giữ Ctrl để chọn nhiều) rồi bấm Chạy")
        tk.Label(root, textvariable=self.head, anchor="w", justify="left", font=("Segoe UI", 10, "bold"),
                 bg="#1f2937", fg="white", padx=8, pady=6).pack(fill="x")

        pw = dict(sashwidth=7, sashrelief="raised", bd=0)
        body = tk.PanedWindow(root, orient="horizontal", **pw)
        body.pack(fill="both", expand=True)
        left = tk.Frame(body, padx=6, pady=6)
        right = tk.Frame(body, padx=6, pady=6)
        body.add(left, minsize=300, stretch="always")
        body.add(right, minsize=300, stretch="always")
        root.after(50, lambda: body.sash_place(0, 430, 0))

        tk.Label(left, text="Nguồn (giữ Ctrl để chọn nhiều):").pack(anchor="w")
        self.lb = tk.Listbox(left, selectmode="extended", height=10, exportselection=False, font=("Segoe UI", 10))
        self.lb.pack(fill="both", expand=True)
        for s in SOURCES:
            self.lb.insert("end", f"{s['lang']:5}  {s['name']}  ({count_files(s['dir'])} truyện)")
        for i, s in enumerate(SOURCES):
            if s["key"] in st.get("selected", []):
                self.lb.selection_set(i)
        self.lb.bind("<<ListboxSelect>>", lambda e: self._show_head())

        opt = tk.Frame(left)
        opt.pack(fill="x", pady=(6, 2))
        tk.Label(opt, text="Số luồng dịch (nguồn Trung):").grid(row=0, column=0, sticky="w")
        self.threads = tk.StringVar(value=str(st.get("threads", 1)))
        ttk.Spinbox(opt, from_=1, to=16, width=5, textvariable=self.threads).grid(row=0, column=1, sticky="w", padx=4)
        tk.Label(opt, text="Link 18mh (trống = mặc định):").grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.link = tk.StringVar(value=st.get("link", ""))
        ttk.Entry(opt, textvariable=self.link).grid(row=2, column=0, columnspan=2, sticky="we")
        tk.Label(opt, text=f"Mặc định: {LINK_18MH} — nhiều link cách nhau dấu phẩy", fg="#6b7280").grid(
            row=3, column=0, columnspan=2, sticky="w")
        tk.Label(opt, text="Bị chặn thì đổi IP bằng:").grid(row=4, column=0, sticky="w", pady=(4, 0))
        self.vpn = tk.StringVar(value=next((n for n, k in VPNS if k == st.get("vpn")), VPNS[0][0]))
        ttk.Combobox(opt, textvariable=self.vpn, values=[n for n, _ in VPNS], state="readonly", width=16).grid(
            row=4, column=1, sticky="w", padx=4, pady=(4, 0))
        tk.Label(opt, text="VeePN: cần bật Settings > Connect AI apps trong app. Lỗi ⇒ VPN Gate",
                 fg="#6b7280").grid(row=5, column=0, columnspan=2, sticky="w")
        # Không lưu vào settings: mở lại tool là tắt, khỏi quên mà lần nào cũng quét hết (rất lâu)
        self.full = tk.BooleanVar(value=False)
        ttk.Checkbutton(opt, text="Quét lại tất cả (bỏ mốc lần quét trước, lâu hơn)", variable=self.full).grid(
            row=6, column=0, columnspan=2, sticky="w", pady=(6, 0))
        opt.columnconfigure(0, weight=1)

        self.b_run = ttk.Button(left, text="Chạy (tải + cập nhật)", command=self.start)
        self.b_stop = ttk.Button(left, text="Dừng", command=self.stop, state="disabled")
        self.b_run.pack(fill="x", pady=(8, 2))
        self.b_stop.pack(fill="x", pady=2)

        self.step = tk.StringVar(value="")
        tk.Label(right, textvariable=self.step, anchor="w", font=("Segoe UI", 10, "bold")).pack(fill="x")
        self.bar = ttk.Progressbar(right, mode="determinate")
        self.bar.pack(fill="x", pady=(2, 2))
        self.cur = tk.StringVar(value="")
        tk.Label(right, textvariable=self.cur, anchor="w", fg="#6b7280").pack(fill="x")
        self.text = ScrolledText(right, font=("Consolas", 9), wrap="word", state="disabled")
        self.text.pack(fill="both", expand=True, pady=(4, 0))

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._show_head()
        root.after(100, self.pump)

    def start(self):
        sel = [SOURCES[i] for i in self.lb.curselection()]
        if not sel:
            messagebox.showinfo("Chưa chọn nguồn", "Chọn ít nhất 1 nguồn bên trái (giữ Ctrl để chọn nhiều).")
            return
        try:
            threads = max(1, min(16, int(self.threads.get())))
        except ValueError:
            threads = 1
        opt = {"threads": threads, "link": self.link.get().strip(), "full": self.full.get()}
        self.vpn_key = dict(VPNS)[self.vpn.get()]
        self._save({"threads": threads, "link": opt["link"], "vpn": self.vpn_key, "selected": [s["key"] for s in sel]})
        self.stop_ev.clear()
        try:
            os.remove(STOP_FILE)
        except OSError:
            pass
        self.b_run.config(state="disabled")
        self.b_stop.config(state="normal")
        self.lb.config(state="disabled")
        self.worker = threading.Thread(target=self.run, args=(sel, opt), daemon=True)
        self.worker.start()

    def stop(self):
        if not (self.worker and self.worker.is_alive()):
            return
        self.stop_ev.set()
        self.b_stop.config(state="disabled")
        with self.lock:
            p, graceful = self.proc, self.graceful
        if graceful:
            open(STOP_FILE, "w").close()
            self.log("[*] Dừng: chờ xong truyện đang tải, rồi đồng bộ web...")
        else:
            self.log("[*] Dừng: tắt tiến trình đang chạy (tool đã lưu tiến độ), rồi đồng bộ web...")
            self.kill(p)

    def run(self, sel, opt):
        done = []
        for k, s in enumerate(sel, 1):
            if self.stop_ev.is_set():
                break
            self.q.put(("step", f"[{k}/{len(sel)}] {s['name']}"))
            self.q.put(("prog", 0, 1))
            self.log(f"\n========== {s['name']} ==========")
            done.append(s)
            for cmd, cwd in s["run"](opt):
                if self.stop_ev.is_set():
                    break
                self.exec(cmd, cwd, graceful=s.get("graceful", False))
        # Đồng bộ web: sync của nguồn đã chạy (mỗi lệnh 1 lần) + update_index.py — luôn chạy, kể cả khi bấm Dừng
        syncs, seen = [], set()
        for s in done:
            for cmd, cwd in s["sync"]:
                if tuple(cmd) not in seen:
                    seen.add(tuple(cmd))
                    syncs.append((cmd, cwd))
        if done:
            syncs.append(web("update_index.py"))
            self.q.put(("step", "Đồng bộ web (Truyện\\... + stories.json, KHÔNG push)"))
            for cmd, cwd in syncs:
                self.log(f"\n[*] Chạy {os.path.basename(cmd[2])}...")
                self.exec(cmd, cwd, indent=True)
        self.q.put(("step", ("Đã dừng" if self.stop_ev.is_set() else "Xong") +
                    " — muốn đưa lên web online: chạy \"2. Cập nhật web.bat\""))
        self.q.put(("cur", ""))
        self.q.put(("end",))

    def exec(self, cmd, cwd, graceful=False, indent=False):
        env = child_env(STOP_FILE, self.vpn_key)
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                                 encoding="utf-8", errors="replace", cwd=cwd, env=env, creationflags=NOWIN)
        except OSError as e:
            self.log(f"[!] Không chạy được {os.path.basename(cmd[2])}: {e}")
            return
        with self.lock:
            self.proc, self.graceful = p, graceful
        for line in p.stdout:  # text mode: "\r" (dòng tiến độ in đè) cũng tách thành dòng riêng
            line = line.rstrip()
            if line.strip():
                self.on_line(line, indent)
        p.wait()
        with self.lock:
            self.proc, self.graceful = None, False
        if p.returncode and not self.stop_ev.is_set():
            self.log(f"[!] {os.path.basename(cmd[2])} báo lỗi (mã {p.returncode}).")

    def on_line(self, line, indent):
        s = line.strip()
        if s.startswith("@@"):
            kind, _, rest = s[2:].partition(" ")
            if kind == "step":
                self.q.put(("cur", rest))
            elif kind == "cur":
                self.q.put(("cur", rest))
            elif kind == "prog":
                a, _, b = rest.partition(" ")
                if a.isdigit() and b.isdigit():
                    self.q.put(("prog", int(a), int(b)))
            return
        m = re.match(r"── Trang (\d+)/(\d+)|\[\S+\] Trang (\d+)/(\d+)", s)
        if m:
            a, b = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
            self.q.put(("prog", int(a), int(b)))
        if PROGRESS.search(s):
            self.q.put(("cur", s))
            return
        self.log(("    " if indent else "") + line)

    def kill(self, p):
        if p and p.poll() is None:
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=NOWIN)

    def log(self, msg):
        self.q.put(("log", msg))

    def _show_head(self):
        sel = [SOURCES[i] for i in self.lb.curselection()]
        self.head.set(" · ".join(s["desc"] for s in sel) if sel else
                      "Chọn nguồn bên trái (giữ Ctrl để chọn nhiều) rồi bấm Chạy")

    def _save(self, d):
        try:
            with open(SETTINGS, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False)
        except OSError:
            pass

    def _add_log(self, line):
        self.text.config(state="normal")
        self.text.insert("end", line + "\n")
        self.text.see("end")
        self.text.config(state="disabled")

    def pump(self):
        try:
            while True:
                kind, *a = self.q.get_nowait()
                if kind == "log":
                    self._add_log(a[0])
                elif kind == "step":
                    self.step.set(a[0])
                elif kind == "cur":
                    self.cur.set(a[0][:160])
                elif kind == "prog":
                    self.bar.config(maximum=max(1, a[1]), value=a[0])
                elif kind == "end":
                    self.b_run.config(state="normal")
                    self.b_stop.config(state="disabled")
                    self.lb.config(state="normal")
                    sel = self.lb.curselection()
                    for i, s in enumerate(SOURCES):  # số truyện sau khi tải
                        self.lb.delete(i)
                        self.lb.insert(i, f"{s['lang']:5}  {s['name']}  ({count_files(s['dir'])} truyện)")
                    for i in sel:
                        self.lb.selection_set(i)
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def on_close(self):
        if self.worker and self.worker.is_alive():
            if not messagebox.askyesno("Đang chạy", "Đang tải / dịch. Tắt ngay và đóng cửa sổ?\n"
                                       "(Tool đã lưu tiến độ, lần sau chạy lại sẽ làm tiếp; web chưa được đồng bộ.)"):
                return
            self.stop_ev.set()
            with self.lock:
                p = self.proc
            self.kill(p)
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
