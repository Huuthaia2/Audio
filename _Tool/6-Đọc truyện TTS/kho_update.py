# -*- coding: utf-8 -*-
"""
Điện thoại TỰ cập nhật từ GitHub (2026-12-18, anh Thai chốt: nút trên web + tự kiểm định kỳ) — không cần PC / cáp.

    GitHub Audio  ──>  ~/kho/web     (index.html, *.js, *.css, *.json ở gốc repo, icons/, vendor/, Truyện/)
                       ~/kho/server  (*.py của _Tool/6-Đọc truyện TTS)
                       ~/kho/start.sh, ~/kho/canh_server.sh
                       ~/kho/repo/Media (git_sync như cũ)
    GitHub Python ──>  ~/kho/_media_link (*.py của _media_link)

Cách làm: git chỉ lấy CÂY THƯ MỤC (repo sparse, blob:none) ⇒ so 2 commit biết đúng file nào đổi ⇒ tải từng file qua
raw.githubusercontent.com (kiểm mã blob git) ⇒ ghi đè tại chỗ. KHÔNG checkout Truyện/ vào git: A10 không đủ chỗ giữ 2 bản.
Lần đầu (chưa có mốc commit) ⇒ so mã blob của mọi file trên máy với GitHub (vài phút), chỉ tải file khác, KHÔNG xoá gì.

Code server / nguồn link đổi ⇒ tự bật lại story_server (tiến trình riêng `python kho_update.py restart`), đợi server trả
lời; 90s không lên ⇒ chép lại bản cũ (~/kho/_upd_bak) rồi bật lại ⇒ code lỗi không làm chết server khi PC ở xa.
Web / truyện đổi ⇒ không cần bật lại (server gửi no-cache), tải lại trang là thấy.
start.sh đổi ⇒ có hiệu lực từ lần gõ `kho` sau (ghi bằng os.replace nên bash đang chạy không bị hỏng).
"""
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

#region Fields
SERVER = os.path.dirname(os.path.abspath(__file__))      # điện thoại: ~/kho/server
K = os.path.dirname(SERVER)                              # ~/kho
WEB = os.environ.get('KHO_WEB_DIR') or os.path.join(K, 'web')
LINK = os.environ.get('KHO_LINK_DIR') or os.path.join(K, '_media_link')
PYREPO = os.path.join(K, 'pyrepo')                       # repo Python (riêng tư): chỉ cây thư mục, không checkout
STATE = os.path.join(K, '.kho_update.json')
BAK = os.path.join(K, '_upd_bak')
LOG = os.path.join(SERVER, 'server.log')
PORT = 9999
EVERY = 30 * 60                                          # tự kiểm GitHub mỗi 30 phút
TOOL = '_Tool/6-Đọc truyện TTS/'
WEB_EXT = ('.html', '.js', '.css', '.json')
WEB_DIRS = ('icons/', 'vendor/', 'Truyện/')
REPOS = {'audio': 'Huuthaia2/Audio', 'py': 'Huuthaia2/Python'}

_lock = threading.Lock()
_st = {'run': False, 'step': '', 'res': None, 'at': 0}
#endregion

#region Public


def enabled():
    import media_proxy
    return media_proxy.is_phone_repo()


def status():
    s = _load()
    return {'run': _st['run'], 'step': _st['step'], 'res': _st['res'] or s.get('last'), 'restart': s.get('restart'),
            'audio': (s.get('audio') or '')[:9], 'py': (s.get('py') or '')[:9], 'checked': s.get('checked', 0)}


def start(full=False, why='bấm nút'):
    """Chạy nền (lần đầu so cả 3 GB truyện mất vài phút) — web hỏi /media/upd/state."""
    if not enabled():
        return {'ok': False, 'err': 'Chỉ server điện thoại mới tự cập nhật từ GitHub (PC đã có code mới nhất).'}
    import media_proxy
    with media_proxy._add_lock:  # cùng khoá với media_proxy._begin ⇒ cập nhật và quét / thêm link không bao giờ chạy chồng nhau
        if _st['run']:
            return {'ok': True, 'run': True}
        if media_proxy._add['run']:  # git_sync reset --hard ⇒ mất link vừa quét chưa kịp commit (lỗi thật 2026-12-23)
            return {'ok': False, 'err': 'Server đang quét / thêm link, chờ xong rồi cập nhật (link đang quét chưa kịp lưu lên GitHub).'}
        _st.update(run=True, step='Bắt đầu...', res=None, at=time.time())
    threading.Thread(target=_run, args=(full, why), daemon=True).start()
    return {'ok': True, 'run': True}


def start_loop():
    if enabled():
        threading.Thread(target=_loop, daemon=True).start()
#endregion

#region Private


def _say(m):
    _st['step'] = m
    print('[tự cập nhật]', m, flush=True)


def _load():
    try:
        with open(STATE, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(**kw):
    s = _load()
    s.update(kw)
    tmp = STATE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(s, f, ensure_ascii=False)
    os.replace(tmp, STATE)


def _token():
    import media_proxy
    try:
        with open(media_proxy.SECRET_FILE, encoding='utf-8') as f:
            tok = json.load(f).get('token') or ''
    except (OSError, ValueError):
        tok = ''
    return os.environ.get('KHO_GH_TOKEN') or tok


def _git(repo, *a, timeout=300):
    import media_proxy
    auth = (media_proxy._push_auth() or []) if repo == PYREPO else []
    r = subprocess.run(['git', '-C', repo, '-c', 'core.quotepath=false', *auth, *a], capture_output=True,
                       timeout=timeout)
    if r.returncode:
        raise RuntimeError(f'git {a[0]} lỗi: ' + (r.stderr or r.stdout).decode('utf-8', 'replace').strip()[:300])
    return r.stdout


def _ensure_pyrepo():
    if os.path.isdir(os.path.join(PYREPO, '.git')):
        return
    import media_proxy
    auth = media_proxy._push_auth()
    if not auth:
        raise RuntimeError('tunnel_secret.json chưa có token GitHub ⇒ không đọc được repo Python (riêng tư)')
    shutil.rmtree(PYREPO, ignore_errors=True)
    r = subprocess.run(['git', *auth, 'clone', '-q', '--depth', '1', '--filter=blob:none', '--no-checkout',
                        f'https://github.com/{REPOS["py"]}', PYREPO], capture_output=True, timeout=300)
    if r.returncode:
        raise RuntimeError('tải repo Python lỗi: ' + (r.stderr or r.stdout).decode('utf-8', 'replace').strip()[:300])


def _remote_head(repo):
    out = _git(repo, 'ls-remote', 'origin', 'refs/heads/main', timeout=60).decode()
    return out.split()[0] if out.strip() else ''


def _local(key, path):
    """Đường dẫn repo ⇒ file trên điện thoại (giống android/day_len_dien_thoai.py). Không thuộc phần cần chép ⇒ None."""
    if key == 'py':
        if path.startswith('_media_link/') and path.count('/') == 1 and path.endswith('.py'):
            return os.path.join(LINK, path[12:])
        return None
    if '/' not in path and path.endswith(WEB_EXT):
        return os.path.join(WEB, path)
    if path.startswith(WEB_DIRS):
        return os.path.join(WEB, *path.split('/'))
    if path.startswith(TOOL):
        rest = path[len(TOOL):]
        if '/' not in rest and rest.endswith('.py'):
            return os.path.join(SERVER, rest)
        if rest in ('android/start.sh', 'android/canh_server.sh'):
            return os.path.join(K, rest[8:])
    return None


def _blob_sha(data):
    return hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()


def _same(fp, oid):
    """File trên máy giống blob GitHub? (bat 11 chép bản PC xuống dòng CRLF ⇒ so cả bản đổi CRLF thành LF)"""
    try:
        with open(fp, 'rb') as f:
            data = f.read()
    except OSError:
        return False
    return _blob_sha(data) == oid or (b'\r\n' in data and _blob_sha(data.replace(b'\r\n', b'\n')) == oid)


def _changes(key, repo, base, new):
    """[(việc 'get'/'del', đường dẫn repo, oid, file trên máy)]. Không có mốc (lần đầu) ⇒ so mã blob từng file, không xoá."""
    out = []
    if base and subprocess.run(['git', '-C', repo, 'cat-file', '-e', base + '^{tree}'], capture_output=True).returncode:
        try:  # mốc cũ đã bị git dọn (repo nông) ⇒ lấy lại đúng commit đó (chỉ cây)
            _git(repo, 'fetch', '-q', '--depth', '1', '--filter=blob:none', 'origin', base)
        except RuntimeError:
            base = ''
    if base:
        if base == new:
            return out
        raw = _git(repo, 'diff', '--raw', '-z', '--no-renames', '--no-abbrev', base, new).split(b'\0')
        for i in range(0, len(raw) - 1, 2):
            meta, path = raw[i].decode().split(), raw[i + 1].decode('utf-8', 'surrogateescape')
            fp = _local(key, path)
            if not fp or meta[1].startswith('16'):  # 160000 = submodule
                continue
            out.append(('del', path, '', fp) if meta[4] == 'D' else ('get', path, meta[3], fp))
        return out
    _say(f'Lần đầu: so từng file trên máy với GitHub ({REPOS[key]}) — vài phút...')
    ents = _git(repo, 'ls-tree', '-r', '-z', new).split(b'\0')
    todo = []
    for e in ents:
        if not e:
            continue
        meta, path = e.decode('utf-8', 'surrogateescape').split('\t', 1)
        mode, typ, oid = meta.split()
        fp = _local(key, path)
        if fp and typ == 'blob':
            todo.append((path, oid, fp))
    for n, (path, oid, fp) in enumerate(todo):
        if n % 2000 == 0:
            _say(f'So file {n}/{len(todo)} ({REPOS[key]})...')
        if not _same(fp, oid):
            out.append(('get', path, oid, fp))
    return out


def _download(key, commit, items):
    """Tải song song qua raw.githubusercontent.com, kiểm mã blob ⇒ {đường dẫn repo: bytes}."""
    import requests
    hdr = {'Authorization': 'token ' + _token()} if key == 'py' else {}
    sess = requests.Session()

    def one(it):
        _, path, oid, _ = it
        url = f'https://raw.githubusercontent.com/{REPOS[key]}/{commit}/' + quote(path)
        for n in range(3):
            try:
                r = sess.get(url, headers=hdr, timeout=60)
                if r.status_code == 200 and _blob_sha(r.content) == oid:
                    return path, r.content
                err = f'HTTP {r.status_code}' if r.status_code != 200 else 'sai mã blob'
            except Exception as e:
                err = str(e)[:120]
            time.sleep(2 * (n + 1))
        raise RuntimeError(f'tải {path} lỗi: {err}')
    got = {}
    with ThreadPoolExecutor(6) as ex:
        for n, (path, data) in enumerate(ex.map(one, items), 1):
            got[path] = data
            if n % 200 == 0:
                _say(f'Tải {n}/{len(items)} file ({REPOS[key]})...')
    return got


def _write(fp, data):
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    tmp = fp + '.upd-tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
    if fp.endswith('.sh'):
        os.chmod(tmp, 0o755)
    os.replace(tmp, fp)  # file mới (inode mới) ⇒ bash / python đang đọc bản cũ không bị hỏng


def _is_code(fp):
    return fp.startswith(SERVER + os.sep) or fp.startswith(LINK + os.sep)


def _apply(changes, got):
    """Ghi + xoá; file code (server / nguồn link) cũ chép vào _upd_bak để lùi lại khi bản mới không chạy."""
    code = []
    for act, path, _, fp in changes:
        if _is_code(fp):
            code.append(fp)
            if os.path.exists(fp):
                dst = os.path.join(BAK, os.path.relpath(fp, K))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(fp, dst)
            else:
                open(os.path.join(BAK, 'new.txt'), 'a', encoding='utf-8').write(fp + '\n')  # file mới ⇒ lùi = xoá
        if act == 'get':
            _write(fp, got[path])
        elif os.path.exists(fp):
            os.remove(fp)
    return code


def _run(full, why):
    res = {'ok': False, 'why': why, 'at': time.time()}
    try:
        _say('Kéo bản mới nhất từ GitHub...')
        import media_proxy
        m = media_proxy.git_sync()  # Media: fetch + reset + đẩy link thêm trên điện thoại (như nút cũ)
        res['media'] = {k: m.get(k) for k in ('ok', 'err', 'changed', 'video', 'img', 'pushed')}
        audio_repo = media_proxy._repo()
        new_a = _git(audio_repo, 'rev-parse', 'refs/remotes/origin/main').decode().strip()
        _ensure_pyrepo()
        _git(PYREPO, 'fetch', '-q', '--depth', '1', '--filter=blob:none', 'origin', 'main')
        new_p = _git(PYREPO, 'rev-parse', 'FETCH_HEAD').decode().strip()
        s = _load()
        _save(prev={'audio': s.get('audio', ''), 'py': s.get('py', '')}, cur={'audio': new_a, 'py': new_p})
        plan = [('audio', audio_repo, '' if full else s.get('audio', ''), new_a),
                ('py', PYREPO, '' if full else s.get('py', ''), new_p)]
        shutil.rmtree(BAK, ignore_errors=True)
        os.makedirs(BAK, exist_ok=True)
        code, n_web, n_story, n_del = [], 0, 0, 0
        for key, repo, base, new in plan:
            ch = _changes(key, repo, base, new)
            gets = [c for c in ch if c[0] == 'get']
            if gets:
                _say(f'Tải {len(gets)} file mới ({REPOS[key]})...')
            got = _download(key, new, gets) if gets else {}
            code += _apply(ch, got)
            for act, path, _, fp in ch:
                n_del += act == 'del'
                if fp.startswith(WEB + os.sep):
                    if path.startswith('Truyện/'):
                        n_story += 1
                    else:
                        n_web += 1
            _save(**{key: new})  # xong repo nào ghi mốc repo đó (lỗi giữa chừng ⇒ lần sau làm lại phần còn thiếu)
        res.update(ok=True, web=n_web, story=n_story, dels=n_del, audio=new_a[:9], py=new_p[:9],
                   code=[os.path.relpath(f, K).replace(os.sep, '/') for f in code], restart=bool(code))
        _say(f'Xong: {n_web} file web, {n_story} file truyện, {len(code)} file code, xoá {n_del}.')
    except Exception as e:
        res['err'] = str(e)[:400]
        _say('Lỗi: ' + res['err'])
    _save(last=res, checked=time.time())
    _st.update(res=res, run=False)
    if res.get('restart'):
        _save(restart={'run': True, 'at': time.time()})
        subprocess.Popen([sys.executable, os.path.abspath(__file__), 'restart'], cwd=SERVER, env=dict(os.environ),
                         stdout=open(LOG, 'a'), stderr=subprocess.STDOUT, start_new_session=True)


def _loop():
    time.sleep(120)  # cho server nạp xong danh mục
    while True:
        try:
            import media_proxy
            s = _load()
            if not _st['run'] and not media_proxy._add['run'] and time.time() - s.get('checked', 0) >= EVERY - 60:
                a = _remote_head(media_proxy._repo())
                p = _remote_head(PYREPO) if os.path.isdir(os.path.join(PYREPO, '.git')) else ''
                bad = s.get('bad') or {}
                if (a != s.get('audio') or not p or p != s.get('py')) and (a, p) != (bad.get('audio'), bad.get('py')):
                    start(why='tự kiểm 30 phút')  # bản vừa bị lùi (code lỗi) thì chờ commit mới, bấm nút vẫn chạy
                else:
                    _save(checked=time.time())
        except Exception as e:
            print('[tự cập nhật] kiểm GitHub lỗi:', e, flush=True)
        time.sleep(EVERY)
#endregion

#region Restart (tiến trình riêng: python kho_update.py restart)


def _pids():
    out = []
    for d in os.listdir('/proc'):
        if d.isdigit() and int(d) != os.getpid():
            try:
                with open(f'/proc/{d}/cmdline', 'rb') as f:
                    if b'story_server.py' in f.read():
                        out.append(int(d))
            except OSError:
                pass
    return out


def _alive():
    import urllib.request
    import urllib.error
    try:
        urllib.request.urlopen(f'http://127.0.0.1:{PORT}/media/upd/state', timeout=5).read()
        return True
    except urllib.error.HTTPError:
        return True  # bản cũ (lùi lại) không có đường này ⇒ 404 vẫn là server sống
    except Exception:
        return False


def _boot():
    for p in _pids():
        try:
            os.kill(p, signal.SIGTERM)
        except OSError:
            pass
    for _ in range(20):
        if not _pids():
            break
        time.sleep(0.5)
    for p in _pids():
        try:
            os.kill(p, signal.SIGKILL)
        except OSError:
            pass
    proc = subprocess.Popen([sys.executable, 'story_server.py'], cwd=SERVER, env=dict(os.environ),
                            stdout=open(LOG, 'a'), stderr=subprocess.STDOUT, start_new_session=True)
    t0 = time.time()
    while time.time() - t0 < 90:
        time.sleep(2)
        if proc.poll() is not None:
            return False
        if _alive():
            return True
    return False


def _rollback():
    for r, _, fs in os.walk(BAK):
        for f in fs:
            src = os.path.join(r, f)
            if os.path.relpath(src, BAK) == 'new.txt':
                for fp in open(src, encoding='utf-8').read().split('\n'):
                    if fp and os.path.exists(fp):
                        os.remove(fp)
                continue
            shutil.copy2(src, os.path.join(K, os.path.relpath(src, BAK)))


def restart_main():
    time.sleep(1.5)  # cho trả xong trạng thái cho web
    print(f"[tự cập nhật] {time.strftime('%H:%M:%S')} bật lại server (code mới)", flush=True)
    if _boot():
        _save(restart={'run': False, 'ok': True, 'at': time.time()})
        print('[tự cập nhật] server mới chạy OK', flush=True)
        return
    print('[tự cập nhật] server mới KHÔNG lên ⇒ lùi về code cũ', flush=True)
    _rollback()
    s = _load()
    prev = s.get('prev') or {}
    _save(audio=prev.get('audio', ''), py=prev.get('py', ''), bad=s.get('cur') or {})  # lần sau tải lại từ mốc cũ
    ok = _boot()
    _save(restart={'run': False, 'ok': False, 'rolled_back': True, 'back_ok': ok, 'at': time.time()})
    print('[tự cập nhật] đã lùi về code cũ' + (', server chạy lại OK' if ok else ' NHƯNG server vẫn không lên'), flush=True)
#endregion


if __name__ == '__main__':
    if sys.argv[1:2] == ['restart']:
        restart_main()
