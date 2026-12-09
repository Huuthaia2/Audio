#!/data/data/com.termux/files/usr/bin/bash
# Bật server trên điện thoại. Tắt: Ctrl+C (bàn phím Termux: CTRL rồi c).
#   kho      server + Cloudflare Tunnel (web GitHub Pages) + web qua Tailscale nếu app Tailscale đang bật
#   kho ts   CHỈ Tailscale: máy khác mở http://<IP Tailscale điện thoại>:9999 — không cần GitHub Pages / tunnel
termux-wake-lock 2>/dev/null   # giữ chạy khi tắt màn hình (thông báo Termux hiện "wake lock held")
# Server lần trước còn sống (script bị ngắt trước dòng pkill cuối file) ⇒ tunnel.py dùng lại bản CŨ ⇒ tắt trước
pkill -f story_server.py 2>/dev/null && sleep 1

# Web + truyện + danh mục Media lấy thẳng từ GitHub (repo Audio công khai): PC push git ⇒ bật lại kho là có.
# Sparse (không tải _Tool, scratch, zzz...), depth 1. Mất mạng ⇒ dùng bản đã có.
REPO="$HOME/kho/repo"
WEB_OK="$REPO/.git/kho-web-ok"   # đã tải xong web + Truyện (~2,3 GB) — lần đầu bị ngắt giữa chừng thì lần sau tải tiếp
SPARSE=('/*' '!/*/' '/Media/' '/Truyện/' '/icons/' '/vendor/')   # file ở gốc (index.html, *.js, stories.json...) + 4 thư mục
command -v git >/dev/null || pkg install -y git
if [ ! -d "$REPO/.git" ]; then
  echo "Tải web + truyện + Media từ GitHub (lần đầu ~2,5 GB, khá lâu)..."
  rm -rf "$REPO"
  git clone -q --depth 1 --filter=blob:none --no-checkout https://github.com/Huuthaia2/Audio "$REPO" \
    && git -C "$REPO" sparse-checkout set --no-cone "${SPARSE[@]}" \
    && git -C "$REPO" checkout -q main \
    && touch "$WEB_OK" \
    || echo "[!] Tải từ GitHub lỗi — dùng bản Media chép tay (~/kho/Media)."
else
  if [ ! -f "$WEB_OK" ]; then
    # Bản cũ chỉ có Media ⇒ thêm web + Truyện (reset --hard: tải nốt file còn thiếu nếu lần trước bị ngắt; giữ commit
    # link chưa đẩy, chỉ bỏ sửa chưa commit — file bộ e-hentai server tự làm mới, lấy lại được)
    echo "Tải web + truyện từ GitHub (lần đầu ~2,3 GB, khá lâu)..."
    git -C "$REPO" sparse-checkout set --no-cone "${SPARSE[@]}" \
      && git -C "$REPO" reset -q --hard \
      && touch "$WEB_OK" \
      || echo "[!] Chưa tải xong web + truyện — lần sau gõ kho sẽ tải tiếp."
  fi
  echo "Cập nhật web + truyện + Media từ GitHub..."
  # media_proxy.git_sync: link thêm trên điện thoại (nút "Thêm link") chưa đẩy ⇒ ghép lên bản GitHub rồi đẩy;
  # không có ⇒ reset --hard như cũ (link e-hentai / video server tự lấy lại bị ghi đè — sống vài giờ, lấy lại được)
  (cd "$HOME/kho/server" && KHO_MEDIA_DIR="$REPO/Media" python media_proxy.py sync) \
    || echo "[!] Không cập nhật được (mất mạng?) — dùng bản đã có."
fi
MEDIA="$REPO/Media"
[ -d "$MEDIA" ] || MEDIA="$HOME/kho/Media"
echo "Media: $MEDIA"
WEB=()
[ -f "$WEB_OK" ] && WEB=(KHO_WEB_DIR="$REPO")   # chưa tải xong web ⇒ cổng 9999 như cũ (chỉ API)

export KHO_MEDIA_DIR="$MEDIA" KHO_LINK_DIR="$HOME/kho/_media_link" KHO_BIND=127.0.0.1 KHO_TAILSCALE=1 PYTHONIOENCODING=utf-8 "${WEB[@]}"
cd "$HOME/kho/server" && if [ "$1" = ts ]; then python tunnel.py --no-tunnel; else python tunnel.py; fi
pkill -f story_server.py 2>/dev/null
termux-wake-unlock 2>/dev/null
