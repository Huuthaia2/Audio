# -*- coding: utf-8 -*-
"""Đo đường thật: máy xem ⇒ A10 (Tailscale) ⇒ CDN. resolve qua /media/resolve, m3u8 + segment qua /m."""
import json, os, re, sys, time
from urllib.parse import urljoin, quote
import requests

A10 = os.environ.get('A10', 'http://100.94.27.8:9999')
AUDIO = 'D:/zzz/Audio'
N = int(os.environ.get('N', '2'))


def items(src):
    d = {}
    for ln in open(f'{AUDIO}/Media/video/{src}.jsonl', encoding='utf-8'):
        try:
            it = json.loads(ln)
        except Exception:
            continue
        if it.get('id'):
            d[it['id']] = it
    return list(d.values())[-N:]


def get(url, limit=None, rng=None):
    h = {'Range': rng} if rng else {}
    t0 = time.time()
    r = requests.get(url, headers=h, stream=True, timeout=(10, 60))
    ttfb = time.time() - t0
    b = b''
    for c in r.iter_content(65536):
        b += c
        if limit and len(b) >= limit:
            break
    r.close()
    return r, b, ttfb, time.time() - t0


def P(src, u):
    return f'{A10}/m?s={quote(src)}&u={quote(u, safe="")}'


def first(t):
    for l in t.splitlines():
        l = l.strip()
        if l and not l.startswith('#'):
            return l


for src in sys.argv[1:] or ['hentaivs', 'huangguoai', 'inwporn', 'pat', 'pornavhd', 'viet69', 'x1hub']:
    print(f'\n===== {src}', flush=True)
    for it in items(src):
        try:
            media, kind, tres = it.get('media'), it.get('kind'), 0
            exp = re.search(r'[?&](?:e|end|expires?)=(\d{10,13})\b', media or '')
            if it.get('expire') and not (exp and int(exp.group(1)[:10]) > time.time() + 600):
                t0 = time.time(); r = requests.get(f'{A10}/media/resolve/{it["id"]}', timeout=90); tres = time.time() - t0
                j = r.json()
                if not j.get('media'):
                    print(f'  {it["id"]} resolve FAIL {tres:.1f}s {j}'); continue
                media, kind = j['media'], j.get('kind') or kind
            line = f'  {it["id"]} {kind} resolve={tres:.1f}s'
            if kind == 'mp4':
                r, b, ttfb, tt = get(P(src, media), 4 << 20, 'bytes=0-4194303')
                line += f' | mp4 {r.status_code} ttfb={ttfb:.2f}s 4MB {tt:.2f}s = {len(b)*8/tt/1e6:.1f} Mbps'
                print(line, flush=True); continue
            r, b, _, tt = get(P(src, media)); t = b.decode('utf-8', 'replace'); base = r.url
            line += f' | m3u8 {tt:.2f}s'
            if '#EXT-X-STREAM-INF' in t:
                vs = [l.strip() for l in t.splitlines() if l.strip() and not l.startswith('#')]
                r, b, _, tt = get(urljoin(base, vs[-1])); t = b.decode('utf-8', 'replace'); base = r.url
                line += f' + var {tt:.2f}s'
            dur = re.search(r'#EXTINF:([\d.]+)', t)
            seg = urljoin(base, first(t))
            r, b, ttfb, tt = get(seg)
            mb = len(b) * 8 / 1e6
            line += f' | seg {r.status_code} {len(b)/1e6:.2f}MB ttfb={ttfb:.2f}s {tt:.2f}s = {mb/tt:.1f} Mbps (cần {mb/float(dur.group(1)) if dur else 0:.1f})'
            line += ' [THẲNG CDN]' if not seg.startswith(A10) else ''
            print(line, flush=True)
        except Exception as e:
            print(f'  {it.get("id")} LỖI {type(e).__name__}: {e}', flush=True)
