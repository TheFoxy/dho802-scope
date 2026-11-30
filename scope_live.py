"""Live-Ansicht des Rigol DHO802: zieht Screenshots per SCPI (:DISPlay:DATA?)
und streamt sie als MJPEG an http://127.0.0.1:8765/

Start:  python scope_live.py [IP] [HTTP-Port]
"""

import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = sys.argv[1] if len(sys.argv) > 1 else "192.168.178.39"
PORT = 5555
HTTP_PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8765

latest = {"png": None, "ts": 0.0, "seq": 0}
lock = threading.Lock()


def read_png(sock):
    sock.sendall(b":DISPlay:DATA?\n")
    buf = b""
    deadline = time.time() + 5
    while time.time() < deadline:
        try:
            chunk = sock.recv(65536)
        except socket.timeout:
            break
        if not chunk:
            break
        buf += chunk
        start = buf.find(b"\x89PNG")
        if start >= 0:
            end = buf.find(b"IEND", start)
            if end > 0 and len(buf) >= end + 8:
                return buf[start:end + 8]
    start = buf.find(b"\x89PNG")
    if start >= 0:
        end = buf.find(b"IEND", start)
        return buf[start:end + 8] if end > 0 else buf[start:]
    return None


def grabber():
    sock = None
    while True:
        try:
            if sock is None:
                sock = socket.create_connection((HOST, PORT), timeout=4)
                sock.settimeout(3.0)
            png = read_png(sock)
            if png:
                with lock:
                    latest["png"] = png
                    latest["ts"] = time.time()
                    latest["seq"] += 1
            time.sleep(0.15)
        except Exception as e:
            print("Grabber-Fehler:", e, flush=True)
            try:
                sock.close()
            except Exception:
                pass
            sock = None
            time.sleep(1.0)


PAGE = b"""<!doctype html>
<html lang="de"><head><meta charset="utf-8">
<title>Rigol DHO802 - Live</title>
<style>
 body{margin:0;background:#101215;color:#c8ccd2;font:13px/1.4 Consolas,monospace;
      display:flex;flex-direction:column;height:100vh;overflow:hidden}
 header{padding:8px 14px;background:#171a1f;border-bottom:1px solid #262b33;
        display:flex;gap:18px;align-items:baseline}
 h1{font:600 14px/1 Segoe UI,sans-serif;margin:0;color:#eef1f5}
 #m{color:#6f7783}
 main{flex:1;display:flex;align-items:center;justify-content:center;padding:10px;min-height:0}
 img{max-width:100%;max-height:100%;image-rendering:auto;border:1px solid #2a3038;border-radius:4px}
</style></head><body>
<header><h1>Rigol DHO802</h1><span>LIVE</span><span id="m">verbinde ...</span></header>
<main><img id="v" src="/frame.png"></main>
<script>
let last = 0, n = 0;
async function tick(){
  try{
    const r = await fetch('/frame.png?t=' + Date.now());
    const b = await r.blob();
    if(b.size > 0){ document.getElementById('v').src = URL.createObjectURL(b); }
    const info = await (await fetch('/info')).json();
    n++;
    document.getElementById('m').textContent =
      info.host + '  |  Frames: ' + info.frames + '  |  ' + info.fps + ' fps  |  ' +
      info.age.toFixed(1) + ' s alt  |  ' + info.kb + ' KB';
  }catch(e){ document.getElementById('m').textContent = 'Fehler: ' + e; }
  setTimeout(tick, 200);
}
tick();
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, ctype, body, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        with lock:
            png = latest["png"]
            ts = latest["ts"]
            seq = latest["seq"]

        if path == "/":
            self._send(200, "text/html; charset=utf-8", PAGE)
        elif path == "/frame.png":
            if png is None:
                self._send(503, "text/plain", b"noch kein Frame")
            else:
                self._send(200, "image/png", png)
        elif path == "/info":
            import json
            age = time.time() - ts if ts else 99
            info = {
                "host": HOST,
                "frames": seq,
                "age": age,
                "kb": round(len(png) / 1024) if png else 0,
                "fps": round(1.0 / max(age, 0.2), 1),
            }
            self._send(200, "application/json", json.dumps(info).encode())
        else:
            self._send(404, "text/plain", b"nicht gefunden")


if __name__ == "__main__":
    threading.Thread(target=grabber, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", HTTP_PORT), Handler)
    print(f"Live-Ansicht: http://127.0.0.1:{HTTP_PORT}/  (Scope {HOST})", flush=True)
    srv.serve_forever()
