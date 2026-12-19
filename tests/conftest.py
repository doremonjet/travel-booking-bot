"""Khởi động máy chủ thật (uvicorn) + một Claude API giả để kiểm thử, dữ liệu trong thư mục tạm. Chỉ dùng dữ liệu giả."""
import json
import os
import socket
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAKE_REPLY = {"text": "{}"}     # câu trả lời Gemini giả, mỗi test tự đặt


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class FakeClaude(BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("content-length", 0))
        body = json.loads(self.rfile.read(n))
        FAKE_REPLY["last"] = body
        FAKE_REPLY["path"] = self.path
        FAKE_REPLY["key"] = self.headers.get("x-goog-api-key")
        out = json.dumps({"candidates": [{"content": {"role": "model", "parts": [{"text": FAKE_REPLY["text"]}]}, "finishReason": "STOP"}]}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


@pytest.fixture(scope="session")
def server():
    tmp = tempfile.mkdtemp()
    cport, sport = free_port(), free_port()
    fake = HTTPServer(("127.0.0.1", cport), FakeClaude)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    os.environ.update({"DATA_DIR": tmp, "SECRET_KEY": "test-secret", "COOKIE_SECURE": "0", "ZALO_MODE": "off",
                       "GEMINI_API_KEY": "test-key", "GEMINI_API_URL": f"http://127.0.0.1:{cport}/v1beta",
                       "GEMINI_MODEL": "gemini-test", "GEMINI_FALLBACK_MODEL": ""})
    from app import auth
    os.environ["USERS"] = f"pcv1:{auth.hash_password('pcv-pass')}:pcv,daily1:{auth.hash_password('daily-pass')}:agent,daily2:{auth.hash_password('daily2-pass')}:agent"
    import importlib
    from app import config
    importlib.reload(config)
    import uvicorn
    from app import server as srv
    cfg = uvicorn.Config(srv.app, host="127.0.0.1", port=sport, log_level="warning")
    u = uvicorn.Server(cfg)
    threading.Thread(target=u.run, daemon=True).start()
    base = f"http://127.0.0.1:{sport}"
    for _ in range(50):
        try:
            if requests.get(base + "/healthz", timeout=1).ok:
                break
        except requests.RequestException:
            time.sleep(0.1)
    yield base
    u.should_exit = True
    fake.shutdown()


def login(base, user, pw):
    s = requests.Session()
    r = s.post(base + "/login", data={"username": user, "password": pw}, allow_redirects=False)
    assert r.status_code == 303, r.text
    return s
