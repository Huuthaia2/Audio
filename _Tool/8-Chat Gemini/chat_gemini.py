# -*- coding: utf-8 -*-
"""Cửa sổ chat với Gemini. Key đọc từ GEMINI_API_KEY trong file .env ở gốc project (git đã bỏ qua)."""
import os
import queue
import threading
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

import requests

ENV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".env")
URL = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent"
# Đã test chạy được với gói miễn phí (2026-12-17), xếp theo thứ tự nên dùng
MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash", "gemini-3.5-flash", "gemini-3.8-flash"]
HINTS = {
    400: "Key sai hoặc yêu cầu không hợp lệ.",
    403: "Key không có quyền, hoặc VPN đang ra ở nước không được hỗ trợ.",
    404: "Model này không dùng được nữa, chọn model khác.",
    429: "Hết lượt miễn phí. Chờ một lúc hoặc chọn model khác.",
    503: "Model đang quá tải. Thử lại hoặc chọn model khác.",
}


def read_key():
    try:
        with open(ENV, encoding="utf-8-sig") as f:
            for line in f:
                if line.startswith("GEMINI_API_KEY="):
                    return line.split("=", 1)[1].strip().strip("\"'")
    except OSError:
        pass
    return ""


def ask(model, history):
    """Gửi cả cuộc trò chuyện, trả về câu trả lời. Lỗi ⇒ RuntimeError có lời nhắn đọc được."""
    key = read_key()
    if not key:
        raise RuntimeError("Chưa có key: điền GEMINI_API_KEY=... vào file .env ở gốc project.")
    try:
        r = requests.post(URL % model, headers={"x-goog-api-key": key}, json={"contents": history}, timeout=(15, 120))
        data = r.json()
    except requests.Timeout:
        raise RuntimeError("Quá 2 phút chưa trả lời. Thử lại hoặc chọn model khác.") from None
    except (requests.RequestException, ValueError):
        raise RuntimeError("Không kết nối được tới Google. Kiểm tra mạng / VPN.") from None
    if not r.ok:
        raise RuntimeError("Lỗi %d: %s\n%s" % (r.status_code, HINTS.get(r.status_code, ""),
                                               data.get("error", {}).get("message", "")[:300]))
    cand = (data.get("candidates") or [{}])[0]
    text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []) if not p.get("thought"))
    if not text:
        why = cand.get("finishReason") or data.get("promptFeedback", {}).get("blockReason") or "không rõ"
        raise RuntimeError("Gemini không trả lời (lý do: %s)." % why)
    return text


class App:
    def __init__(self, root):
        self.root, self.history, self.q, self.busy = root, [], queue.Queue(), False
        root.title("Chat Gemini")
        root.geometry("820x640")
        root.minsize(480, 360)

        top = tk.Frame(root, bg="#1f2937", padx=8, pady=6)
        top.pack(fill="x")
        tk.Label(top, text="Model:", bg="#1f2937", fg="white", font=("Segoe UI", 10, "bold")).pack(side="left")
        self.model = tk.StringVar(value=MODELS[0])
        ttk.Combobox(top, textvariable=self.model, values=MODELS, state="readonly", width=24).pack(side="left", padx=6)
        self.b_new = ttk.Button(top, text="Chat mới", command=self.new_chat)
        self.b_new.pack(side="right")

        bottom = tk.Frame(root, padx=8, pady=8)
        bottom.pack(side="bottom", fill="x")
        self.status = tk.StringVar(value="Enter: gửi  ·  Shift+Enter: xuống dòng")
        tk.Label(bottom, textvariable=self.status, anchor="w", fg="#6b7280", font=("Segoe UI", 9)).pack(side="bottom", fill="x")
        self.b_send = ttk.Button(bottom, text="Gửi", command=self.send)
        self.b_send.pack(side="right", fill="y", padx=(6, 0))
        self.inp = tk.Text(bottom, height=4, font=("Segoe UI", 11), wrap="word", undo=True)
        self.inp.pack(side="left", fill="both", expand=True)
        self.inp.bind("<Return>", self.on_enter)
        self.inp.focus_set()

        self.view = ScrolledText(root, font=("Segoe UI", 11), wrap="word", state="disabled", padx=10, pady=8)
        self.view.pack(fill="both", expand=True)
        self.view.tag_config("me", foreground="#1d4ed8", font=("Segoe UI", 11, "bold"), spacing1=8)
        self.view.tag_config("ai", foreground="#047857", font=("Segoe UI", 11, "bold"), spacing1=8)
        self.view.tag_config("err", foreground="#b91c1c")
        root.after(100, self.poll)

    def add(self, text, tag=""):
        self.view.config(state="normal")
        self.view.insert("end", text + "\n", tag)
        self.view.config(state="disabled")
        self.view.see("end")

    def on_enter(self, e):
        if e.state & 1:  # Shift ⇒ để Text tự xuống dòng
            return None
        self.send()
        return "break"

    def set_busy(self, busy):
        self.busy = busy
        for b in (self.b_send, self.b_new):
            b.config(state="disabled" if busy else "normal")

    def send(self):
        text = self.inp.get("1.0", "end").strip()
        if not text or self.busy:
            return
        self.inp.delete("1.0", "end")
        self.add("Bạn", "me")
        self.add(text)
        self.history.append({"role": "user", "parts": [{"text": text}]})
        self.set_busy(True)
        self.status.set("Đang chờ Gemini trả lời...")
        threading.Thread(target=self.work, args=(self.model.get(), list(self.history)), daemon=True).start()

    def work(self, model, history):
        try:
            self.q.put((model, ask(model, history), None))
        except Exception as e:
            self.q.put((model, None, str(e)))

    def poll(self):
        try:
            model, text, err = self.q.get_nowait()
        except queue.Empty:
            pass
        else:
            if err:  # bỏ câu vừa gửi khỏi lịch sử, trả lại ô nhập để gửi lại
                old = self.history.pop()["parts"][0]["text"]
                if not self.inp.get("1.0", "end").strip():
                    self.inp.insert("1.0", old)
                self.add(err, "err")
            else:
                self.history.append({"role": "model", "parts": [{"text": text}]})
                self.add(model, "ai")
                self.add(text.strip())
            self.set_busy(False)
            self.status.set("Enter: gửi  ·  Shift+Enter: xuống dòng")
        self.root.after(100, self.poll)

    def new_chat(self):
        self.history = []
        self.view.config(state="normal")
        self.view.delete("1.0", "end")
        self.view.config(state="disabled")
        self.inp.focus_set()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
