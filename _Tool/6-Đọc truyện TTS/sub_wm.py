# -*- coding: utf-8 -*-
"""
Nhận chữ chìm / logo của nguồn lọt vào OCR phụ đề (anh Thai 2026-12-18) — dùng chung cho lens_mode.sub_text (đọc trực tiếp)
và video_sub.py (RapidOCR trên PC).

Logo huangguoai: "黄果短剧 AI" + "hgai29.com" (đổi số theo tên miền), chữ mờ, hay bị OCR đọc lệch ("haal42", "loai.").
Trước đây chỉ xoá MẨU khớp regex ⇒ phần đọc lệch vẫn lọt ("(Phim ngắn)", "vở kịch táo", "AI brother").
Giờ xét theo KHỐI chữ (1 ô OCR / 1 cụm từ liền nhau trên 1 dòng):
  - khối là logo (is_wm) ⇒ bỏ cả khối
  - khối ngắn nằm sát ngay khối logo (trên / dưới / cạnh) ⇒ cũng là mảnh logo đọc lệch ⇒ bỏ
"""
import re

_WM_HAN = set('黄黃果短剧劇')
_WM_BI = re.compile(r'黄果|黃果|果短|短剧|短劇|果剧|果劇|黄果短|短剧AI', re.I)
_HAN = re.compile(r'[㐀-鿿]')
# tên trang: abc.com / hgai29.com / "haal42" (hgai đọc lệch) / huangguoai
_WM_LAT = re.compile(r'\b[\w-]{2,}\s?\.\s?(?:com?|net|cc|tv|top|vip|xyz)\b|\bh[gqa][ae]?[il1]{1,2}\d{1,3}\b|huang|guoai|hgai', re.I)
_ONLY_AI = re.compile(r'^\W*(?:AI|A1|Al)\W*$')
# mẩu còn sót trong 1 khối có cả phụ đề thật (OCR gộp chung 1 ô) ⇒ xoá mẩu
WM_ZH = re.compile(r'[黄黃果短剧劇]{2,}')
WM_EN = re.compile(r'\S*(?:huang|guoai|hgai|gai\d)\S*|\b[\w-]+\.(?:com?|net|cc|tv)\b|^(?:AI|ai)\b|\bAI$', re.I)


def is_wm(text):
    t = (text or '').strip()
    if not t:
        return False
    if _ONLY_AI.match(t):
        return True
    han = _HAN.findall(t)
    if han:
        k = sum(c in _WM_HAN for c in han)
        # khối gần như toàn chữ logo ("黄果短剧", "果剧"); khối có cả câu thật ("接下来的剧情… 黄果短剧") ⇒ không bỏ cả khối,
        # strip_bits xoá mẩu logo, giữ câu. "杀伐果烈" (1/4) vẫn giữ.
        if (k >= 2 and len(han) - k <= 2 and _WM_BI.search(t.replace(' ', ''))) or (k >= 2 and k * 2 >= len(han) and len(han) <= 6):
            return True
        return False
    lat = re.sub(r'[^A-Za-z0-9.]', '', t)
    return bool(_WM_LAT.search(t)) and len(_HAN.findall(t)) <= 2 and len(lat) <= 24


def strip_bits(text):
    """Xoá mẩu logo còn dính trong khối có phụ đề thật."""
    return WM_EN.sub('', WM_ZH.sub('', text or '')).strip()


FAINT = 175  # độ sáng (kênh xanh lá / độ sáng) của điểm sáng nhất khối chữ; phụ đề trắng / vàng luôn > 200 (giống _mask)


def faint_hist(hist):
    """hist: histogram 256 mức độ sáng của ô chữ ⇒ True nếu chữ MỜ / TỐI (logo chìm "COMATOZZE", 2026-12-18):
    điểm sáng thứ 2% (bỏ vài điểm nhiễu) vẫn < FAINT ⇒ không phải chữ phụ đề sáng."""
    n = sum(hist)
    if n < 20:
        return False
    acc = 0
    for v in range(255, -1, -1):
        acc += hist[v]
        if acc >= n * 0.02:
            return v < FAINT
    return False


class Static:
    """Chữ ĐỨNG YÊN cả phim = logo / chữ chìm của video (mỗi phim 1 đối tượng). Câu phụ đề chỉ hiện vài giây rồi đổi,
    logo thì khung nào cũng có ⇒ chữ gặp ≥ 10 lần, kéo dài ≥ 25s, có mặt ở ≥ 60% số khung kể từ lần đầu ⇒ nhớ là logo,
    từ đó gặp lại (kể cả OCR đọc lệch vài chữ) là bỏ."""

    def __init__(self):
        self.n, self.seen, self.bad = 0, {}, []

    @staticmethod
    def key(t):
        return re.sub(r'[\s\W_]+', '', t or '').lower()

    def _like(self, k, pool):
        import difflib
        for b in pool:
            if k == b or (len(k) >= 4 and len(b) >= 4 and difflib.SequenceMatcher(None, k, b).ratio() >= 0.8):
                return b
        return None

    def check(self, texts, now):
        """texts: chữ các khối trong 1 khung ⇒ tập chỉ số khối là logo đã học."""
        self.n += 1
        out = set()
        for i, t in enumerate(texts):
            k = self.key(t)
            if len(k) < 2:
                continue
            if self._like(k, self.bad):
                out.add(i)
                continue
            s = self._like(k, list(self.seen)) if len(k) >= 4 else (k if k in self.seen else None)
            e = self.seen.get(s) if s else None
            if e is None:
                e = self.seen[k] = [self.n, now, 0, self.n]
            e[2] += 1
            e[3] = self.n
            if e[2] >= 10 and now - e[1] >= 25 and e[2] >= (self.n - e[0] + 1) * 0.6:
                self.bad.append(s or k)
                out.add(i)
                print(f'[sub] nhận chữ chìm đứng yên: {t!r}')
        if len(self.seen) > 300:  # bỏ chữ lâu không gặp lại (câu phụ đề cũ)
            self.seen = {k: e for k, e in self.seen.items() if self.n - e[3] < 60}
        return out


def drop(boxes, extra=()):
    """boxes: [{'t': chữ, 'x0','y0','x1','y1'}] (toạ độ cùng hệ, tỉ lệ hay điểm ảnh đều được) ⇒ tập chỉ số là logo.
    extra: chỉ số đã biết là logo (chữ mờ / chữ đứng yên) ⇒ cũng lan sang mảnh sát bên."""
    bad = {i for i, b in enumerate(boxes) if is_wm(b['t'])} | set(extra)
    changed = bool(bad)
    while changed:  # lan sang khối ngắn sát bên (logo nhiều dòng: "黄果短剧 AI" trên, "hgai29.com" dưới)
        changed = False
        for i, b in enumerate(boxes):
            # chỉ lan sang mảnh ngắn không phải câu Trung ("AI", "loai.", "haal42") — câu phụ đề sát logo phải giữ
            if i in bad or len(re.sub(r'\s', '', b['t'])) > 12 or len(_HAN.findall(b['t'])) > 2:
                continue
            for j in bad:
                w = boxes[j]
                hh = max(b['y1'] - b['y0'], w['y1'] - w['y0'], 1e-6)
                gap_y = max(w['y0'] - b['y1'], b['y0'] - w['y1'], 0)
                gap_x = max(w['x0'] - b['x1'], b['x0'] - w['x1'], 0)
                if gap_y < hh * 0.8 and gap_x < hh * 1.5:
                    bad.add(i)
                    changed = True
                    break
    return bad
