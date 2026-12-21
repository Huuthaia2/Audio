# -*- coding: utf-8 -*-
"""Đo tốc độ tải từng nguồn video: resolve, m3u8, segment đầu (có header adapter) + thử tải THẲNG
(không header, kèm Origin) để biết nguồn nào bật được DIRECT_HLS / phát thẳng."""
import importlib.util, json, os, re, sys, time
from urllib.parse import urljoin
import requests

AUDIO = 'D:/zzz/Audio'
LINK = 'D:/zzz/Python/_media_link'
sys.path.insert(0, LINK)
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
N = int(os.environ.get('N', '2'))
only = sys.argv[1:]


def load(src):
    spec = importlib.util.spec_from_file_location('src_' + src, f'{LINK}/src_{src}.py')
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def items(src):
    d = {}
    for ln in open(f'{AUDIO}/Media/video/{src}.jsonl', encoding='utf-8'):
        try:
            it = json.loads(ln)
        except Exception:
            continue
        if it.get('id'):
            d[it['id']] = it
    v = [x for x in d.values() if x.get('media') or x.get('expire')]
    return v[-N:]


def hdr(ad, url):
    h = {'User-Agent': UA}
    if hasattr(ad, 'headers'):
        h.update(ad.headers(url) or {})
    return h


def get(url, h, limit=None, rng=None):
    h = dict(h); h.setdefault('Accept-Encoding', 'identity')
    if rng:
        h['Range'] = rng
    t0 = time.time()
    r = requests.get(url, headers=h, stream=True, timeout=(10, 30), allow_redirects=True)
    ttfb = time.time() - t0
    body = b''
    for c in r.iter_content(65536):
        body += c
        if limit and len(body) >= limit:
            break
    r.close()
    return r, body, ttfb, time.time() - t0


def direct_ok(url, rng=None):
    """Không header adapter, có Origin như trình duyệt ⇒ (status, ACAO)."""
    try:
        r, b, _, _ = get(url, {'User-Agent': UA, 'Origin': 'http://100.94.27.8:9999'}, 4096, rng or 'bytes=0-4095')
        return r.status_code, r.headers.get('Access-Control-Allow-Origin', '-'), b[:4]
    except Exception as e:
        return 'ERR ' + type(e).__name__, '-', b''


def first_uri(t):
    for ln in t.splitlines():
        ln = ln.strip()
        if ln and not ln.startswith('#'):
            return ln


def bench(src):
    ad = load(src)
    print(f'\n===== {src}  DIRECT_HLS={getattr(ad, "DIRECT_HLS", False)}', flush=True)
    for it in items(src):
        media, kind = it.get('media'), it.get('kind')
        try:
            exp = re.search(r'[?&,](?:e|end|expires?)=(\d{10,13})\b', media or '')
            exp_ok = exp and int(exp.group(1)[:10]) > time.time() + 600
            tres = 0
            if it.get('expire') and not exp_ok and hasattr(ad, 'resolve'):
                t0 = time.time(); r = ad.resolve(it); tres = time.time() - t0
                if not r or not r.get('media'):
                    print(f'  {it["id"]} resolve FAIL ({tres:.1f}s)'); continue
                media, kind = r['media'], r.get('kind') or kind
            line = f'  {it["id"]} {kind} resolve={tres:.1f}s'
            if kind == 'mp4':
                r, b, ttfb, tt = get(media, hdr(ad, media), 4 << 20, 'bytes=0-4194303')
                line += f' | mp4 {r.status_code} ttfb={ttfb:.2f}s 4MB={tt:.2f}s ({len(b)*8/tt/1e6:.1f} Mbps)'
                st, acao, _ = direct_ok(r.url)
                line += f' | thẳng: {st}'
                print(line, '\n     ', r.url[:100], flush=True); continue
            h = hdr(ad, media)
            r, b, ttfb, tt = get(media, h)
            text = b.decode('utf-8', 'replace'); murl = r.url
            line += f' | m3u8 {r.status_code} {tt:.2f}s'
            if '#EXT-X-STREAM-INF' in text:
                # biến thể cao nhất (dòng cuối) như hls.js thường leo lên
                vars_ = [l.strip() for l in text.splitlines() if l.strip() and not l.startswith('#')]
                sub = urljoin(murl, vars_[-1])
                r, b, ttfb, tt2 = get(sub, hdr(ad, sub)); text = b.decode('utf-8', 'replace'); murl = r.url
                line += f' + var {r.status_code} {tt2:.2f}s ({len(vars_)} mức)'
            br = '#EXT-X-BYTERANGE' in text
            key = re.search(r'#EXT-X-KEY:[^\n]*URI="([^"]+)"', text)
            durs = [float(x) for x in re.findall(r'#EXTINF:([\d.]+)', text)]
            seg = urljoin(murl, first_uri(text))
            r, b, ttfb, tt = get(seg, hdr(ad, seg))
            mbps = len(b) * 8 / tt / 1e6
            need = (len(b) * 8 / durs[0] / 1e6) if durs else 0
            line += f' | seg {r.status_code} {len(b)/1e6:.2f}MB ttfb={ttfb:.2f}s {tt:.2f}s = {mbps:.1f} Mbps (bitrate {need:.1f})'
            line += ' BYTERANGE' if br else ''
            st, acao, head = direct_ok(seg)
            m_st, m_acao, _ = direct_ok(media, 'bytes=0-')
            k = ''
            if key:
                k_st, k_acao, _ = direct_ok(urljoin(murl, key.group(1)), 'bytes=0-')
                k = f' key {k_st}/{k_acao}'
            line += f'\n      thẳng: m3u8 {m_st}/ACAO={m_acao} seg {st}/ACAO={acao} head={head.hex()}{k}'
            print(line, '\n     ', seg[:100], flush=True)
        except Exception as e:
            print(f'  {it.get("id")} LỖI {type(e).__name__}: {e}', flush=True)


for s in (only or ['hentaivs', 'huangguoai', 'inwporn', 'pat', 'pornavhd', 'viet69', 'x1hub']):
    try:
        bench(s)
    except Exception as e:
        print(f'===== {s} LỖI {e}')
