#!/usr/bin/env python3
"""
Local offline HTTPS server & low-latency IMU relay for SonoBody.

Why HTTPS? Modern mobile browsers (iOS Safari, Android Chrome) require a secure
HTTPS context (or localhost) before exposing DeviceOrientationEvent gyroscope
sensors and WebRTC/camera APIs.

Usage:
  python3 serve_https.py [--port 8443]
Then open https://localhost:8443 on your computer, click "Phone Probe",
and scan the QR code with your smartphone on the same Wi-Fi/hotspot.
(On first visit, accept the local self-signed TLS certificate once.)
"""

from __future__ import annotations

import argparse
import http.server
import json
import mimetypes
import os
import socket
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Dict, List, Optional


ROOT = Path(__file__).resolve().parent
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("application/octet-stream", ".task")
mimetypes.add_type("application/javascript", ".mjs")

FALLBACK_CERT_PEM = """-----BEGIN CERTIFICATE-----
MIIDMTCCAhmgAwIBAgIULTYuaYYfq0E4tPYNLC3eZXiQDggwDQYJKoZIhvcNAQEL
BQAwKDEmMCQGA1UEAwwdU29ub1BlbHZpcyBMb2NhbCBQcm9iZSBTZXJ2ZXIwHhcN
MjYxMjA3MTQxNjM3WhcNMzYxMjA0MTQxNjM3WjAoMSYwJAYDVQQDDB1Tb25vUGVs
dmlzIExvY2FsIFByb2JlIFNlcnZlcjCCASIwDQYJKoZIhvcNAQEBBQADggEPADCC
AQoCggEBAMDDDd1wa6Vi61tcG1V+pPBl1qKdM0T2EgZCoEyV9KPTLxrMOcBtiFS1
cX8E8kZsqYYYBcYpMVqUYc8r7Usm9SEYAlHYnqwNNI+FeSSPzmV7rocPDFTAMUtq
Amtv1iHGWeNwABtvt7PIV59jB5ZkqbbI2aEBLOC3A46tH/lA8d4Mvk+hVD+59uWd
ETzEmubTXf0MiZLpI1NrBTjUNe2rXtPYeOJXYHio4F4VpkPLSjs7G5Xp4duritvn
tirgTueOQcjl5+NGdtPsoHwbH707WM3IsNpFmQrn6ezjsRRM9PsboNy9dN0t9wYM
u1LpCpBMFEpehNqtx/kr8HuKWhEZ9JkCAwEAAaNTMFEwHQYDVR0OBBYEFI9N+S4z
nwxsVkSDeaVYSvPrXPDWMB8GA1UdIwQYMBaAFI9N+S4znwxsVkSDeaVYSvPrXPDW
MA8GA1UdEwEB/wQFMAMBAf8wDQYJKoZIhvcNAQELBQADggEBAF6j7EIyXJqMxROA
whhR17qYwLsUSJXlfBsN9+T+uCUxm5PvKmeixZ2YGc5LLLF/L8MgecHe3YJ1CXVW
tnulR4/rtqwwcMr8voKpVYFSh8IY4unpD22DHFn9/Q6vl1ApDoMJGmgtHS2cuR7s
aqnnDSxYNFAxjJ7TXe1XcANhlhFkoKZdgFZJAnD3P5HKespdQhVABOLtzu2YUCcd
PdlzwQ9PmmysZfOpIEOyuMMPGZ1zD2ziv6Cf6Fgikysc/gIdYkyK3u5fT2SAuzzU
/52yDE/GrF+CmjeIlDIknfZGQ/Xmz1rUK6zDVjmCkVs7wwVqOp35scbINkpxyINH
YkROFm4=
-----END CERTIFICATE-----
"""

FALLBACK_KEY_PEM = """-----BEGIN PRIVATE KEY-----
MIIEvAIBADANBgkqhkiG9w0BAQEFAASCBKYwggSiAgEAAoIBAQDAww3dcGulYutb
XBtVfqTwZdainTNE9hIGQqBMlfSj0y8azDnAbYhUtXF/BPJGbKmGGAXGKTFalGHP
K+1LJvUhGAJR2J6sDTSPhXkkj85le66HDwxUwDFLagJrb9YhxlnjcAAbb7ezyFef
YweWZKm2yNmhASzgtwOOrR/5QPHeDL5PoVQ/ufblnRE8xJrm0139DImS6SNTawU4
1DXtq17T2HjiV2B4qOBeFaZDy0o7OxuV6eHbq4rb57Yq4E7njkHI5efjRnbT7KB8
Gx+9O1jNyLDaRZkK5+ns47EUTPT7G6DcvXTdLfcGDLtS6QqQTBRKXoTarcf5K/B7
iloRGfSZAgMBAAECggEABn9hQnG3xp+TYHd19bLWZ/mi0lekZ3Tc9whp+jd6OkdT
/VUByFnY10Zsme90NoCS9wQjfx2/kGRTsCEriYyCzpMpttrG9r3L7QQjX+vOmdyh
P+O3bigN6C6LW7FkanUcABEq4p1NCj9BUkwdcK5jL7ODkjDloTCCGMvaXnNqOpga
DsxGvtsDI0ArwYqklL3axhi0FYpkZcmL11X1lyNLYoLpfcx6RaTq4aUASNgHHt7U
TpexjLrN7glrNzGoLnu1StgoZj3Gl3SAuuMKxoWwLg6mMRCOXg3CppH5dx2UeZoF
twPjiw72Ab/qma5/q01GyQPPrsenkEuQr6oACf9/5QKBgQD8tq/fkfFCjMCij8/d
LY5Ayk/ksXvNNFKtL3H94mYH+mwGAjhpP3wSwjfPzRV5QkQGGAdnXIMmvAb6tSOa
GHUmugzc/syIjC6c8vxnj2KTlEMLq4LGB6DNzqzuvr++0cBL0N0c7T4TLgzewmDB
jgzjGuqm5ek3bzZrjH5+j88fVQKBgQDDRMfwgIjZXcu/l33xFgnTQeuaBXL0pouJ
z1+vsgEAmsEDw44WB7uRtdrO4xu3KsJ6F5irNb/y5CcxjJKgOSxxY7r0cHKqf6dP
7aafy2yT3v/P1hXTYo17QwWCK2oOHXIkJsUkKfg3wrxBrbHVnqnP0k7ZIdpl26m5
niquAiaYNQKBgF16bh/y6h1F11PKgoc7/Ky2qUrc5ACJ5DMvo6jYAAnfdenbFGbK
FukRcnepUtIh0uu2I7b2H4VKdAJ00pCDj4Idu/hbP+kagXuI3hiojzwr0YkVjjAW
TkMSuiEt6dt51vm0brXug9GwbQ5RNF0kYFv5bucBkHzy5FxwAbJrG6BpAoGAKa4z
02VMUMGRrSrECkL/A+YNSUoieJBYNqlaLmGbjyp5SrliSdeKtRaRRxn5H4b0DiWd
Q+ZsO4dxykTMQ4EQuH9mN6kNANHQv+HlcDR2z7WI+y8iZ4Wg14+9zERCFhM4+vh/
mjGPNy/NCWPvEr8UVjT4+aYdPSK/PszBJXV2EYUCgYAGl+xtWeaT30OrRht+pDdY
gKTqiOXrIpr9MlfK7HFgVII0m/ZevR4rhlN3qKred7ougcU5uzR4Q6AUX1leALoC
dPomoJA7z+sokMA+HLhlZNK1u9QbN3lf2IXicu1mj7tX37O2S4nnEdGxioYYaN2G
/FvAvLKOntZlvuwBcvFPdA==
-----END PRIVATE KEY-----
"""


def detect_lan_ips() -> List[str]:
    ips: List[str] = []
    # Primary route IP without sending packets
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            ips.append(ip)
    except OSError:
        pass
    try:
        host = socket.gethostname()
        for info in socket.getaddrinfo(host, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return ips or ["127.0.0.1"]


def ensure_self_signed_cert(cert_dir: Path, ips: List[str]) -> tuple[Path, Path]:
    cert_dir.mkdir(parents=True, exist_ok=True)
    cert_path = cert_dir / "https_cert.pem"
    key_path = cert_dir / "https_key.pem"
    meta_path = cert_dir / "https_san.txt"
    san_entries = ["DNS:localhost", "IP:127.0.0.1"] + [f"IP:{ip}" for ip in ips if ip != "127.0.0.1"]
    san_line = ",".join(san_entries)

    if cert_path.exists() and key_path.exists() and meta_path.exists():
        if meta_path.read_text(encoding="utf-8").strip() == san_line:
            return cert_path, key_path

    cfg = (
        "[req]\n"
        "distinguished_name = dn\n"
        "x509_extensions = v3_req\n"
        "prompt = no\n"
        "[dn]\n"
        "CN = SonoPelvis Local Probe Server\n"
        "[v3_req]\n"
        f"subjectAltName = {san_line}\n"
        "basicConstraints = CA:FALSE\n"
        "keyUsage = digitalSignature, keyEncipherment\n"
        "extendedKeyUsage = serverAuth\n"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".cnf", delete=False) as tf:
        tf.write(cfg)
        cfg_file = tf.name
    try:
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-days",
                "365",
                "-keyout",
                str(key_path),
                "-out",
                str(cert_path),
                "-config",
                cfg_file,
                "-extensions",
                "v3_req",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        meta_path.write_text(san_line, encoding="utf-8")
    except (FileNotFoundError, subprocess.CalledProcessError, OSError):
        cert_path.write_text(FALLBACK_CERT_PEM, encoding="utf-8")
        key_path.write_text(FALLBACK_KEY_PEM, encoding="utf-8")
        meta_path.write_text(san_line, encoding="utf-8")
    finally:
        try:
            os.unlink(cfg_file)
        except OSError:
            pass
    return cert_path, key_path


class RoomRelay:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.conds: Dict[str, threading.Condition] = {}
        self.latest: Dict[str, tuple[int, str]] = {}
        self.seq = 0

    def _cond_for(self, room: str) -> threading.Condition:
        with self.lock:
            c = self.conds.get(room)
            if c is None:
                c = threading.Condition(self.lock)
                self.conds[room] = c
            return c

    def publish(self, room: str, payload: str) -> int:
        c = self._cond_for(room)
        with c:
            self.seq += 1
            s = self.seq
            self.latest[room] = (s, payload)
            c.notify_all()
            return s

    def get_latest(self, room: str) -> Optional[str]:
        with self.lock:
            item = self.latest.get(room)
            return item[1] if item else None

    def wait_next(self, room: str, last_seq: int, timeout: float = 15.0) -> tuple[int, Optional[str]]:
        c = self._cond_for(room)
        with c:
            cur = self.latest.get(room)
            if cur is not None and cur[0] > last_seq:
                return cur
            c.wait(timeout=timeout)
            cur = self.latest.get(room)
            if cur is not None and cur[0] > last_seq:
                return cur
            return last_seq, None


def resolve_web_root() -> tuple[Path, str]:
    """Serve dist/sonobody.html, dist/index.html, local sonobody*.html, or any standalone .html."""
    dist_dir = ROOT / "dist"
    if (dist_dir / "sonobody.html").is_file():
        return dist_dir, "sonobody.html"
    if (dist_dir / "index.html").is_file():
        return dist_dir, "index.html"
    if (ROOT / "sonobody.html").is_file():
        return ROOT, "sonobody.html"
    candidates = sorted(ROOT.glob("sonobody*.html"), key=lambda p: p.stat().st_mtime, reverse=True)
    if candidates:
        return ROOT, candidates[0].name
    any_html = sorted(ROOT.glob("*.html"), key=lambda p: p.stat().st_mtime, reverse=True)
    if any_html:
        return ROOT, any_html[0].name
    return ROOT, "index.html"


def make_handler(relay: RoomRelay, web_root: Path, entry_file: str, lan_urls: List[str], port: int):
    class SonoHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            pass

        def _send_json(self, obj: object, status: int = 200) -> None:
            data = json.dumps(obj).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/api/imu":
                self._send_json({"error": "Not found"}, 404)
                return
            qs = urllib.parse.parse_qs(parsed.query)
            room = (qs.get("room") or ["DEFAULT"])[0][:24]
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                length = 0
            if length <= 0 or length > 8192:
                self._send_json({"error": "Invalid body"}, 400)
                return
            raw = self.rfile.read(length).decode("utf-8", errors="replace")
            try:
                json.loads(raw)
            except json.JSONDecodeError:
                self._send_json({"error": "Invalid JSON"}, 400)
                return
            seq = relay.publish(room, raw)
            self._send_json({"ok": True, "seq": seq})

        def _serve_static(self, raw_path: str, head_only: bool) -> None:
            rel = urllib.parse.unquote(raw_path.lstrip("/"))
            if not rel:
                rel = entry_file
            target = (web_root / rel).resolve()
            if not str(target).startswith(str(web_root.resolve())) or not target.is_file():
                alt = (ROOT / "public" / rel).resolve()
                if str(alt).startswith(str((ROOT / "public").resolve())) and alt.is_file():
                    target = alt
                else:
                    msg = b"Not found"
                    self.send_response(404)
                    self.send_header("Content-Length", str(len(msg)))
                    self.end_headers()
                    if not head_only:
                        self.wfile.write(msg)
                    return

            ctype, _ = mimetypes.guess_type(str(target))
            size = target.stat().st_size
            self.send_response(200)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            if not head_only:
                data = target.read_bytes()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

        def do_HEAD(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path in ("/api/info", "/api/imu", "/api/stream"):
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._serve_static(parsed.path, head_only=True)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)

            if parsed.path == "/api/info":
                self._send_json({"ok": True, "port": port, "lanUrls": lan_urls, "entry": entry_file})
                return

            if parsed.path == "/api/imu":
                room = (qs.get("room") or ["DEFAULT"])[0][:24]
                latest = relay.get_latest(room)
                body = (latest or "{}").encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return

            if parsed.path == "/api/stream":
                room = (qs.get("room") or ["DEFAULT"])[0][:24]
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()
                last_seq = 0
                try:
                    while True:
                        seq, payload = relay.wait_next(room, last_seq, timeout=12.0)
                        if payload is not None:
                            last_seq = seq
                            msg = f"data: {payload}\n\n".encode("utf-8")
                        else:
                            msg = b": keepalive\n\n"
                        self.wfile.write(msg)
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return

            self._serve_static(parsed.path, head_only=False)

    return SonoHandler


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    ssl_ctx: Optional[ssl.SSLContext] = None

    def process_request_thread(self, request, client_address) -> None:
        if self.ssl_ctx is not None:
            try:
                request = self.ssl_ctx.wrap_socket(request, server_side=True)
            except (ssl.SSLError, OSError):
                self.shutdown_request(request)
                return
        super().process_request_thread(request, client_address)

    def handle_error(self, request, client_address) -> None:
        exc = sys.exc_info()[1]
        if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, ssl.SSLError, EOFError)):
            return
        super().handle_error(request, client_address)


def main() -> None:
    parser = argparse.ArgumentParser(description="SonoBody offline HTTPS + IMU relay server")
    parser.add_argument("--port", type=int, default=8443, help="HTTPS port (default: 8443)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open desktop browser")
    args = parser.parse_args()

    ips = detect_lan_ips()
    cert_path, key_path = ensure_self_signed_cert(ROOT / ".cache", ips)
    web_root, entry_file = resolve_web_root()
    lan_urls = [f"https://{ip}:{args.port}" for ip in ips]

    relay = RoomRelay()
    handler = make_handler(relay, web_root, entry_file, lan_urls, args.port)
    srv = ThreadingHTTPServer(("0.0.0.0", args.port), handler)

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
    srv.ssl_ctx = ctx

    host_url = f"https://localhost:{args.port}"
    print(f"[SonoBody HTTPS] Serving {web_root / entry_file}")
    print(f"[SonoBody HTTPS] 1. Open on computer: {host_url}  (click Advanced -> Proceed once)")
    for u in lan_urls:
        print(f"[SonoBody HTTPS] 2. Phone Wi-Fi URL:  {u}/?controller=1")
    print("[SonoBody HTTPS] 3. Click 'Phone Probe' on computer and scan the Wi-Fi QR code with your phone.")
    print("[SonoBody HTTPS] Ctrl+C to stop.")
    if not args.no_browser and sys.stdout.isatty():
        threading.Timer(0.5, lambda: webbrowser.open(host_url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[SonoBody HTTPS] Stopped.")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
