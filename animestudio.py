#!/usr/bin/env python3
"""AniMe Studio - local editor and content library for ASUS AniMe Vision
(ROG Strix SCAR lid matrix: 810 LEDs, 68 x 34 staggered grid).

Runs a web UI on http://127.0.0.1:8735 only. Nothing leaves this machine.
Needs Python 3 and Pillow.
"""
import base64
import glob
import io
import json
import os
import re
import shutil
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageDraw, ImageSequence

APP_DIR = os.path.dirname(os.path.abspath(__file__))
LIB_DIR = os.path.join(APP_DIR, "library")
TRASH_DIR = os.path.join(LIB_DIR, ".trash")
PORT = 8735
HOSTS = {"127.0.0.1:%d" % PORT, "localhost:%d" % PORT}

# ---------------------------------------------------------------- geometry
# The lid is a diagonal band of 810 LEDs. In "slash" coordinates it is a
# trapezoid: 15 lines (k), line k running i = k .. 67-k. Each LED also has a
# cell (c, r) in the 68 x 34 grid that Armoury Crate's mask.csv describes.
COLS, ROWS, BAND = 68, 34, 15
LEDS = []
for _k in range(BAND):
    for _i in range(_k, COLS - _k):
        _c = _i - _k
        LEDS.append((_i, _k, _c, (_i + _k - (_c & 1)) // 2))
NLED = len(LEDS)  # 810
NATIVE_W, NATIVE_H, NATIVE_Y0 = 68, 49, 33  # stock "_NB.gif" canvas
MAX_FRAMES = 600

GRAY_PAL = bytes(v for g in range(256) for v in (g, g, g))


# ---------------------------------------------------------------- GIF output
def _image_block(im):
    """Encode one 'L' frame with Pillow and return its raw GIF image block."""
    buf = io.BytesIO()
    im.save(buf, "GIF")
    d = buf.getvalue()
    packed, pos, table = d[10], 13, b""
    if packed & 0x80:
        n = 3 * (2 << (packed & 7))
        table, pos = d[pos:pos + n], pos + n
    while d[pos] == 0x21:  # skip extensions
        pos += 2
        while d[pos]:
            pos += d[pos] + 1
        pos += 1
    if d[pos] != 0x2C:
        raise ValueError("unexpected GIF structure")
    desc = bytearray(d[pos:pos + 10])
    pos += 10
    if desc[9] & 0x80:
        n = 3 * (2 << (desc[9] & 7))
        table, pos = d[pos:pos + n], pos + n
    start = pos
    pos += 1
    while d[pos]:
        pos += d[pos] + 1
    data = d[start:pos + 1]
    if table == GRAY_PAL:
        desc[9] &= 0x40
        return bytes(desc) + data
    bits = (len(table) // 3).bit_length() - 2
    desc[9] = (desc[9] & 0x40) | 0x80 | bits
    return bytes(desc) + table + data


def gif_bytes(frames, delay_ms):
    """Looping GIF of full, uncropped grayscale frames (what ASUS's tools write)."""
    w, h = frames[0].size
    out = bytearray(b"GIF89a")
    out += w.to_bytes(2, "little") + h.to_bytes(2, "little") + b"\xF7\x00\x00" + GRAY_PAL
    out += b"\x21\xFF\x0BNETSCAPE2.0\x03\x01\x00\x00\x00"
    cs = max(2, round(delay_ms / 10))
    for f in frames:
        out += b"\x21\xF9\x04\x04" + cs.to_bytes(2, "little") + b"\x00\x00"
        out += _image_block(f)
    out += b"\x3B"
    return bytes(out)


def frame_grid(vals):
    """68 x 34 image, one pixel per LED cell - the layout ASUS's pixel editor exports."""
    im = Image.new("L", (COLS, ROWS), 0)
    px = im.load()
    for n, (_i, _k, c, r) in enumerate(LEDS):
        px[c, r] = vals[n]
    return im


def frame_native(vals):
    """68 x 49 image in the stock '_NB.gif' layout (slash unrolled, rows 33..47)."""
    im = Image.new("L", (NATIVE_W, NATIVE_H), 0)
    px = im.load()
    for n, (i, k, _c, _r) in enumerate(LEDS):
        px[i, NATIVE_Y0 + k] = vals[n]
    return im


PV_U = 3.4
PV_V = PV_U * 12.825 / 9.25
PV_PAD = 7
PV_SIZE = (int(67 * PV_U + 2 * PV_PAD + 1), int(33.5 * PV_V + 2 * PV_PAD + 1))


def frame_preview(vals):
    """Picture of the lid: every LED as a dot at its physical position."""
    s = 3  # supersample
    im = Image.new("L", (PV_SIZE[0] * s, PV_SIZE[1] * s), 10)
    d = ImageDraw.Draw(im)
    rad = 1.35 * s
    for n, (_i, _k, c, r) in enumerate(LEDS):
        x = (PV_PAD + c * PV_U) * s
        y = (PV_PAD + (r + 0.5 * (c & 1)) * PV_V) * s
        v = vals[n]
        d.ellipse((x - rad, y - rad, x + rad, y + rad), fill=34 + (v * 221) // 255 if v else 30)
    return im.resize(PV_SIZE, Image.LANCZOS)


# ---------------------------------------------------------------- library
def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip(" .")
    return name[:60] or "Untitled"


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s[:40] or "untitled"


def valid_id(pid):
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", pid or ""))


def project_dir(pid):
    if not valid_id(pid):
        raise ValueError("bad project id")
    return os.path.join(LIB_DIR, pid)


def list_library():
    items = []
    if not os.path.isdir(LIB_DIR):
        return items
    for pid in os.listdir(LIB_DIR):
        pj = os.path.join(LIB_DIR, pid, "project.json")
        if not valid_id(pid) or not os.path.isfile(pj):
            continue
        try:
            with open(pj, encoding="utf-8") as f:
                p = json.load(f)
            items.append({
                "id": pid, "name": p.get("name", pid), "fps": p.get("fps", 25),
                "frames": len(p.get("frames", [])), "modified": os.path.getmtime(pj),
            })
        except (OSError, ValueError):
            continue
    items.sort(key=lambda x: -x["modified"])
    return items


def save_project(body):
    name = safe_name(str(body.get("name", "")))
    fps = max(1, min(50, int(body.get("fps", 25))))
    raw = body.get("frames") or []
    if not 1 <= len(raw) <= MAX_FRAMES:
        raise ValueError("an animation needs 1 to %d frames" % MAX_FRAMES)
    frames = []
    for b in raw:
        v = base64.b64decode(b)
        if len(v) != NLED:
            raise ValueError("bad frame size")
        frames.append(v)

    pid = body.get("id")
    if pid:
        folder = project_dir(pid)
    else:
        base = slug(name)
        pid, n = base, 2
        while os.path.exists(os.path.join(LIB_DIR, pid)):
            pid, n = "%s-%d" % (base, n), n + 1
        folder = project_dir(pid)
    os.makedirs(folder, exist_ok=True)
    for old in glob.glob(os.path.join(glob.escape(folder), "*.gif")):
        os.remove(old)

    delay = round(1000 / fps / 10) * 10
    files = {
        "strix": name + "_STRIX.gif",
        "native": name + "_NB.gif",
        "preview": "preview.gif",
    }
    with open(os.path.join(folder, files["strix"]), "wb") as f:
        f.write(gif_bytes([frame_grid(v).resize((COLS * 10, ROWS * 10), Image.NEAREST) for v in frames], delay))
    with open(os.path.join(folder, files["native"]), "wb") as f:
        f.write(gif_bytes([frame_native(v) for v in frames], delay))
    with open(os.path.join(folder, files["preview"]), "wb") as f:
        f.write(gif_bytes([frame_preview(v) for v in frames], delay))
    with open(os.path.join(folder, "project.json"), "w", encoding="utf-8") as f:
        json.dump({"format": "anime-studio/1", "device": "Strix 68x34 (810 LEDs)", "name": name,
                   "fps": fps, "frames": [base64.b64encode(v).decode() for v in frames]}, f)
    return {"id": pid, "name": name, "folder": folder, "files": files, "delay_ms": delay}


def load_project(pid):
    with open(os.path.join(project_dir(pid), "project.json"), encoding="utf-8") as f:
        p = json.load(f)
    p["id"] = pid
    return p


def delete_project(pid):
    folder = project_dir(pid)
    if not os.path.isdir(folder):
        raise ValueError("no such project")
    os.makedirs(TRASH_DIR, exist_ok=True)
    shutil.move(folder, os.path.join(TRASH_DIR, "%s-%d" % (pid, int(time.time()))))


# ---------------------------------------------------------------- import
_sources = []


def scan_sources():
    """ASUS matrix GIFs already on this PC (this lid's and other devices')."""
    found, seen = [], set()
    local = os.environ.get("LOCALAPPDATA", "")
    pdata = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    roots = []
    for pkg in glob.glob(os.path.join(glob.escape(local), "Packages", "B9ECED6F.ArmouryCrate_*", "LocalState")):
        roots += [(os.path.join(pkg, "MatrixDeviceData"), "This lid"),
                  (os.path.join(pkg, "MatrixSyncGifData"), "Other devices"),
                  (os.path.join(pkg, "ExternalGifData"), "Imported")]
    roots += [(os.path.join(pdata, "ASUS", "ROG Live Service", "MatrixContent"), "This lid"),
              (os.path.join(pdata, "ASUS", "ROG Live Service", "MatrixSyncContent"), "Other devices"),
              (os.path.join(pdata, "ASUS", "ACStore", "UserContent"), "Other devices")]
    for root, group in roots:
        for dirpath, _dirs, names in os.walk(root):
            for fn in sorted(names):
                low = fn.lower()
                if not low.endswith((".gif", ".default")) or "thumbnail" in low:
                    continue
                path = os.path.join(dirpath, fn)
                try:
                    key = (os.path.splitext(low)[0], os.path.getsize(path))
                except OSError:
                    continue
                if key in seen:
                    continue
                seen.add(key)
                sub = os.path.basename(dirpath)
                found.append({"path": path, "name": os.path.splitext(fn)[0], "group": group, "folder": sub})
    found.sort(key=lambda s: (s["group"] != "This lid", s["group"], s["folder"], s["name"].lower()))
    return found


def decode_image(data):
    im = Image.open(io.BytesIO(data))
    n = getattr(im, "n_frames", 1)
    step = max(1, -(-n // 400))
    w, h = im.size
    exact = (w, h) == (NATIVE_W, NATIVE_H) or (w % COLS == 0 and h % ROWS == 0 and w // COLS == h // ROWS)
    frames, delays = [], []
    for idx, f in enumerate(ImageSequence.Iterator(im)):
        if idx % step:
            continue
        rgba = f.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
        bg.alpha_composite(rgba)
        g = bg.convert("L")
        if not exact and max(g.size) > 256:
            g.thumbnail((256, 256), Image.LANCZOS)
        buf = io.BytesIO()
        g.save(buf, "PNG")
        frames.append(base64.b64encode(buf.getvalue()).decode())
        delays.append((f.info.get("duration") or 40) * step)
    return {"width": w, "height": h, "frames": frames, "delays": delays, "total": n}


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "AniMeStudio/1"

    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="application/json"):
        if not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _local(self):
        if self.headers.get("Host") in HOSTS:
            return True
        self._send(403, {"error": "forbidden"})
        return False

    def do_GET(self):
        if not self._local():
            return
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path == "/":
                with open(os.path.join(APP_DIR, "index.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if u.path == "/api/library":
                return self._send(200, {"items": list_library(), "folder": LIB_DIR})
            if u.path == "/api/project":
                return self._send(200, load_project(q.get("id", [""])[0]))
            if u.path == "/api/sources":
                global _sources
                _sources = scan_sources()
                return self._send(200, [{"n": n, "name": s["name"], "group": s["group"], "folder": s["folder"]}
                                        for n, s in enumerate(_sources)])
            if u.path == "/thumb":
                p = os.path.join(project_dir(q.get("id", [""])[0]), "preview.gif")
                with open(p, "rb") as f:
                    return self._send(200, f.read(), "image/gif")
            self._send(404, {"error": "not found"})
        except Exception as e:  # noqa: BLE001 - report to the UI
            self._send(400, {"error": str(e)})

    def do_POST(self):
        data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if not self._local():
            return
        if self.headers.get("X-AniMe-Studio") != "1":  # blocks cross-site form posts
            return self._send(403, {"error": "forbidden"})
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path == "/api/save":
                return self._send(200, save_project(json.loads(data)))
            if u.path == "/api/delete":
                delete_project(json.loads(data).get("id"))
                return self._send(200, {"ok": True})
            if u.path == "/api/decode":
                if "source" in q:
                    with open(_sources[int(q["source"][0])]["path"], "rb") as f:
                        data = f.read()
                return self._send(200, decode_image(data))
            if u.path == "/api/reveal":
                pid = json.loads(data or b"{}").get("id")
                os.startfile(project_dir(pid) if pid else LIB_DIR)
                return self._send(200, {"ok": True})
            self._send(404, {"error": "not found"})
        except Exception as e:  # noqa: BLE001 - report to the UI
            self._send(400, {"error": str(e)})


def main():
    os.makedirs(LIB_DIR, exist_ok=True)
    url = "http://127.0.0.1:%d/" % PORT
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        print("AniMe Studio is already running - opening it.")
        webbrowser.open(url)
        return
    print("AniMe Studio is running at", url)
    print("Library:", LIB_DIR)
    print("Close this window (or press Ctrl+C) to stop.")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, webbrowser.open, [url]).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
