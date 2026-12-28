#!/data/data/com.termux/files/usr/bin/bash
# Canh server (2026-12-28): Android giết cả Termux lúc cạn RAM ⇒ không còn gì trong Termux để tự bật lại. Bộ hẹn giờ của Android
# (app Termux:API, việc số 9999, start.sh đăng ký) gọi file này 15 phút / lần, cả sau khi khởi động lại máy: server chết ⇒ chạy start.sh.
# Anh tự tắt bằng Ctrl+C ⇒ start.sh để lại file ~/kho/.tat ⇒ không bật lại (gõ kho là canh tiếp).
K="$HOME/kho"
[ -e "$K/.tat" ] && exit 0
exec 9>"$K/.canh.lock"
flock -n 9 || exit 0
# Đang chạy, đang bật (start.sh) hoặc đang tự cập nhật (kho_update.py restart tắt server vài giây) ⇒ thôi. Xét 2 lần cách nhau 20s.
for i in 1 2; do
  pgrep -f 'story_server\.py|kho_update\.py restart|media_proxy\.py sync' >/dev/null && exit 0
  [ $i = 1 ] && sleep 20
done
echo "$(date '+%d/%m %H:%M:%S') server chết ⇒ bật lại" >> "$K/canh.log"
exec 9>&-
exec bash "$K/start.sh" >> "$K/canh.log" 2>&1
