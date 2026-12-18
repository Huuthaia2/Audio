DIEN THOAI ANDROID LAM SERVER (web Kho Truyen + Video + Hinh anh cho cac may khac, qua Tailscale)

1. Cai Termux tu F-Droid: https://f-droid.org/packages/com.termux/  (KHONG dung ban tren CH Play - da cu)
2. Mo Termux, go lan luot (moi dong Enter):
     termux-setup-storage          -> bam Cho phep
     bash ~/storage/downloads/KhoServer/setup.sh
3. Bat server: mo Termux go   kho   roi Enter
   - Lan dau hoi token GitHub quyen gist: dan token ghp_... (giong token o muc Dong bo lich su tren web)
   - Doi dong "Da ghi link vao Gist" la xong
4. Cai dat > Ung dung > Termux > Pin: chon "Khong han che" (khong thi Android tat server khi tat man hinh)
5. Cac may khac: bat Tailscale, mo http://<IP Tailscale dien thoai>:9999 (xem muc duoi)

WEB QUA TAILSCALE (khong can GitHub Pages / Cloudflare Tunnel):
  - Cai app Tailscale (CH Play) tren dien thoai nay + iPhone / PC, dang nhap CUNG 1 tai khoan, bat len.
  - Cai dat > Ung dung > Tailscale > Pin: "Khong han che" (giong Termux).
  - Go  kho  -> Termux in dong "Web qua Tailscale: http://100.x.x.x:9999" (da bo GitHub Pages + Cloudflare Tunnel)
  - May khac mo dung link do.
  - Web + Truyen + code server KHONG qua git: tren PC chay "_Tool/11. Đẩy web sang điện thoại.bat"
    (dien thoai cam cap / adb) => chi gui file moi / da doi vao ~/kho/web, ~/kho/server. Web doi thay ngay;
    code server doi thi go lai kho. Media van dong bo qua git (o xa van co link moi).
  - Link http (khong https) => khong co che do offline cua app ghim; moi lan mo deu lay ban moi tu dien thoai.

Danh muc Media: moi lan go  kho  tu tai ban moi nhat tu GitHub (repo Audio) - PC lay link moi xong push git la du.
Can them: _media_link (src_*.py) + thu muc tool nguon (buondua, e-hentai...) - chep vao Download/KhoServer roi chay lai buoc 2.

Them link tu dien thoai: web -> nut ... -> "Them link vao kho" -> dan link video / bo anh / kenh.
  Server tu nhan nguon, lay link vao Media, roi commit + day len GitHub (PC chi can git pull).
  Token trong tunnel_secret.json phai co quyen "repo" (token chi co quyen gist thi chua day duoc - link van giu tren may,
  lan sau go  kho  hoac bam "Cap nhat link moi cho server" se day tiep).

TU CAP NHAT TU GITHUB (2026-12-18, khong can PC / cap):
  - Server tu kiem GitHub 30 phut / lan; web -> nut ... -> "Cap nhat tu GitHub" de lay ngay.
  - Lay: code server (_Tool/6-...*.py), web (*.js/css/html/json goc repo, icons, vendor), Truyen/, start.sh (repo Audio)
    + _media_link/*.py (repo Python, rieng tu - dung token trong tunnel_secret.json) + Media (git nhu cu).
  - Chi tai file doi (so 2 commit), ghi thang vao ~/kho/web, ~/kho/server, ~/kho/_media_link. Lan dau so moi file (vai phut).
  - Code doi => server tu bat lai; 90s khong len => lui ve code cu (~/kho/_upd_bak). start.sh doi => co hieu luc lan go kho sau.
  - Tren PC: sua xong phai commit + push thi dien thoai moi thay (file chua commit khong len may).
