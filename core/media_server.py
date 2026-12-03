# -*- coding: utf-8 -*-
"""화면의 <video> 미리보기용 로컬 파일 서버 (127.0.0.1 전용, 등록한 파일만, 구간 요청 지원).
큰 원본(수 GB)도 필요한 부분만 읽어 탐색이 빠름. 외부에서는 접속할 수 없음."""
import mimetypes
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

_files = {}
_lock = threading.Lock()
_server = None


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        m = re.match(r"^/m/([0-9a-f]+)/", self.path)
        with _lock:
            p = _files.get(m.group(1)) if m else None
        if not p or not p.is_file():
            self.send_error(404)
            return
        size = p.stat().st_size
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        status = 200
        if rng:
            mm = re.match(r"bytes=(\d*)-(\d*)", rng)
            if mm:
                if mm.group(1):
                    start = int(mm.group(1))
                    if mm.group(2):
                        end = min(int(mm.group(2)), size - 1)
                elif mm.group(2):
                    start = max(0, size - int(mm.group(2)))
                status = 206
        if start > end:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.end_headers()
            return
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", mimetypes.guess_type(p.name)[0] or "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with open(p, "rb") as f:
                f.seek(start)
                left = length
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (ConnectionError, OSError):
            pass  # 미리보기에서 탐색하면 브라우저가 연결을 끊는 것이 정상


def _ensure():
    global _server
    if _server is None:
        _server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        _server.daemon_threads = True
        threading.Thread(target=_server.serve_forever, daemon=True).start()
    return _server


def url_for(path):
    """파일을 등록하고 미리보기 주소를 돌려줌."""
    p = Path(path)
    srv = _ensure()
    with _lock:
        token = next((t for t, q in _files.items() if q == p), None)
        if token is None:
            token = secrets.token_hex(12)
            _files[token] = p
    return f"http://127.0.0.1:{srv.server_address[1]}/m/{token}/{quote(p.name)}"
