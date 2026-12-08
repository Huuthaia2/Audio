#!/data/data/com.termux/files/usr/bin/bash
# Bật server + Cloudflare Tunnel trên điện thoại. Tắt: Ctrl+C (bàn phím Termux: CTRL rồi c).
termux-wake-lock 2>/dev/null   # giữ chạy khi tắt màn hình (thông báo Termux hiện "wake lock held")

# Danh mục Media lấy thẳng từ GitHub (repo Audio công khai): PC lấy link mới + push git ⇒ bật lại kho là có.
# Chỉ tải thư mục Media (sparse, depth 1, không tải nội dung file khác của repo ~3 GB). Mất mạng ⇒ dùng bản đã có.
REPO="$HOME/kho/repo"
command -v git >/dev/null || pkg install -y git
if [ ! -d "$REPO/.git" ]; then
  echo "Tải danh mục Media từ GitHub (lần đầu, vài phút)..."
  rm -rf "$REPO"
  git clone -q --depth 1 --filter=blob:none --no-checkout https://github.com/Huuthaia2/Audio "$REPO" \
    && git -C "$REPO" sparse-checkout set --no-cone '/Media/' \
    && git -C "$REPO" checkout -q main \
    || echo "[!] Tải Media từ GitHub lỗi — dùng bản Media chép tay (~/kho/Media)."
else
  echo "Cập nhật danh mục Media từ GitHub..."
  # media_proxy.git_sync: link thêm trên điện thoại (nút "Thêm link") chưa đẩy ⇒ ghép lên bản GitHub rồi đẩy;
  # không có ⇒ reset --hard như cũ (link e-hentai / video server tự lấy lại bị ghi đè — sống vài giờ, lấy lại được)
  (cd "$HOME/kho/server" && KHO_MEDIA_DIR="$REPO/Media" python media_proxy.py sync) \
    || echo "[!] Không cập nhật được Media (mất mạng?) — dùng bản đã có."
fi
MEDIA="$REPO/Media"
[ -d "$MEDIA" ] || MEDIA="$HOME/kho/Media"
echo "Media: $MEDIA"

export KHO_MEDIA_DIR="$MEDIA" KHO_LINK_DIR="$HOME/kho/_media_link" KHO_BIND=127.0.0.1 PYTHONIOENCODING=utf-8
cd "$HOME/kho/server" && python tunnel.py
pkill -f story_server.py 2>/dev/null
termux-wake-unlock 2>/dev/null
