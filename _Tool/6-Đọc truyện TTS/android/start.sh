#!/data/data/com.termux/files/usr/bin/bash
# Bật server trên điện thoại. Tắt: Ctrl+C (bàn phím Termux: CTRL rồi c).
#   kho   server + web qua Tailscale: máy khác (cùng tài khoản Tailscale) mở http://<IP Tailscale điện thoại>:9999
#   (2026-12-09 bỏ GitHub Pages + Cloudflare Tunnel — app Tailscale trên điện thoại phải đang bật)
# Web + truyện + code server: PC đẩy thẳng sang ~/kho/web, ~/kho/server bằng adb (android/day_len_dien_thoai.py), KHÔNG qua git.
# Media: vẫn đồng bộ git (ở xa PC vẫn kéo được link mới + đẩy link thêm trên điện thoại).
termux-wake-lock 2>/dev/null   # giữ chạy khi tắt màn hình (thông báo Termux hiện "wake lock held")
# Canh server: Android giết Termux ⇒ bộ hẹn giờ của Android gọi canh_server.sh bật lại (cần app Termux:API). 900000 ms = mức nhỏ nhất
rm -f "$HOME/kho/.tat"
command -v termux-job-scheduler >/dev/null && (timeout 20 termux-job-scheduler --job-id 9999 --script "$HOME/kho/canh_server.sh" \
  --period-ms 900000 --persisted true --network none --battery-not-low false >/dev/null 2>&1 9>&- &)
# Server lần trước còn sống (script bị ngắt trước dòng pkill cuối file) ⇒ tunnel.py dùng lại bản CŨ ⇒ tắt trước
pkill -f story_server.py 2>/dev/null && sleep 1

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
WEB=()
if [ -f "$HOME/kho/web/index.html" ]; then WEB=(KHO_WEB_DIR="$HOME/kho/web")
else echo "[!] Chưa có web (~/kho/web) — trên PC chạy android/day_len_dien_thoai.py để đẩy sang."; fi

export KHO_MEDIA_DIR="$MEDIA" KHO_LINK_DIR="$HOME/kho/_media_link" KHO_BIND=127.0.0.1 KHO_TAILSCALE=1 PYTHONIOENCODING=utf-8 "${WEB[@]}"
cd "$HOME/kho/server" && python tunnel.py --no-tunnel && touch "$HOME/kho/.tat"   # Ctrl+C = anh tự tắt ⇒ canh_server.sh không bật lại
pkill -f story_server.py 2>/dev/null
termux-wake-unlock 2>/dev/null
