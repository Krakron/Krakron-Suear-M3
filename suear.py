"""Krakron | Suear M3 viewer for Windows. Python 3.10+, standard library only.

The camera's control messages and 16-byte fragment headers are described in
the two protocol references in README.txt. This is an independent client.
"""
import contextlib
import json
import os
import pathlib
import secrets
import select
import socket
import struct
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

VERSION = "1.0"
CAMERA = "192.168.1.1"
INFO_PORT, VIDEO_PORT = 10005, 10006
LEGACY_PORTS = (22785, 22789)
MAGIC = b"\xee\xff\xee\xff"
HEADER = struct.Struct("<4sHHBBH")
SOI, EOI = b"\xff\xd8", b"\xff\xd9"
clock = time.monotonic

# Only return profile matches and the user's camera adapter. Never return
# names of unrelated networks. PowerShell is used only for read operations.
INTERFACES = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$profiles = @()
try { $profiles = @(Get-NetConnectionProfile -ErrorAction Stop) } catch {}
$rows = @(Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred | ForEach-Object {
    $a = $_
    $suear = @($profiles | Where-Object {
        $_.InterfaceIndex -eq $a.InterfaceIndex -and $_.Name -like 'Suear*'
    }).Count -gt 0
    if (($suear -or $a.InterfaceAlias -eq 'Wi-Fi 2') -and
        $a.IPAddress -like '192.168.1.*') {
        [pscustomobject]@{
            ip = $a.IPAddress
            idx = [int]$a.InterfaceIndex
            name = $a.InterfaceAlias
            match = $suear
        }
    }
})
ConvertTo-Json -InputObject $rows -Compress
"""

class SetupIssue(Exception):
    pass


def choose_adapter(rows):
    # The home adapter may have the very same gateway as the camera.
    # Use the Suear profile if Windows reports it, else only the previously
    # confirmed Wi-Fi 2 address. Never fall back to Windows' default route.
    matches = [r for r in rows if r["match"]]
    for row in sorted(matches, key=lambda r: r["name"].casefold() != "wi-fi 2"):
        if row["ip"] != CAMERA:
            return row
    for row in rows:
        if row["name"].casefold() == "wi-fi 2" and row["ip"] == "192.168.1.100":
            return row
    raise SetupIssue("Connect Wi-Fi 2 to the Suear-M3 network, then click Retry.")


def windows_adapter():
    exe = pathlib.Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    try:
        result = subprocess.run([str(exe), "-NoLogo", "-NoProfile", "-NonInteractive",
                                 "-Command", INTERFACES], capture_output=True, timeout=13)
        if result.returncode:
            raise SetupIssue("Windows could not list the adapter addresses. Check Wi-Fi 2 and retry.")
        return choose_adapter(json.loads(result.stdout.decode("utf-8-sig") or "[]") or [])
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        raise SetupIssue("Could not read Windows network information (" + type(exc).__name__ + ").") from exc


def bind_udp(adapter, port):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        if sys.platform == "win32":
            # Winsock IP_UNICAST_IF uses an interface index in network byte order.
            s.setsockopt(socket.IPPROTO_IP, getattr(socket, "IP_UNICAST_IF", 31),
                         struct.pack("!I", adapter["idx"]))
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024 * 1024)
        s.bind((adapter["ip"], port))
        s.setblocking(False)
        return s
    except Exception:
        s.close()
        raise


def info_request(seq):
    return HEADER.pack(MAGIC, seq & 65535, 1, 1, 0, 0)


def video_request(seq, local_port=None):
    req = HEADER.pack(MAGIC, seq & 65535, 4, 1, 0, 2 if local_port else 0)
    if local_port:
        req += struct.pack("<HH", local_port, 0)
    return req


def parse_info(packet):
    if len(packet) < HEADER.size + 81:
        return None
    magic, _, op, _, error, n = HEADER.unpack_from(packet)
    data = packet[HEADER.size:]
    if magic != MAGIC or op != 1 or error or n > len(data):
        return None

    def field(start, end):
        buf = data[start:end].split(b"\0", 1)[0]
        return "".join(chr(c) for c in buf if 32 <= c <= 126).strip()

    model, fw = field(33, 65), field(65, 81)
    if not (model.upper().startswith("BK7231U-XRH-M3") or field(81, 113).lower().startswith("suear")):
        return None
    batt = None
    if len(data) >= 121:
        value = data[120] >> 1
        if value <= 100:
            batt = value
    return dict(model=model, firmware=fw, battery=batt)


class Assembler:
    """Bounded reorder buffer. Never join pieces across packet gaps or frames."""
    def __init__(self):
        self.pending = {}
        self.done = deque(maxlen=8)
        self.drops = 0
        self.starts = 0

    def feed(self, packet):
        raw = packet.startswith(SOI)
        if raw:
            end = packet.rfind(EOI)
            return packet[:end + 2] if end >= 2 else None
        if len(packet) <= 16 or packet.startswith(MAGIC):
            return None
        counter, frame, last = packet[1:4]
        payload = packet[16:]
        if frame in self.done:
            return None
        if frame not in self.pending:
            if len(self.pending) >= 6:
                self.pending.pop(next(iter(self.pending)))
                self.drops += 1
            self.pending[frame] = {"parts": {}, "start": None, "end": None, "size": 0}
        rec = self.pending[frame]
        if counter in rec["parts"]:
            return None
        if payload.startswith(SOI):
            rec["start"] = counter
            self.starts += 1
        rec["size"] += len(payload)
        if rec["size"] > 1024 * 1024:
            del self.pending[frame]
            self.drops += 1
            return None
        rec["parts"][counter] = payload
        if last == 1 or EOI in payload or (payload.startswith(b"\xd9") and packet[4]):
            rec["end"] = counter
        start, end = rec["start"], rec["end"]
        if start is None or end is None:
            return None
        count = ((end - start) & 255) + 1
        if count > len(rec["parts"]):
            return None
        try:
            data = b"".join(rec["parts"][(start + i) & 255] for i in range(count))
        except KeyError:
            return None
        eoi = data.rfind(EOI)
        if eoi < 2:
            return None
        del self.pending[frame]
        self.done.append(frame)
        return data[:eoi + 2]


class State:
    def __init__(self):
        self.stop = threading.Event()
        self.retry = threading.Event()
        self.lock = threading.Condition()
        self.frame_id = 0
        self.reset()

    def reset(self):
        with self.lock:
            self.s = dict(phase="lookup", hint="Looking for the camera Wi-Fi connection.",
                          adapter="", address="", model="", firmware="", battery=None,
                          info=0, requests=0, ack=0, error=None, packets=0, frames=0,
                          source=None, port=None, method="", dropped=0, starts=0,
                          sizes=[], listeners=[], busy=[], version=VERSION)
            self.last_frame = self.began = clock()
            self.jpeg = None
            self.history = deque(maxlen=60)
            self.lock.notify_all()

    def edit(self, **fields):
        with self.lock:
            self.s.update(fields)

    def frame(self, data):
        with self.lock:
            self.jpeg = data
            self.frame_id += 1
            self.s["frames"] += 1
            self.history.append(clock())
            self.last_frame = self.history[-1]
            self.s.update(phase="live", hint="Receiving complete images.")
            self.lock.notify_all()

    def snapshot(self):
        with self.lock:
            now = clock()
            out = self.s.copy()
            out["elapsed"] = round(now - self.began, 1)
            age = now - self.last_frame
            out["age"] = round(age, 1) if self.jpeg else None
            out["fps"] = 0
            if age < 1.5 and len(self.history) > 1:
                out["fps"] = round((len(self.history) - 1) /
                                   max(.001, self.history[-1] - self.history[0]), 1)
            if out["phase"] == "live" and age >= 1.5:
                out.update(phase="paused", hint="Video paused. Waiting for a fresh frame.")
            return out


def start_session(state, adapter, stack):
    state.edit(adapter=adapter["name"], address=adapter["ip"], phase="contact",
               hint="Checking the camera on " + adapter["name"] + ".")
    control = stack.enter_context(bind_udp(adapter, 0))
    info = None
    for seq in (1, 2, 3):
        control.sendto(info_request(seq), (CAMERA, INFO_PORT))
        deadline = clock() + 1.3
        while clock() < deadline and not state.stop.is_set() and not state.retry.is_set():
            if select.select([control], [], [], .15)[0]:
                buf, src = control.recvfrom(8192)
                if src[0] == CAMERA:
                    info = parse_info(buf)
                    if info:
                        break
        if info:
            break
        if state.stop.is_set() or state.retry.is_set():
            return
    if not info:
        raise SetupIssue("No Suear reply. Close the phone app, check Wi-Fi 2 and the camera power, then retry.")
    state.edit(**info, info=1, phase="opening", hint="Camera identified. Requesting the first picture.")
    print("Camera identified:", info["model"], info["firmware"], flush=True)
    dynamic = stack.enter_context(bind_udp(adapter, 0))
    media = [dynamic]
    busy = []
    # Bind first. Some cameras begin sending before an acknowledgment arrives.
    for port in LEGACY_PORTS:
        if port == dynamic.getsockname()[1]:
            continue
        try:
            media.append(stack.enter_context(bind_udp(adapter, port)))
        except OSError:
            busy.append(port)
    ports = {s: s.getsockname()[1] for s in media}
    state.edit(listeners=list(ports.values()), busy=busy)
    # Try an explicit destination, then older fixed-port behavior. Retain
    # every receive socket for the entire session, even during a retry.
    methods = [(dynamic, True), (dynamic, True)]
    methods.extend((s, False) for s in media[1:])
    methods.append((dynamic, False))
    methods.extend((s, True) for s in media[1:])
    readers = [control] + media
    decoders = {s: Assembler() for s in readers}
    first = clock()
    next_start = first
    next_info = first + 6.0
    next_status = first
    last_packet = last_frame = 0
    attempts = packets = acks = 0
    infos = 1
    seen = set()
    last_info = first
    selected = None
    seq += 1
    while not state.stop.is_set() and not state.retry.is_set():
        now = clock()
        if now >= next_start and (not last_frame or now - last_frame > 3.5):
            if attempts >= len(methods):
                reason = ("Video packets arrived, but no complete JPEG. Copy diagnostics for the next step."
                          if packets else "Camera replied, but no video reached this viewer. Copy diagnostics for the next step.")
                raise SetupIssue(reason)
            send_sock, register = methods[attempts]
            local = ports[send_sock]
            send_sock.sendto(video_request(seq, local if register else None), (CAMERA, VIDEO_PORT))
            seq += 1
            attempts += 1
            next_start = now + 3.6
            method = ("Registered" if register else "Legacy") + " / " + str(local)
            state.edit(requests=state.s["requests"] + 1, method=method, phase="opening",
                       hint="Requesting video. Attempt %d of %d." % (attempts, len(methods)))
        if now >= next_info:
            control.sendto(info_request(seq), (CAMERA, INFO_PORT))
            seq += 1
            next_info = now + 6
        if now >= next_status:
            if not last_frame or now - last_frame >= 1.5:
                if packets and now - last_packet < 1.5:
                    state.edit(phase="assembling", hint="Packets are arriving. Waiting for a complete picture.")
                elif now - last_info > 13:
                    state.edit(phase="paused", hint="Camera stopped answering. Check its power and Wi-Fi.")
                elif last_frame:
                    state.edit(phase="paused", hint="Video paused. Trying to restore the feed.")
                elif now - first > 3:
                    state.edit(phase="opening", hint="Camera connected. Trying alternate video requests.")
            state.edit(packets=packets, sizes=sorted(seen), dropped=sum(d.drops for d in decoders.values()),
                       starts=sum(d.starts for d in decoders.values()))
            next_status = now + .25
        ready = select.select(readers, [], [], .15)[0]
        for s in ready:
            try:
                buf, src = s.recvfrom(65535)
            except (BlockingIOError, ConnectionResetError):
                continue
            if src[0] != CAMERA:
                continue
            if buf.startswith(MAGIC):
                if len(buf) < HEADER.size:
                    continue
                _, _, op, _, err, _ = HEADER.unpack_from(buf)
                if op == 1:
                    data = parse_info(buf)
                    if data:
                        last_info = clock()
                        infos += 1
                        state.edit(**data, info=infos)
                elif op == 4:
                    acks += 1
                    state.edit(ack=acks, error=err)
                continue
            if len(buf) <= 16 or (s is control and src[1] != VIDEO_PORT):
                continue
            packets += 1
            last_packet = clock()
            if len(seen) < 8:
                seen.add(len(buf))
            if selected is None:
                state.edit(port=s.getsockname()[1], source=src[1])
            image = decoders[s].feed(buf)
            if image is not None:
                if selected is not s:
                    selected = s
                    state.edit(port=s.getsockname()[1], source=src[1])
                    print("First JPEG received on UDP", s.getsockname()[1], flush=True)
                last_frame = clock()
                attempts = 0
                next_start = last_frame + 3.6
                state.frame(image)


def camera_loop(state, find_adapter=windows_adapter):
    # This single thread owns all UDP sockets. Browsers only read State.
    while not state.stop.is_set():
        state.retry.clear()
        state.reset()
        try:
            adapter = find_adapter()
            if not state.retry.is_set() and not state.stop.is_set():
                with contextlib.ExitStack() as stack:
                    start_session(state, adapter, stack)
        except SetupIssue as exc:
            state.edit(phase="help", hint=str(exc))
        except OSError as exc:
            code = getattr(exc, "winerror", None) or exc.errno
            state.edit(phase="help", hint=f"Network error {code}. Check Wi-Fi 2 and click Retry.")
        except Exception as exc:
            state.edit(phase="help", hint=f"Viewer error ({type(exc).__name__}). Copy diagnostics.")
        while not state.stop.is_set() and not state.retry.wait(.2):
            pass


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, state, port=0):
        self.state = state
        self.root = "/" + secrets.token_urlsafe(20) + "/"
        self.page = pathlib.Path(__file__).with_name("viewer.html").read_bytes()
        super().__init__(("127.0.0.1", port), View)
        self.host = "127.0.0.1:" + str(self.server_port)
        self.url = "http://" + self.host + self.root
        self.timeout = .25


class View(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(6)

    def begin(self, mime, size=None, code=200):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                         "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        if size is not None:
            self.send_header("Content-Length", str(size))
        self.end_headers()

    def reply(self, data=b"", mime="text/plain", code=200):
        self.begin(mime, len(data), code)
        self.wfile.write(data)

    def route(self):
        path = urlsplit(self.path).path
        if self.headers.get("Host") != self.server.host or not path.startswith(self.server.root):
            return None
        if self.headers.get("Sec-Fetch-Site") not in (None, "none", "same-origin"):
            return None
        return path[len(self.server.root):]

    def do_POST(self):
        route = self.route()
        if (self.headers.get("Origin") != "http://" + self.server.host or
                self.headers.get("X-Viewer") != "1" or route not in ("retry", "stop")):
            return self.reply(code=403)
        self.reply(b"OK")
        getattr(self.server.state, route).set()

    def do_GET(self):
        state = self.server.state
        try:
            route = self.route()
            if route == "":
                return self.reply(self.server.page, "text/html; charset=utf-8")
            if route == "status":
                return self.reply(json.dumps(state.snapshot()).encode(), "application/json")
            if route == "photo":
                with state.lock:
                    data = state.jpeg if clock() - state.last_frame < 1.5 else None
                if not data:
                    return self.reply(code=503)
                return self.reply(data, "image/jpeg")
            if route != "stream":
                return self.reply(code=404)
            self.begin("multipart/x-mixed-replace; boundary=krakron-picture")
            current = -1
            while not state.stop.is_set():
                with state.lock:
                    state.lock.wait_for(lambda: (state.frame_id != current and state.jpeg is not None)
                                        or state.stop.is_set(), timeout=1)
                    if state.stop.is_set():
                        break
                    if state.frame_id == current or not state.jpeg or clock() - state.last_frame >= 1.5:
                        # Close streams with no data so idle tabs don't retain threads.
                        if state.s["phase"] == "help" or clock() - state.last_frame > 8:
                            break
                        continue
                    current = state.frame_id
                    data = state.jpeg
                head = (b"--krakron-picture\r\nContent-Type: image/jpeg\r\nContent-Length: "
                        + str(len(data)).encode() + b"\r\n\r\n")
                self.wfile.write(head + data + b"\r\n")
            self.wfile.write(b"--krakron-picture--\r\n")
        except (ConnectionError, TimeoutError, OSError):
            pass


def main():
    if sys.platform != "win32":
        print("Use this launcher on your Windows computer with Wi-Fi 2 connected to the camera.")
        return 1
    state = State()
    thread = threading.Thread(target=camera_loop, args=(state,), daemon=True)
    with LocalServer(state) as server:
        print("Krakron  /  Suear M3   |   Local viewer " + VERSION)
        print("Leave this window open. Click Stop in the viewer or press Ctrl+C here to quit.")
        print("If the browser does not open, copy this private address into it:\n")
        print(server.url + "\n", flush=True)
        thread.start()
        threading.Thread(target=webbrowser.open, args=(server.url,), daemon=True).start()
        try:
            while not state.stop.is_set():
                server.handle_request()
        except KeyboardInterrupt:
            pass
        finally:
            state.stop.set()
            with state.lock:
                state.lock.notify_all()
            thread.join(.8)
            print("Viewer stopped. Switch off the camera when done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
