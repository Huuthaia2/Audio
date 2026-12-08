#!/data/data/com.termux/files/usr/bin/bash
# Cài server Kho Truyện (mode Video + Hình ảnh) lên điện thoại Android — chạy 1 lần trong Termux:
#   termux-setup-storage   (cho Termux đọc bộ nhớ, bấm Cho phép)
#   bash ~/storage/downloads/KhoServer/setup.sh
set -e
SRC="$HOME/storage/downloads/KhoServer"
pkg update -y
pkg install -y python python-pillow cloudflared git
pip install requests
# Dịch ảnh truyện bằng Google Lens (lens_mode.py). Cài lỗi cũng không sao: web tự dùng Tesseract như cũ
pip install chrome-lens-py || echo "[!] Không cài được chrome-lens-py — dịch ảnh sẽ dùng Tesseract trên trình duyệt."
mkdir -p ~/kho
cp -r "$SRC"/. ~/kho/
chmod +x ~/kho/start.sh
grep -q 'alias kho=' ~/.bashrc 2>/dev/null || echo 'alias kho="bash ~/kho/start.sh"' >> ~/.bashrc
echo
echo "Xong. Từ giờ mở Termux gõ:  kho   (rồi Enter) để bật server."
echo "Chép thêm Media/ hoặc _media_link/ vào Download/KhoServer thì chạy lại file này để cập nhật."
