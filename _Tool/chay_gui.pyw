"""Chạy tool GUI (tkinter) KHÔNG kèm cửa sổ console đen (anh Thai chốt 2026-12-07).

Bat gọi:  start "" pythonw "%~dp0chay_gui.pyw" "<đường dẫn tool .py>" [tham số...]
- pythonw không có console ⇒ sys.stdout / sys.stderr = None ⇒ trỏ vào file log (print / reconfigure của tool không lỗi).
- Tool lỗi lúc chạy ⇒ hộp thông báo lỗi + đường dẫn log (không có console để xem traceback).
Log: %TEMP%\\kho_truyen_gui.log
"""
import os
import runpy
import sys
import tempfile
import traceback

LOG = os.path.join(tempfile.gettempdir(), 'kho_truyen_gui.log')


def _show_error(title, text):
    try:
        import tkinter as tk
        from tkinter import messagebox
        r = tk.Tk()
        r.withdraw()
        messagebox.showerror(title, text, parent=r)
        r.destroy()
    except Exception:
        pass


def main():
    if len(sys.argv) < 2:
        _show_error('chay_gui.pyw', 'Thiếu đường dẫn tool cần chạy.')
        return
    script = os.path.abspath(sys.argv[1])
    sys.argv = [script] + sys.argv[2:]
    log = open(LOG, 'a', encoding='utf-8', buffering=1)
    if sys.stdout is None:
        sys.stdout = log
    if sys.stderr is None:
        sys.stderr = log
    sys.path.insert(0, os.path.dirname(script))
    name = os.path.basename(script)
    try:
        runpy.run_path(script, run_name='__main__')
    except SystemExit as e:
        if e.code not in (None, 0):
            _show_error(f'Lỗi chạy {name}', f'Tool thoát với mã lỗi {e.code}.\n\nLog: {LOG}')
    except Exception:
        tb = traceback.format_exc()
        log.write(tb)
        _show_error(f'Lỗi chạy {name}', tb[-1500:] + f'\n\nLog: {LOG}')


main()
