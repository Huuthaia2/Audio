"""Web tĩnh cho bat 3 = `python -m http.server` + `Cache-Control: no-cache`.

Điện thoại mở qua IP mạng (http, không phải localhost) ⇒ không có service worker ⇒ trình duyệt tự giữ file JS/CSS cũ
theo Last-Modified (heuristic cache) ⇒ sửa code xong điện thoại vẫn chạy bản cũ. `no-cache` bắt hỏi lại mỗi lần;
file không đổi thì server trả 304 (rất nhẹ).
Dùng: python web_server.py <port> <thư mục web>
"""
import functools
import http.server
import sys


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache')
        super().end_headers()


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    root = sys.argv[2] if len(sys.argv) > 2 else '.'
    h = functools.partial(Handler, directory=root)
    with http.server.ThreadingHTTPServer(('0.0.0.0', port), h) as s:
        print(f'Web: http://127.0.0.1:{port} (thư mục {root})', flush=True)
        s.serve_forever()
