# Đồng bộ truyện audio book18.org (anh Thai 2026-12-15: "chuyển về tab truyện, dù gì nó vẫn là mp3") sang web:
#   Media/audio/book18.jsonl (tool 9 — src_book18.py lấy link, mỗi dòng 1 tập)  ⇒  Truyện/10-book18
# - Mỗi bài ⇒ <id>.txt = JSON danh sách tập {"eps": [[tên tập, link webm, giây], ...]} — reader.js phát thẳng file audio
#   (nguồn có cờ "audio" trong stories.json), không đọc TTS. id = mã bài trên book18 (/audio/<id>) ⇒ ổn định.
# - index.json cho update_index.py: tags = ["Truyện audio", <người lồng tiếng>...] (anh Thai: tên tác giả ⇒ thẻ tag),
#   ch = số tập, size = quy đổi từ tổng thời lượng để fmtListen() của web hiện đúng số phút (web tính phút = size/1400/1.15)
# - views.json: lượt nghe trên book18 ⇒ sắp xếp "Đọc nhiều"
# - t (ngày "Mới"): chỉ bài lấy về SAU đợt nhập đầu (trước NEW_FROM ⇒ không có ngày, khỏi 16k bài cùng gắn nhãn Mới)
# - Chỉ ghi lại file đã đổi (so nội dung) ⇒ không làm git thấy đổi cả nghìn file mỗi lần chạy
import os
import re
import json
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(HERE))
SRC_JSONL = os.path.join(ROOT_DIR, "Media", "audio", "book18.jsonl")
OUT_DIR = os.path.join(ROOT_DIR, "Truyện", "10-book18")
NEW_FROM = datetime(2026, 12, 16).timestamp()


def load_jsonl(path):
    items = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                it = json.loads(line)
            except ValueError:
                continue
            if it.get("_del"):
                items.pop(it.get("id"), None)
            elif it.get("id"):
                items[it["id"]] = {**items.get(it["id"], {}), **it}
    return items


def write_if_changed(path, text):
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except FileNotFoundError:
        pass
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return True


def main():
    if not os.path.exists(SRC_JSONL):
        print(f"Chưa có {SRC_JSONL} (chạy tool 9 nguồn book18 trước)")
        return
    # Gom tập theo bài: bài nhiều tập có drama = mã bài; bài 1 tập page = .../audio/<id>
    books = {}
    for it in load_jsonl(SRC_JSONL).values():
        m = re.search(r"/audio/(\d+)", it.get("page") or "")
        if not m or not it.get("media"):
            continue
        books.setdefault(m.group(1), []).append(it)
    os.makedirs(OUT_DIR, exist_ok=True)
    index, views, changed = {}, {}, 0
    for aid, eps in books.items():
        eps.sort(key=lambda x: x.get("ep") or 1)
        first = eps[0]
        title = first.get("dname") or first.get("title") or f"audio {aid}"
        total = sum(x.get("dur") or 0 for x in eps)
        playlist = {"eps": [[f"Tập {x.get('ep') or 1}" if len(eps) > 1 else title, x["media"], x.get("dur") or 0] for x in eps]}
        if write_if_changed(os.path.join(OUT_DIR, f"{aid}.txt"), json.dumps(playlist, ensure_ascii=False, separators=(",", ":"))):
            changed += 1
        at = min(x.get("at") or 0 for x in eps)
        st = {
            "title": title,
            "tags": ["Truyện audio"] + [a for a in (first.get("authors") or []) if a],
            "ch": len(eps),
            "file": f"{title}.txt",
            # web: phút = size / 1400 / 1.15 ⇒ size theo thời lượng thật (tối thiểu 100 byte ⇒ không bị lọc là truyện rỗng)
            "size": max(100, round(total / 60 * 1400 * 1.15)),
            "dur": total,
            "t": datetime.fromtimestamp(at).strftime("%Y-%m-%d") if at >= NEW_FROM else "",
        }
        index[aid] = st
        if first.get("views"):
            views[aid] = [first["views"], datetime.fromtimestamp(first.get("at") or 0).strftime("%Y-%m-%d")]
    write_if_changed(os.path.join(OUT_DIR, "index.json"), json.dumps(index, ensure_ascii=False, separators=(",", ":")))
    write_if_changed(os.path.join(OUT_DIR, "views.json"), json.dumps(views, ensure_ascii=False, separators=(",", ":")))
    print(f"book18: {len(index)} bài, {sum(len(v) for v in books.values())} tập, ghi mới/đổi {changed} file danh sách tập")


if __name__ == "__main__":
    main()
