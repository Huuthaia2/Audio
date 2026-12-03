#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Quet Truyen/*/ (.txt va .txt.gz): dich lai doan chu Han sot + dong tieng Anh sang tieng Viet.
- Doan Han >= 2 chu -> dich (Google qua thu vien translators, xoay WARP khi bi chan).
- Chu Han le (1 chu, vd tieng ren) hoac dich that bai -> xoa.
- Dong >= 8 tu Latin ma khong co dau tieng Viet -> dich tu dong nhan dien ngon ngu.
Cache ban dich o fix_chinese_english_cache.json -> chay lai tiep tu cho dung.
Dung: python fix_chinese_english.py [--dry]
"""
import gzip, json, os, re, sys, time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
os.environ["translators_default_region"] = "EN"
import translators as ts

HERE = Path(__file__).parent
ROOT = HERE.parent.parent / "Truyện"
ALICE = HERE.parent.parent.parent / "alicesw"
CACHE_FILE = HERE / "fix_chinese_english_cache.json"
DRY = "--dry" in sys.argv

HAN = r"㐀-鿿豈-﫿"
HAN_SPAN = re.compile(rf"[{HAN}][{HAN}　-〿！-～“”‘’…·—\s\d]*")
HAN_CHAR = re.compile(rf"[{HAN}]")
VI_MARK = re.compile(r"[à-ỹÀ-Ỹ]")
WORD = re.compile(r"[A-Za-z]+")

cache = json.loads(CACHE_FILE.read_text(encoding="utf-8")) if CACHE_FILE.exists() else {}
rotate = None


URL = re.compile(r"^\s*(https?://|www\.)\S+\s*$")


def is_english(line):
    if URL.match(line):
        return True
    return len(WORD.findall(line)) >= 8 and not VI_MARK.search(line) and not HAN_CHAR.search(line)


def translate(text):
    global rotate
    if text in cache:
        return cache[text]
    for attempt in range(6):
        for eng in ("google", "bing"):
            try:
                r = ts.translate_text(text, translator=eng, from_language="auto", to_language="vi", timeout=20)
                if r and r.strip():  # giong ban goc (ten rieng...) van nhan, khong coi la bi chan
                    cache[text] = r.strip()
                    return cache[text]
            except Exception:
                pass
        if rotate is None:  # xoay IP bang ham co san cua tool alicesw
            try:
                sys.path.insert(0, str(ALICE))
                import alicesw_downloader as dl
                dl.VPN_TYPE = "warp"
                rotate = dl.rotate_warp_ip
            except Exception:
                rotate = lambda: time.sleep(30)
        print("    [!] bi chan -> xoay IP")
        rotate()
    return None


def fix_line(line):
    if HAN_CHAR.search(line):
        def rep(m):
            s = m.group()
            core = s.strip()
            if len(HAN_CHAR.findall(core)) < 2:
                return " "
            t = translate(core)
            if not t or HAN_CHAR.search(t):
                return " "
            pad_l = " " if s[:1].isspace() else ""
            pad_r = " " if s[-1:].isspace() else ""
            return pad_l + t + pad_r
        line = HAN_SPAN.sub(rep, line)
        line = HAN_CHAR.sub("", line)
        line = re.sub(r"[ \t]{2,}", " ", line).strip()
        return line
    if URL.match(line):
        return ""  # link quang cao -> xoa, TTS khong doc
    if is_english(line):
        t = translate(line.strip())
        return t if t else line
    return line


def read(fp):
    if fp.suffix == ".gz":
        with gzip.open(fp, "rt", encoding="utf-8", errors="replace") as f:
            return f.read()
    return fp.read_text(encoding="utf-8", errors="replace")


def write(fp, text):
    st = fp.stat()
    if fp.suffix == ".gz":
        with gzip.open(fp, "wt", encoding="utf-8") as f:
            f.write(text)
    else:
        fp.write_text(text, encoding="utf-8")
    os.utime(fp, (st.st_atime, st.st_mtime))  # giu ngay sua file


def main():
    files = [p for p in ROOT.rglob("*") if p.is_file() and (p.name.endswith(".txt") or p.name.endswith(".txt.gz"))]
    total_files = total_lines = 0
    for i, fp in enumerate(files):
        text = read(fp)
        lines = text.split("\n")
        bad = [k for k, l in enumerate(lines) if HAN_CHAR.search(l) or is_english(l)]
        if not bad:
            continue
        print(f"[{i+1}/{len(files)}] {fp.relative_to(ROOT)}: {len(bad)} dong")
        if DRY:
            total_files += 1; total_lines += len(bad)
            continue
        for k in bad:
            lines[k] = fix_line(lines[k])
        write(fp, "\n".join(lines))
        total_files += 1; total_lines += len(bad)
        CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    print(f"\nXong: {total_files} file, {total_lines} dong {'(chi xem)' if DRY else 'da sua'}.")


if __name__ == "__main__":
    main()
