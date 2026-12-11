# -*- coding: utf-8 -*-
"""
Đẩy web + truyện + code server từ project trên PC sang điện thoại qua adb — KHÔNG qua git (2026-12-09).

    PC (project Audio)  ──adb──>  điện thoại ~/kho/web      (index.html, *.js, *.css, *.json, icons/, vendor/, Truyện/)
                                             ~/kho/server   (*.py của _Tool/6-Đọc truyện TTS)
                                             ~/kho/start.sh

Chỉ gửi file mới / đã đổi (so cỡ + giờ sửa với file trên điện thoại), xoá file web điện thoại có mà PC không còn.
Media KHÔNG đẩy: điện thoại vẫn đồng bộ Media qua git (ở xa PC vẫn có link mới).
Web đổi ⇒ điện thoại thấy ngay (server gửi no-cache). Code server đổi ⇒ phải bật lại kho trên điện thoại.

Dùng: python day_len_dien_thoai.py      (điện thoại cắm cáp / adb wifi, đã bật gỡ lỗi USB)
"""
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))     # _Tool/6-Đọc truyện TTS/android
TOOL = os.path.dirname(HERE)                          # _Tool/6-Đọc truyện TTS
ROOT = os.path.dirname(os.path.dirname(TOOL))         # gốc project Audio
WEB_EXT = ('.html', '.js', '.css', '.json')
WEB_DIRS = ('icons', 'vendor', 'Truyện')
K = '/data/data/com.termux/files/home/kho'
DROP = '/sdcard/Download/KhoServer'                   # chỗ trung chuyển (run-as đọc được)
_LAD = os.environ.get('LOCALAPPDATA', '')
_ADB_CANDS = [
    os.path.join(_LAD, 'Android', 'Sdk', 'platform-tools', 'adb.exe'),
    # winget install Google.PlatformTools (Thai-PC, 2026-12-12)
    os.path.join(_LAD, 'Microsoft', 'WinGet', 'Packages',
                 'Google.PlatformTools_Microsoft.Winget.Source_8wekyb3d8bbwe', 'platform-tools', 'adb.exe'),
]
ADB = next((p for p in _ADB_CANDS if os.path.exists(p)), 'adb')
# adb trong PATH (C:\Windows\adb 1.0.26 quá cũ ⇒ máy báo offline — ưu tiên bản SDK / winget)
# S21 (2026-12-12): Windows nhận cổng "ADB Interface" (WinUSB) ⇒ dùng driver thường của adb. Chế độ libusb (ADB_LIBUSB=1)
# hay rớt máy giữa chừng rồi không thấy máy nữa ⇒ tắt hẳn. adb server đang chạy ở chế độ libusb thì phải tắt đi bật lại.
os.environ['ADB_LIBUSB'] = '0'

# Chạy TRÊN ĐIỆN THOẠI bằng python của Termux (run-as com.termux ⇒ file thuộc Termux, không cần gõ gì trong Termux)
HELPER = r'''
import json, os, sys, tarfile
K = %r
def stat(rel):
    st = os.stat(os.path.join(K, rel))
    return [st.st_size, int(st.st_mtime)]
if sys.argv[1] == 'list':
    out = {}
    for d in ('web', 'server'):
        for r, ds, fs in os.walk(os.path.join(K, d)):
            ds[:] = [x for x in ds if x != '__pycache__']
            for f in fs:
                rel = os.path.relpath(os.path.join(r, f), K).replace(os.sep, '/')
                out[rel] = stat(rel)
    if os.path.exists(os.path.join(K, 'start.sh')):
        out['start.sh'] = stat('start.sh')
    sys.stdout.buffer.write(json.dumps(out).encode())
else:  # apply <tar> <dels.json>
    tar, dels = sys.argv[2], sys.argv[3]
    with tarfile.open(tar) as t:
        t.extractall(K, filter='data')
    for rel in json.load(open(dels, encoding='utf-8')):
        if rel.startswith('web/') and '..' not in rel:
            try: os.remove(os.path.join(K, rel))
            except OSError: pass
    for r, ds, fs in os.walk(os.path.join(K, 'web'), topdown=False):
        if not ds and not fs and r != os.path.join(K, 'web'):
            try: os.rmdir(r)
            except OSError: pass
    os.chmod(os.path.join(K, 'start.sh'), 0o755) if os.path.exists(os.path.join(K, 'start.sh')) else None
    print('ok')
''' % K


def say(m):
    print(m, flush=True)


def adb(*a, data=None):
    r = subprocess.run([ADB, *a], capture_output=True, input=data)
    if r.returncode:
        raise SystemExit(f'[!] adb {a[0]} lỗi: {(r.stderr or r.stdout).decode("utf-8", "replace").strip()[:300]}')
    return r.stdout


def termux(*a):
    """Chạy python Termux trên điện thoại (run-as) ⇒ stdout bytes."""
    return adb('shell', 'run-as', 'com.termux', '/data/data/com.termux/files/usr/bin/python3', *a)


def local_files():
    """{đường dẫn trên điện thoại (tính từ ~/kho): (file trên PC, cỡ, giờ sửa)}"""
    out = {}

    def add(rel, p):
        st = os.stat(p)
        out[rel] = (p, st.st_size, int(st.st_mtime))
    for n in os.listdir(ROOT):
        p = os.path.join(ROOT, n)
        if os.path.isfile(p) and n.endswith(WEB_EXT):
            add('web/' + n, p)
    for d in WEB_DIRS:
        for r, ds, fs in os.walk(os.path.join(ROOT, d)):
            for f in fs:
                p = os.path.join(r, f)
                add('web/' + os.path.relpath(p, ROOT).replace(os.sep, '/'), p)
    for n in os.listdir(TOOL):
        if n.endswith('.py'):
            add('server/' + n, os.path.join(TOOL, n))
    add('start.sh', os.path.join(HERE, 'start.sh'))
    return out


def main():
    say('=' * 60)
    say('  ĐẨY WEB + TRUYỆN + CODE SERVER SANG ĐIỆN THOẠI (adb)')
    say('=' * 60)
    devs = [ln.split('\t')[0] for ln in adb('devices').decode().splitlines()[1:] if ln.endswith('\tdevice')]
    if not devs:  # adb server cũ còn chạy chế độ libusb (không thấy máy) ⇒ bật lại server rồi hỏi lại
        adb('kill-server')
        adb('start-server')
        time.sleep(3)
        devs = [ln.split('\t')[0] for ln in adb('devices').decode().splitlines()[1:] if ln.endswith('\tdevice')]
    if not devs:
        raise SystemExit('[!] Không thấy điện thoại — cắm cáp, bật gỡ lỗi USB, bấm "Cho phép" trên máy.')
    with tempfile.TemporaryDirectory() as tmp:
        hp = os.path.join(tmp, 'kho_sync.py')
        with open(hp, 'w', encoding='utf-8', newline='\n') as f:
            f.write(HELPER)
        adb('push', hp, DROP + '/_sync.py')
        say('Đọc danh sách file trên điện thoại...')
        remote = json.loads(termux(DROP + '/_sync.py', 'list') or b'{}')
        mine = local_files()
        send = [rel for rel, (_, size, mt) in mine.items() if remote.get(rel) != [size, mt]]
        dels = [rel for rel in remote if rel.startswith('web/') and rel not in mine]
        total = sum(mine[r][1] for r in send)
        say(f'PC: {len(mine)} file. Gửi {len(send)} file ({total / 1e6:.1f} MB), xoá {len(dels)} file trên điện thoại.')
        if not send and not dels:
            say('Điện thoại đã giống PC, không cần đẩy.')
            return 0
        t0 = time.time()
        tp = os.path.join(tmp, 'kho_sync.tar')
        with tarfile.open(tp, 'w', format=tarfile.PAX_FORMAT) as t:  # không nén: truyện đa số đã là .gz
            for rel in send:
                t.add(mine[rel][0], arcname=rel, recursive=False)
        dp = os.path.join(tmp, 'dels.json')
        with open(dp, 'w', encoding='utf-8') as f:
            json.dump(dels, f, ensure_ascii=False)
        say(f'Đóng gói xong ({time.time() - t0:.0f}s), đang chép sang điện thoại...')
        adb('push', tp, DROP + '/_sync.tar')
        adb('push', dp, DROP + '/_sync_del.json')
        say(f'Chép xong ({time.time() - t0:.0f}s), đang giải nén trên điện thoại...')
        res = termux(DROP + '/_sync.py', 'apply', DROP + '/_sync.tar', DROP + '/_sync_del.json').decode('utf-8', 'replace')
        adb('shell', 'rm', '-f', DROP + '/_sync.tar', DROP + '/_sync_del.json')
        if 'ok' not in res:
            raise SystemExit('[!] Giải nén lỗi: ' + res[-500:])
    say(f'Xong ({time.time() - t0:.0f}s).')
    srv = [r for r in send if not r.startswith('web/')]
    if srv:
        say('Code server đổi (' + ', '.join(srv) + ') ⇒ bật lại kho trên điện thoại (Ctrl+C rồi gõ kho).')
    return 0


if __name__ == '__main__':
    sys.exit(main())
