#!/data/data/com.termux/files/usr/bin/bash
# Bật server + Cloudflare Tunnel trên điện thoại. Tắt: Ctrl+C (bàn phím Termux: CTRL rồi c).
termux-wake-lock 2>/dev/null   # giữ chạy khi tắt màn hình (thông báo Termux hiện "wake lock held")
export KHO_MEDIA_DIR="$HOME/kho/Media" KHO_LINK_DIR="$HOME/kho/_media_link" KHO_BIND=127.0.0.1 PYTHONIOENCODING=utf-8
cd "$HOME/kho/server" && python tunnel.py
pkill -f story_server.py 2>/dev/null
termux-wake-unlock 2>/dev/null
