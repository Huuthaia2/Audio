# -*- coding: utf-8 -*-
"""
ĐÃ TẮT 2026-12-25 (anh Thai: bỏ A10 quét truyện, quét tay trên PC) — server không gọi file này nữa, chỉ còn chạy tay.
Điện thoại (A10) tải truyện mới — không cần PC.

Nguồn: truyencogiaothao (truyện mới + nối chương mới) và fsnovel (truyện mới, dịch Google cổng web).
KHÔNG có alicesw / 18mh: từ 2026-12-25 hai trang này đòi trình duyệt thật (vé đọc / trang kiểm tra), tool không lấy được.

Cách làm (A10 ít RAM, không checkout Truyện/ vào git):
  - tiến trình riêng, 1 luồng, nghỉ DELAY giây giữa 2 lần hỏi trang nguồn; bị chặn (403/429/503) ⇒ dừng nguồn đó tới hôm sau
  - hàm đọc trang / lọc / chia thể loại DÙNG LẠI của tool PC: lấy bản mới nhất từ GitHub vào ~/kho/truyen_tool
  - truyện tải xong ⇒ ghép thẳng lên bản origin/main MỚI NHẤT bằng git cấp thấp (index tạm) rồi push ⇒ không bao giờ xung đột
  - chỉ ghi: file truyện, stories.json, Truyện/a10.json (sổ truyện A10 thêm). KHÔNG đụng index.json / meta của PC;
    sync_nguon_khac.py + update_index.py trên PC đọc a10.json ⇒ không xoá truyện A10 thêm
  - kho_update.py thấy commit mới ⇒ tự chép truyện vào ~/kho/web

    python kho_truyen.py chay [--nguon giaothao,fsnovel] [--phut 60] [--toi-da N] [--thu]    (--thu = không push)
"""
import argparse
import ast
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time

#region Fields
SERVER = os.path.dirname(os.path.abspath(__file__))
K = os.path.dirname(SERVER)
WEB = os.environ.get('KHO_WEB_DIR') or os.path.join(K, 'web')
LIB = os.path.join(K, 'truyen_tool')
STATE = os.path.join(K, '.kho_truyen.json')      # {day, tries, last, seen: {nguồn: {khoá: dấu}}}
LOCK = os.path.join(K, '.kho_truyen.lock')
LOG = os.path.join(SERVER, 'truyen.log')
HOUR = 5                                          # sau lượt quét Media 3h
LIMIT = 60                                        # phút / nguồn
DELAY = 1.5
PAGES = 15                                        # trang danh sách tối đa mỗi ngày
BATCH = 20                                        # đẩy lên GitHub mỗi chừng này truyện
A10 = 'Truyện/a10.json'
GT_DIR = 'Truyện/2-truyencogiaothao'
GT_SUM = 'Truyện/3-Tóm tắt/2-truyencogiaothao'
FS_DIR = 'Truyện/6-fsnovel'
FS = 'https://fsnovel.com/'
TOOLS = ['_Tool/1-Tải truyện/leech_truyencogiaothao.py', '_Tool/1-Tải truyện/update_truyencogiaothao.py',
         '_Tool/1-Tải truyện/update_fsnovel.py', '_Tool/2-Cập nhật web/auto_sort_giaothao.py',
         '_Tool/2-Cập nhật web/sync_nguon_khac.py', '_Tool/2-Cập nhật web/update_index.py']
HAN = re.compile(r'[一-鿿]')
# Tên / thẻ gốc chữ Hán về trẻ vị thành niên, học đường ⇒ bỏ (thêm vào bộ lọc MINOR tiếng Việt của PC)
MINOR_HAN = re.compile(r'蘿莉|萝莉|幼|正太|小學|小学|國中|国中|初中|高中|中學|中学|學生|学生|校花|校園|校园|少女|童')


class Blocked(Exception):
    pass


#endregion


#region Public
def start(args=()):
    """Bật tiến trình tải riêng (không dính server: server tự bật lại lúc cập nhật code vẫn không mất lượt tải)."""
    if not _phone():
        return {'ok': False, 'err': 'Chỉ server điện thoại — PC tải truyện bằng tai_tu_dong.py.'}
    if running():
        return {'ok': True, 'run': True}
    with open(LOG, 'a') as f:
        subprocess.Popen([sys.executable, os.path.abspath(__file__), 'chay', *args], cwd=SERVER, stdout=f,
                         stderr=subprocess.STDOUT, env=dict(os.environ, PYTHONIOENCODING='utf-8'), start_new_session=True)
    return {'ok': True, 'run': True}


def running():
    import fcntl
    with open(LOCK, 'w') as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
        except OSError:
            return True


def status():
    if not _phone():
        return {'ok': False, 'err': 'Chỉ server điện thoại.'}
    s = _load()
    try:
        with open(LOG, encoding='utf-8', errors='replace') as f:
            tail = f.read()[-3000:].splitlines()[-15:]
    except OSError:
        tail = []
    return {'ok': True, 'run': running(), 'hour': HOUR, 'day': s.get('day', ''), 'last': s.get('last'), 'log': tail}


def start_loop():
    if _phone():
        threading.Thread(target=_loop, daemon=True).start()
#endregion


#region Private
def _phone():
    import media_proxy
    return media_proxy.is_phone_repo()


def _loop():
    import media_proxy
    while True:
        time.sleep(120)
        try:
            today = time.strftime('%Y-%m-%d')
            s = _load()
            if time.localtime().tm_hour < HOUR or s.get('day') == today or media_proxy._add['run'] or running():
                continue
            tries = s.get('tries') or {}
            n = tries.get(today, 0)
            if n >= 3:      # chết giữa chừng 3 lần trong ngày ⇒ thôi, mai làm tiếp
                continue
            _save(tries={today: n + 1})
            start()
        except Exception as e:
            print('[tải truyện] lỗi hẹn giờ:', e, flush=True)


def log(s):
    print(time.strftime('%H:%M:%S ') + s, flush=True)


def _load():
    try:
        with open(STATE, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(**kw):
    s = _load()
    s.update(kw)
    with open(STATE + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(s, f, ensure_ascii=False)
    os.replace(STATE + '.tmp', STATE)


def git(*a, data=None, env=None, timeout=600):
    import media_proxy
    r = subprocess.run(['git', '-C', media_proxy._repo(), '-c', 'core.quotepath=false', '-c', 'user.name=Huuthaia2',
                        '-c', 'user.email=Huuthaia2@users.noreply.github.com', *a],
                       input=data, capture_output=True, timeout=timeout, env={**os.environ, **(env or {})})
    if r.returncode:
        raise RuntimeError(f'git {a[0]}: ' + r.stderr.decode('utf-8', 'replace').strip()[-300:])
    return r.stdout


def show(path, ref='origin/main'):
    """Nội dung 1 file của bản ref. KHÔNG dùng `git show`: repo blob:none ⇒ git tự tải ngầm từng file, có lúc treo mãi
    (2026-12-25). File đã có trong ~/kho/web và đúng mã blob ⇒ đọc luôn; không thì tải raw, kiểm mã blob."""
    import requests
    import kho_update as U
    oid = tree(path, ref).get(path)
    if not oid:
        raise FileNotFoundError(path)
    fp = os.path.join(WEB, *path.split('/'))
    if os.path.exists(fp):
        with open(fp, 'rb') as f:
            data = f.read()
        if U._blob_sha(data) == oid:
            return data
    commit, err = git('rev-parse', ref).decode().strip(), ''
    for n in range(4):
        try:
            r = requests.get(f'https://raw.githubusercontent.com/{U.REPOS["audio"]}/{commit}/' + U.quote(path), timeout=60)
            if r.status_code == 200 and U._blob_sha(r.content) == oid:
                return r.content
            err = f'HTTP {r.status_code}'
        except requests.RequestException as e:
            err = str(e)[:100]
        time.sleep(3 * (n + 1))
    raise RuntimeError(f'tải {path} lỗi: {err}')


def show_json(path, ref='origin/main'):
    try:
        return json.loads(show(path, ref))
    except FileNotFoundError:
        return {}


def tree(path, ref='origin/main'):
    """{đường dẫn: mã blob}"""
    out = {}
    for e in git('ls-tree', '-r', '-z', ref, '--', path).split(b'\0'):
        if e:
            meta, p = e.decode('utf-8', 'surrogateescape').split('\t', 1)
            out[p] = meta.split()[2]
    return out


class GitLock:
    """Cùng khoá file với media_proxy.git_sync ⇒ hai tiến trình không fetch / push chồng nhau."""
    def __enter__(self):
        import fcntl
        import media_proxy
        self.f = open(os.path.join(media_proxy._repo(), '.git', 'kho_sync.lock'), 'w')
        fcntl.flock(self.f, fcntl.LOCK_EX)
        git('fetch', '-q', '--depth', '1', 'origin', 'main')

    def __exit__(self, *_):
        self.f.close()


def load_tools():
    os.makedirs(LIB, exist_ok=True)
    for p in TOOLS:
        with open(os.path.join(LIB, os.path.basename(p)), 'wb') as f:
            f.write(show(p))
    sys.path.insert(0, LIB)


def throttle(sess):
    """Mọi request của phiên: nghỉ DELAY giây trước khi hỏi; trang chặn ⇒ Blocked (không cố, không đổi IP)."""
    raw = sess.request
    last = [0.0]

    def request(method, url, **kw):
        wait = last[0] + DELAY - time.time()
        if wait > 0:
            time.sleep(wait)
        kw['timeout'] = 30
        try:
            r = raw(method, url, **kw)
        finally:
            last[0] = time.time()
        if r.status_code in (403, 429, 503):
            raise Blocked(f'HTTP {r.status_code} {url[:80]}')
        return r
    sess.request = request


def is_minor(S, *texts):
    s = ' | '.join(t for t in texts if t)
    return bool(S.MINOR.search(s) or MINOR_HAN.search(s))


def up1(s):
    return re.sub(r'^(\W*)(\w)', lambda m: m.group(1) + m.group(2).upper(), s or '', count=1)


def publish(items, msg):
    """items: [{put: {đường dẫn: bytes}, move: {cũ: mới}, del: [..], new: đường dẫn phải CHƯA có, story, old_uid, src, key, note}]
    ⇒ số truyện đã đẩy. Ghép lên origin/main mới nhất; PC đẩy chen vào ⇒ ghép lại từ đầu."""
    import media_proxy
    auth = media_proxy._push_auth()
    if not auth:
        raise RuntimeError('tunnel_secret.json chưa có token GitHub ⇒ không đẩy được')
    env = {'GIT_INDEX_FILE': os.path.join(K, '.truyen_index')}
    for lan in range(4):
        with GitLock():
            base = git('rev-parse', 'origin/main').decode().strip()
            have = {**tree(GT_DIR, base), **tree(GT_SUM, base), **tree(FS_DIR, base)}
            web, book = json.loads(show('stories.json', base)), show_json(A10, base)
            tid = {t: i for i, t in enumerate(web['tags'])}
            pos = {s['uid']: i for i, s in enumerate(web['stories'])}
            info, n = [], 0
            for it in items:
                if it['story']['uid'] in pos or any(d not in have for d in it.get('del', [])):
                    continue        # PC vừa thêm / vừa đổi đúng truyện này ⇒ giữ bản PC
                for p, data in it['put'].items():
                    oid = git('hash-object', '-w', '--stdin', data=data).decode().strip()
                    info.append(f'100644 {oid}\t{p}')
                for a, b in it.get('move', {}).items():
                    if a in have:
                        info += [f'100644 {have[a]}\t{b}', f'0 {"0" * 40}\t{a}']
                        it['story']['has_sum'] = True
                info += [f'0 {"0" * 40}\t{d}' for d in it.get('del', [])]
                st = dict(it['story'])
                for t in st['tags']:
                    if t not in tid:
                        tid[t] = len(web['tags'])
                        web['tags'].append(t)
                st['tags'] = [tid[t] for t in st['tags']]
                old = pos.pop(it.get('old_uid'), None)
                if old is None:
                    pos[st['uid']] = len(web['stories'])
                    web['stories'].append(st)
                else:               # nối chương: thay tại chỗ, giữ điểm đánh giá
                    st = {**{k: v for k, v in web['stories'][old].items() if k in ('r', 'rc')}, **st}
                    web['stories'][old] = st
                    pos[st['uid']] = old
                book.setdefault(it['src'], {})[it['key']] = it['note']
                n += 1
            if not n:
                return 0
            for p, obj in (('stories.json', web), (A10, book)):
                data = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
                info.append(f'100644 {git("hash-object", "-w", "--stdin", data=data).decode().strip()}\t{p}')
            del web, pos
            git('read-tree', base, env=env)
            git('update-index', '-z', '--index-info', data=('\0'.join(info) + '\0').encode('utf-8', 'surrogateescape'), env=env)
            new = git('commit-tree', git('write-tree', '--missing-ok', env=env).decode().strip(), '-p', base, '-m', msg).decode().strip()
            changed = git('diff', '--name-status', '--no-renames', base, new).decode('utf-8', 'replace').splitlines()
            dels = [c for c in changed if c.startswith('D')]
            if len(changed) > 4 * n + 2 or len(dels) > 2 * n:   # chốt an toàn: commit chỉ được đụng đúng số file của mình
                raise RuntimeError(f'commit bất thường ({len(changed)} file, xoá {len(dels)}) ⇒ không đẩy')
            try:
                git(*auth, 'push', '-q', 'origin', f'{new}:refs/heads/main')
                git('update-ref', 'refs/remotes/origin/main', new)
                log(f'[OK] Đã đẩy {n} truyện lên GitHub ({new[:9]})')
                return n
            except RuntimeError as e:
                log(f'[!] Đẩy lần {lan + 1} chưa được: {str(e)[-160:]}')
        time.sleep(5)
    raise RuntimeError('không đẩy được lên GitHub sau 4 lần')


class Run:
    """1 lượt tải của 1 nguồn: gom truyện, đủ BATCH thì đẩy; chỉ nhớ "đã xem" sau khi đẩy xong."""
    def __init__(self, src, a):
        self.src, self.a = src, a
        self.end = time.time() + a.phut * 60
        self.seen = _load().get('seen', {}).get(src, {})
        self.items, self.wait, self.pushed, self.got = [], {}, 0, 0

    def over(self):
        return time.time() > self.end or (self.a.toi_da and self.got >= self.a.toi_da)

    def skip(self, key, mark):
        self.seen[key] = mark

    def add(self, item, key, mark):
        self.items.append(item)
        self.wait[key] = mark
        self.got += 1
        if len(self.items) >= BATCH:
            self.flush()

    def flush(self):
        if self.items and self.a.thu:
            for it in self.items:
                log(f"    (thử) {it['story']['uid']} | {it['story']['title']} | {it['story']['ch']} chương | "
                    f"{it['story']['size']} byte | {', '.join(it['story']['tags'])}")
        elif self.items:
            self.pushed += publish(self.items, f'Truyện mới từ A10: {self.src} {len(self.items)} truyện')
            self.seen.update(self.wait)
        self.items, self.wait = [], {}
        if not self.a.thu:
            s = _load().get('seen', {})
            s[self.src] = self.seen
            _save(seen=s)
#endregion


#region Truyencogiaothao
def _gt_store(U):
    """⇒ (kho {slug: (số chương, đường dẫn repo)}, known) như scan_kho của PC, đọc từ cây git."""
    kho, known = {}, set()
    for p in tree(GT_DIR):
        rel = p[len(GT_DIR) + 1:]
        f = rel.rsplit('/', 1)[-1]
        name = f[1:] if f.startswith('_') else f
        if '-=-' in name:
            known.add(name.split('-=-')[0])
            continue
        m = U.FILE_RE.match(name)
        if not m:
            continue
        slug, n = m.group(1), int(m.group(2))
        known.add(slug)
        if f.startswith('_') or rel.startswith('z') or '/' not in rel:
            continue
        if slug not in kho or n > kho[slug][0]:
            kho[slug] = (n, p)
    return kho, known


def _gt_folder(C, info, folders):
    """Thể loại = đúng bảng của auto_sort_giaothao.py (tag + tên + slug); không khớp ⇒ 26."""
    tags = [t.lower() for t in info['tags'] + info['genres'] + [info['title']]]
    slug = info['slug'].replace('-', ' ')
    for fid, kws in C.CATEGORY_MAP:
        if fid in folders and any(kw in t for t in tags + [slug] for kw in kws):
            return folders[fid]
    return folders[26]


def giaothao(run):
    import leech_truyencogiaothao as L
    import update_truyencogiaothao as U
    import auto_sort_giaothao as C
    import sync_nguon_khac as S
    throttle(L.session)
    kho, known = _gt_store(U)
    folders = {}
    for p in tree(GT_DIR):
        m = re.match(r'(\d+)-[^/]+$', p[len(GT_DIR) + 1:].split('/')[0])
        if m and p.count('/') == 3:
            folders[int(m.group(1))] = p.split('/')[2]
    meta = show_json('_Tool/1-Tải truyện/giaothao_meta.json')
    book = show_json(A10).get('giaothao', {})
    titles = {L.normalize_simple(s['title']) for s in json.loads(show('stories.json'))['stories']
              if s['uid'].startswith(('truyencogiaothao/', 'Text Mp3/', 'doctruyen14/'))}
    log(f'[giaothao] kho có {len(kho)} truyện, {len(known)} đã biết')

    def text_of(chaps, start):
        out = []
        log(f'    tải {len(chaps)} chương từ {start}: {chaps[0]["url"][:90]}')
        for i, c in enumerate(chaps, start):
            t = None
            for _ in range(2):
                r = L.session.get(c['url'])
                if r.status_code == 200:
                    t = _gt_text(r.text)
                if t:
                    break
            if not t:
                return None
            out.append(f"\n\n{'=' * 20} {c['title']} {'=' * 20}\n\n{t}\n\n")
        return ''.join(out)

    page, idle = 1, 0
    while page <= PAGES and not run.over():
        entries, _ = U.fetch_list_page(page)
        if not entries:
            break
        todo = []
        for e in entries:
            s, last = e['slug'], e['last']
            if run.seen.get(s) == last or book.get(s, {}).get('last') == last or meta.get(s, {}).get('last') == last:
                continue
            if s not in kho and (s in known or s in meta):   # PC đã biết mà bỏ qua / tải lỗi ⇒ để PC lo
                continue
            todo.append(e)
        log(f'[giaothao] trang {page}: {len(entries)} truyện, {len(todo)} cần xem')
        idle = 0 if todo else idle + 1
        if idle >= 2:
            break
        for e in todo:
            if run.over():
                break
            slug, last = e['slug'], e['last']
            if is_minor(S, e['title']):
                run.skip(slug, last)
                continue
            info = L.fetch_story(e['url'])
            if info['guessed']:
                continue
            if is_minor(S, info['title'], *info['tags'], *info['genres']):
                run.skip(slug, last)
                continue
            chs = info['chapters']
            note = {'last': last, 'updated': info['updated'] or e['date'], 'tags': info['tags'], 'was': []}
            item = {'src': 'giaothao', 'key': slug, 'note': note}
            if slug in kho:
                n, path = kho[slug]
                if len(chs) <= n:
                    run.skip(slug, last)
                    continue
                old = show(path).decode('utf-8', 'replace').replace('\r\n', '\n')
                marks = U.MARK_RE.findall(old)
                if len(marks) != n or U.norm(marks[-1]) != U.norm(chs[n - 1]['title']):
                    log(f'    {slug}: chương trên web lệch file đang có ⇒ bỏ qua')
                    run.skip(slug, last)
                    continue
                add = text_of(chs[n:], n + 1)
                if add is None:
                    continue
                folder, old_f = path.split('/')[2], path.rsplit('/', 1)[-1]
                body = old + add
                was = book.get(slug, {}).get('was') or meta.get(slug, {}).get('was') or []
                note['was'] = list(dict.fromkeys(was + [old_f]))
                item['old_uid'] = f'truyencogiaothao/{folder}/{old_f}'
            else:
                if L.normalize_simple(info['title']) in titles:
                    run.skip(slug, last)
                    continue
                add = text_of(chs, 1)
                if add is None:
                    continue
                folder = _gt_folder(C, info, folders)
                body = f"{'=' * 30}\n TITLE: {info['title']}\n{'=' * 30}\n\n" + add
            if S.MINOR_BODY.search(body):
                log(f'    bỏ (nội dung có nhân vật dưới 18): {slug}')
                run.skip(slug, last)
                continue
            f = f'{slug}-{len(chs):04d}.txt'
            new = f'{GT_DIR}/{folder}/{f}'
            data = body.encode('utf-8')
            item['put'] = {new: data}
            if slug in kho and kho[slug][1] != new:
                item['del'] = [kho[slug][1]]
                item['move'] = {f'{GT_SUM}/{folder}/{old_f}': f'{GT_SUM}/{folder}/{f}'}
            st = {'uid': f'truyencogiaothao/{folder}/{f}', 'file': f, 'category': re.sub(r'^\d+-', '', folder),
                  'title': up1(info['title']), 'size': len(data), 'has_sum': False, 'tags': info['tags'], 'ch': len(chs)}
            if note['updated']:
                st['t'] = note['updated']
            if note['was']:
                st['was'] = [f'truyencogiaothao/{folder}/{w}' for w in note['was'] if w != f]
            item['story'] = st
            log(f"    {'nối chương' if slug in kho else 'mới'}: {info['title'][:60]} ({len(chs)} chương)")
            run.add(item, slug, last)
        page += 1


def _gt_text(html):
    """Nội dung chương — giống download_chapter_worker của leech_truyencogiaothao.py (hàm đó nuốt lỗi bị chặn)."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, 'html.parser')
    for sel in ('.text-left', '.reading-content', '.entry-content'):
        box = soup.select_one(sel)
        if box and box.get_text(strip=True):
            for x in box(['script', 'style', 'iframe', 'header', 'footer']):
                x.decompose()
            return box.get_text(separator='\n').strip()
    return ''
#endregion


#region Fsnovel
def _fs_tables():
    """Bảng thể loại / thẻ của update_fsnovel.py (không import được trên A10: file đó cần tool dịch của PC)."""
    out = {}
    with open(os.path.join(LIB, 'update_fsnovel.py'), encoding='utf-8') as f:
        for n in ast.parse(f.read()).body:
            if isinstance(n, ast.Assign) and n.targets[0].id in ('CAT_RULES', 'TAG_VI'):
                out[n.targets[0].id] = ast.literal_eval(n.value)
    return out['CAT_RULES'], out['TAG_VI']


def _fs_cat(rules, title, cats):
    """= pick_cat của update_fsnovel.py"""
    if any('gay' in c.lower() or '同志' in c or '同性' in c for c in cats):
        return 'dong-tinh'
    if any(c in ('教師學生', '教师学生') for c in cats):
        return 'hoc-sinh-thay-co'
    for d, rx in rules:
        if re.search(rx, title):
            return d
    return 'phu-nu-truong-thanh' if any(c in ('人妻小說', '人妻小说') for c in cats) else 'khac'


def _dich(gweb, paras):
    out = gweb.translate(paras, 'zh-CN')
    if any(p.strip() and not v.strip() for p, v in zip(paras, out)) or len(HAN.findall(''.join(out))) > 20:
        raise ValueError('bản dịch sót câu')
    return out


def fsnovel(run):
    import requests
    from bs4 import BeautifulSoup
    import gweb
    import sync_nguon_khac as S
    import update_index as X
    rules, tag_vi = _fs_tables()
    sess = requests.Session()
    sess.headers['User-Agent'] = 'Mozilla/5.0 (Linux; Android 11) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36'
    throttle(sess)
    have = set(json.loads(show(FS_DIR + '/index.json'))) | set(show_json(A10).get('fsnovel', {}))
    have |= set(show_json(FS_DIR + '/removed.json').get('removed', {}))
    log(f'[fsnovel] đã có {len(have)} truyện')
    page, idle, bad = 1, 0, 0
    while page <= PAGES and not run.over():
        r = sess.get(FS if page == 1 else f'{FS}page/{page}/')
        r.raise_for_status()
        r.encoding = 'utf-8'
        links = {}
        for a in BeautifulSoup(r.text, 'html.parser').select(
                'p.entry-title a, .td-module-title a, article.story:not(.compact-story) h2 a'):
            u = a.get('href') or ''
            if u:
                links.setdefault(u if u.startswith('http') else FS.rstrip('/') + u, a.get_text(strip=True))
        if not links:
            raise RuntimeError('không đọc được trang danh sách (trang đổi giao diện?)')
        todo = []
        for u, t in links.items():
            nid = hashlib.sha1(u.encode()).hexdigest()[:10]
            if nid not in have and nid not in run.seen:
                todo.append((nid, u, t))
        log(f'[fsnovel] trang {page}: {len(links)} truyện, {len(todo)} cần xem')
        idle = 0 if todo else idle + 1
        if idle >= 2:
            break
        for nid, u, t in todo:
            if run.over():
                break
            if _fs_cat(rules, t, []) == 'hoc-sinh-thay-co' or is_minor(S, t):
                run.skip(nid, 1)
                continue
            r = sess.get(u)
            if r.status_code != 200:
                continue
            r.encoding = 'utf-8'
            soup = BeautifulSoup(r.text, 'html.parser')
            art, box = soup.select_one('article[data-post-title]'), soup.select_one('.td-post-content, .entry-content, .post-content, .prose')
            title = (art and art['data-post-title']) or t
            cats = [x.get_text(strip=True) for x in soup.select('.article-categories a, .td-post-category')]
            cat = _fs_cat(rules, title, cats)
            if cat in ('dong-tinh', 'hoc-sinh-thay-co') or is_minor(S, title, *cats):
                run.skip(nid, 1)
                continue
            for x in box.select("script, style, .gg, iframe, [class*='ad'], .sharedaddy") if box else []:
                x.decompose()
            paras = [p.get_text(strip=True) for p in box.find_all('p')] if box else []
            paras = [p for p in paras if p] or ([ln.strip() for ln in box.get_text('\n').splitlines() if ln.strip()] if box else [])
            if not paras:
                bad += 1
                if bad >= 5:
                    raise RuntimeError('5 truyện liền không đọc được nội dung (trang đổi giao diện / chặn?)')
                continue
            bad = 0
            if S.MINOR_BODY.search('\n'.join(paras)):
                run.skip(nid, 1)
                continue
            try:
                vi = _dich(gweb, [title])[0]
                body = S.body_for_web('\n\n'.join(_dich(gweb, paras)))
            except Exception as e:
                log(f'    dịch lỗi, mai thử lại: {title[:30]} ({str(e)[:80]})')
                continue
            tags = [S.FS_CAT.get(cat, cat)] + [tag_vi[c] for c in cats if c in tag_vi]
            tags = list(dict.fromkeys(tags))
            if is_minor(S, vi, *tags) or S.MINOR_BODY.search(body):
                run.skip(nid, 1)
                continue
            m = re.search(r'(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})', (soup.select_one('.article-meta') or soup).get_text(' '))
            day = f'{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}' if m else time.strftime('%Y-%m-%d')
            data = body.encode('utf-8')
            vi = up1(vi)
            f = re.sub(r'[\\/:*?"<>|]+', ' ', vi).strip()[:120] + '.txt'
            ch = max(1, X.count_chapters(body))
            note = {'title': vi, 'author': '', 'tags': tags, 'ch': ch, 't': day, 'file': f'fsnovel.com/a10/{cat}/{f}',
                    'url': u, 'size': len(data)}
            log(f'    mới: {vi[:60]} ({len(data) // 1024} KB)')
            run.add({'src': 'fsnovel', 'key': nid, 'note': note,
                     'put': {f'{FS_DIR}/{nid}.txt.gz': gzip.compress(data, 9, mtime=0)},
                     'story': {'uid': f'fsnovel/{nid}.txt', 'file': f, 'category': tags[0], 'title': vi, 'size': len(data),
                               'has_sum': False, 't': day, 'tags': tags, 'ch': ch, 'su': u}}, nid, 1)
        page += 1
#endregion


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('lenh', choices=['chay'])
    ap.add_argument('--nguon', default='giaothao,fsnovel')
    ap.add_argument('--phut', type=float, default=LIMIT)
    ap.add_argument('--toi-da', type=int, default=0)
    ap.add_argument('--thu', action='store_true')
    a = ap.parse_args()
    import fcntl
    lock = open(LOCK, 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 1
    if os.path.exists(LOG) and os.path.getsize(LOG) > 1_000_000:
        os.truncate(LOG, 0)
    log(f"===== {time.strftime('%d/%m/%Y')} tải truyện: {a.nguon} =====")
    res = {}
    with GitLock():
        pass
    load_tools()
    for src in a.nguon.split(','):
        run = Run(src, a)
        err = ''
        try:
            {'giaothao': giaothao, 'fsnovel': fsnovel}[src](run)
        except Blocked as e:
            err = f'trang chặn ({e}) ⇒ nghỉ tới mai'
        except Exception as e:
            err = f'{type(e).__name__}: {e}'[:300]
        try:
            run.flush()             # lỗi giữa chừng vẫn đẩy phần đã tải xong
        except Exception as e:
            err += f' | đẩy lỗi: {type(e).__name__}: {e}'[:300]
        res[src] = {'n': run.pushed, **({'err': err} if err else {})}
        log(f'[{src}] xong: đẩy {run.pushed} truyện' + (f' — [!] {err}' if err else ''))
    if not a.thu:
        _save(day=time.strftime('%Y-%m-%d'), last={'at': time.strftime('%Y-%m-%d %H:%M'), 'src': res})
        if any(r['n'] for r in res.values()):   # cho web trên máy lấy truyện vừa đẩy ngay, khỏi chờ 30 phút
            try:
                import urllib.request
                urllib.request.urlopen('http://127.0.0.1:9999/media/upd', timeout=20).read()
            except Exception:
                pass
    log('===== hết =====')
    return 0


if __name__ == '__main__':
    sys.exit(main())
