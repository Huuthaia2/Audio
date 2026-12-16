# Thêm thẻ (dòng "Nhãn") cho truyện fsnovel ĐÃ TẢI TRƯỚC (chưa có dòng "Nhãn"): mở trang gốc (link ở dòng "Nguồn"),
# lấy chuyên mục của truyện (亂倫小說, 人妻小說, 教師學生…) ⇒ dịch qua TAG_VI ⇒ chèn "Nhãn" vào đầu file. Không dịch lại nội dung.
# - Truyện cũ tải từ mục 亂倫小說 ⇒ luôn có "Loạn luân"
# - Chạy lại: chỉ làm file chưa có "Nhãn" ⇒ tắt giữa chừng chạy lại làm tiếp
import os
import re
import sys
import time
import argparse
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import update_fsnovel as u  # noqa: E402
fs = u.fs

HEAD_END = "\n" + "=" * 60 + "\n\n"


def one(path, delay):
    with open(path, encoding="utf-8", errors="replace") as f:
        txt = f.read()
    i = txt.find(HEAD_END)
    head = txt[:i] if i > 0 else ""
    if not head or "  Nhãn       :" in head:
        return None
    m = re.search(r"^\s*Nguồn\s*:\s*(\S+)", head, re.M)
    if not m:
        return None
    soup = fs.get_html(m.group(1))
    time.sleep(delay)
    if not soup:
        return False
    tags = ["Loạn luân"]
    for a in soup.select(".article-categories a"):
        t = a.get_text(strip=True)
        if t and t.lower() != "featured":
            t = fs._tag_vi(u.TAG_VI.get(t, t))
            if t not in tags:
                tags.append(t)
    head = re.sub(r"^  Tags       :.*\n?", "", head, count=1, flags=re.M).rstrip("\n")  # Tags cũ = tag chung cả trang ⇒ bỏ
    with open(path, "w", encoding="utf-8") as f:
        f.write(head + f"\n  Nhãn       : {', '.join(tags)}" + txt[i:])
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--delay", type=float, default=0.3)
    a = ap.parse_args()
    fs.VPN_TYPE = "warp"
    if fs.kho_net is not None:
        fs.VPN_TYPE = fs.kho_net.chon_vpn(fs.VPN_TYPE)  # ô "Đổi IP bằng" của GUI
    files = [os.path.join(r, n) for r, _, ns in os.walk(u.OUT) for n in ns if n.endswith(".txt")]
    fs._log(f"{len(files)} file, lay the cho file chua co 'Nhan'...")
    ok = loi = 0
    with ThreadPoolExecutor(a.threads) as pool:
        for k, r in enumerate(pool.map(lambda p: one(p, a.delay), files), 1):
            ok += r is True
            loi += r is False
            if k % 200 == 0:
                fs._log(f"  {k}/{len(files)} | them the {ok} | loi {loi}")
    fs._log(f"Xong: them the {ok} | loi {loi} (chay lai se thu lai)", "ok")


if __name__ == "__main__":
    main()
