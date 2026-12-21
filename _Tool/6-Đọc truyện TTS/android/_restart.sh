cd /data/data/com.termux/files/home/kho/server
# Bật lại story_server: lấy env của server đang chạy ⇒ sync Media ⇒ tắt bản cũ ⇒ chạy lại cùng env.
# Bản trên điện thoại: /sdcard/Download/KhoServer/_restart.sh (chạy: adb shell "run-as com.termux bash <file>").
# Server cũ không chạy / không đọc được env ⇒ dùng env đã lưu lần trước (kho_env.txt), không báo lỗi.
ENVF=/data/data/com.termux/files/usr/tmp/kho_env.txt
PIDS=$(pgrep -f story_server.py 2>/dev/null)
[ -z "$PIDS" ] && PIDS=$(ps -A -o PID,ARGS 2>/dev/null | awk '/python story_server\.py/ && !/awk/ {print $1}')
OLD=$(echo "$PIDS" | head -1)
if [ -n "$OLD" ] && [ -r /proc/$OLD/environ ]; then
  tr '\0' '\n' < /proc/$OLD/environ > $ENVF.new && [ -s $ENVF.new ] && mv $ENVF.new $ENVF
  rm -f $ENVF.new
fi
if [ ! -s $ENVF ]; then
  echo "[!] Chưa có env server đã lưu — mở Termux chạy start.sh 1 lần"; exit 1
fi
ENVARGS=$(grep -v '^_=' $ENVF | sed "s/'/'\\\\''/g; s/^/'/; s/$/'/" | tr '\n' ' ')
echo "== sync Media"
eval "env -i $ENVARGS python media_proxy.py sync" 2>&1 | tail -5
if [ -n "$PIDS" ]; then
  kill $PIDS 2>/dev/null; sleep 2
else
  echo "(server cũ không chạy — bật mới)"
fi
eval "env -i $ENVARGS setsid nohup python story_server.py >> server.log 2>&1 &"
sleep 4
pgrep -af story_server.py || ps -A -o PID,ARGS | grep '[s]tory_server.py'
