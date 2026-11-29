"""Zeichnet eine Bildserie vom Scope-Display als GIF auf.

    python record_gif.py [--frames 14] [--interval 0.5]
"""

import io
import os
import socket
import time

from PIL import Image

HOST, PORT = "192.168.178.39", 5555
OUT = os.path.join("messungen", "display.gif")
FRAMES = 14
INTERVAL = 0.5
SCALE = 0.5


def grab(sock):
    sock.sendall(b":DISPlay:DATA?\n")
    buf = b""
    deadline = time.time() + 4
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
                break
    start = buf.find(b"\x89PNG")
    if start < 0:
        return None
    end = buf.find(b"IEND", start)
    return buf[start:end + 8] if end > 0 else buf[start:]


sock = socket.create_connection((HOST, PORT), timeout=5)
sock.settimeout(3.0)

images = []
for i in range(FRAMES):
    png = grab(sock)
    if png:
        img = Image.open(io.BytesIO(png)).convert("P", palette=Image.ADAPTIVE, colors=64)
        w, h = img.size
        img = img.resize((int(w * SCALE), int(h * SCALE)), Image.LANCZOS)
        images.append(img)
        print(f"Frame {i + 1}/{FRAMES}: {len(images[-1].getdata())} Pixel", flush=True)
    time.sleep(INTERVAL)

sock.close()

if images:
    os.makedirs(os.path.dirname(os.path.abspath(OUT)), exist_ok=True)
    images[0].save(OUT, save_all=True, append_images=images[1:],
                   duration=int(INTERVAL * 1000), loop=0, optimize=True)
    print("gespeichert:", OUT, len(images), "Frames")
