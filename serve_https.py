#!/usr/bin/env python3
"""
Local offline HTTPS server & low-latency IMU/WebXR relay for SonoBody v4.0.

Why HTTPS? Modern mobile browsers (iOS Safari, Android Chrome) require a secure
HTTPS context (or localhost) before exposing DeviceOrientationEvent /
RelativeOrientationSensor gyroscope APIs, WebXR ARCore sessions, and camera QR
scanning.

Security:
  - Generates unique per-installation self-signed TLS certificates on demand in
    user-local ~/.config/sonobody/certs/ (or --cert-dir) via `openssl` with
    strict 0600 private-key permissions. Zero private keys or certificates are
    bundled in the repository.
  - Supports short-lived room-scoped session tokens (/api/session,
    /api/info?room=...&issue_token=1, or --require-token) validated via
    constant-time comparison on /api/imu and /api/stream.

Usage:
  python3 serve_https.py [--port 8443] [--cert-dir ~/.config/sonobody/certs]
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import http.server
import json
import mimetypes
import os
import re
import secrets
import shutil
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

ROOM_RE = re.compile(r"[^A-Za-z0-9_-]")
DEFAULT_TOKEN_TTL_SEC = 4 * 3600


class CertificateGenerationError(RuntimeError):
    """Raised when OpenSSL is unavailable or TLS certificate creation fails."""


def default_cert_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "sonobody" / "certs"


def sanitize_room(raw: Optional[str]) -> str:
    cleaned = ROOM_RE.sub("", (raw or "").strip()).upper()[:24]
    return cleaned or "DEFAULT"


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


def _cert_still_valid(cert_path: Path, openssl_bin: Optional[str]) -> bool:
    if not openssl_bin:
        return True
    try:
        res = subprocess.run(
            [openssl_bin, "x509", "-checkend", "86400", "-noout", "-in", str(cert_path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return res.returncode == 0
    except OSError:
        return False


def cert_sha256_fingerprint(cert_path: Path) -> str:
    try:
        pem = cert_path.read_text(encoding="utf-8")
        der = ssl.PEM_cert_to_DER_cert(pem)
        digest = hashlib.sha256(der).hexdigest().upper()
        return ":".join(digest[i : i + 2] for i in range(0, len(digest), 2))
    except (OSError, ValueError):
        return "unavailable"


def ensure_self_signed_cert(
    cert_dir: Path,
    ips: List[str],
    force_regen: bool = False,
) -> tuple[Path, Path]:
    cert_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(cert_dir, 0o700)
    except OSError:
        pass

    cert_path = cert_dir / "https_cert.pem"
    key_path = cert_dir / "https_key.pem"
    meta_path = cert_dir / "https_san.txt"
    san_entries = ["DNS:localhost", "IP:127.0.0.1"] + [f"IP:{ip}" for ip in ips if ip != "127.0.0.1"]
    san_line = ",".join(san_entries)

    openssl_bin = shutil.which("openssl")

    if (
        not force_regen
        and cert_path.is_file()
        and key_path.is_file()
        and meta_path.is_file()
        and meta_path.read_text(encoding="utf-8").strip() == san_line
        and _cert_still_valid(cert_path, openssl_bin)
    ):
        try:
            os.chmod(key_path, 0o600)
            os.chmod(cert_path, 0o644)
        except OSError:
            pass
        return cert_path, key_path

    if not openssl_bin:
        raise CertificateGenerationError(
            "OpenSSL ('openssl') is required to generate a unique per-installation TLS certificate, "
            "but was not found on PATH.\n"
            "Install OpenSSL (e.g., `sudo apt install openssl` or `brew install openssl`) "
            f"or place valid `https_cert.pem` + `https_key.pem` in `{cert_dir}`."
        )

    cfg = (
        "[req]\n"
        "distinguished_name = dn\n"
        "x509_extensions = v3_req\n"
        "prompt = no\n"
        "[dn]\n"
        "CN = SonoBody Local Probe Server\n"
        "[v3_req]\n"
        f"subjectAltName = {san_line}\n"
        "basicConstraints = CA:FALSE\n"
        "keyUsage = digitalSignature, keyEncipherment\n"
        "extendedKeyUsage = serverAuth\n"
    )

    tmp_key_fd, tmp_key_str = tempfile.mkstemp(prefix="https_key_", suffix=".pem", dir=str(cert_dir))
    os.close(tmp_key_fd)
    tmp_key = Path(tmp_key_str)
    tmp_cert_fd, tmp_cert_str = tempfile.mkstemp(prefix="https_cert_", suffix=".pem", dir=str(cert_dir))
    os.close(tmp_cert_fd)
    tmp_cert = Path(tmp_cert_str)
    try:
        os.chmod(tmp_key, 0o600)
    except OSError:
        pass

    with tempfile.NamedTemporaryFile("w", suffix=".cnf", delete=False, encoding="utf-8") as tf:
        tf.write(cfg)
        cfg_file = tf.name

    try:
        proc = subprocess.run(
            [
                openssl_bin,
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-days",
                "365",
                "-keyout",
                str(tmp_key),
                "-out",
                str(tmp_cert),
                "-config",
                cfg_file,
                "-extensions",
                "v3_req",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0 or not tmp_key.is_file() or not tmp_cert.is_file():
            err_detail = (proc.stderr or proc.stdout or "").strip()
            raise CertificateGenerationError(
                f"OpenSSL certificate generation failed (exit {proc.returncode}): {err_detail or 'unknown error'}"
            )
        try:
            os.chmod(tmp_key, 0o600)
            os.chmod(tmp_cert, 0o644)
        except OSError:
            pass
        os.replace(tmp_key, key_path)
        os.replace(tmp_cert, cert_path)
        try:
            os.chmod(key_path, 0o600)
            os.chmod(cert_path, 0o644)
        except OSError:
            pass
        meta_path.write_text(san_line + "\n", encoding="utf-8")
    except OSError as exc:
        raise CertificateGenerationError(f"Failed executing OpenSSL certificate generation: {exc}") from exc
    finally:
        for p in (cfg_file, tmp_key, tmp_cert):
            try:
                Path(p).unlink(missing_ok=True)
            except OSError:
                pass

    return cert_path, key_path


class RoomRelay:
    def __init__(self, default_ttl_sec: float = DEFAULT_TOKEN_TTL_SEC) -> None:
        self.lock = threading.Lock()
        self.conds: Dict[str, threading.Condition] = {}
        self.latest: Dict[str, tuple[int, str, float]] = {}
        self.room_tokens: Dict[str, Dict[str, float]] = {}
        self.token_protected_rooms: set[str] = set()
        self.host_cmds: Dict[str, List[tuple[int, dict, float]]] = {}
        self.host_last_seen: Dict[str, float] = {}
        self.host_cmd_ttl_sec = 30.0
        self.host_presence_ttl_sec = 10.0
        self.seq = 0
        self.default_ttl_sec = max(60.0, float(default_ttl_sec))

    def _cond_for(self, room: str) -> threading.Condition:
        with self.lock:
            c = self.conds.get(room)
            if c is None:
                c = threading.Condition(self.lock)
                self.conds[room] = c
            return c

    def _prune_tokens_locked(self, room: str, now_mono: float) -> None:
        toks = self.room_tokens.get(room)
        if not toks:
            return
        expired = [t for t, exp in toks.items() if exp <= now_mono]
        for t in expired:
            del toks[t]

    def _prune_host_cmds_locked(self, room: str, now_mono: float) -> None:
        cmds = self.host_cmds.get(room)
        if not cmds:
            return
        cutoff = now_mono - self.host_cmd_ttl_sec
        kept = [item for item in cmds if item[2] >= cutoff]
        if kept:
            self.host_cmds[room] = kept[-32:]
        else:
            self.host_cmds.pop(room, None)

    def _prune_stale_rooms_locked(self, now_mono: float, keep_room: str) -> None:
        if len(self.latest) <= 128 and len(self.conds) <= 128 and len(self.host_last_seen) <= 128:
            return
        cutoff = now_mono - 3600.0
        all_rooms = (
            set(self.latest.keys())
            | set(self.conds.keys())
            | set(self.room_tokens.keys())
            | set(self.token_protected_rooms)
            | set(self.host_cmds.keys())
            | set(self.host_last_seen.keys())
        )
        for k in all_rooms:
            if k == keep_room:
                continue
            last_imu = self.latest[k][2] if k in self.latest else -1e9
            last_host = self.host_last_seen.get(k, -1e9)
            if max(last_imu, last_host) < cutoff:
                self.latest.pop(k, None)
                self.conds.pop(k, None)
                self.room_tokens.pop(k, None)
                self.token_protected_rooms.discard(k)
                self.host_cmds.pop(k, None)
                self.host_last_seen.pop(k, None)

    def issue_token(self, room: str, ttl_sec: Optional[float] = None) -> tuple[str, float]:
        clean_room = sanitize_room(room)
        ttl = max(30.0, float(ttl_sec if ttl_sec is not None else self.default_ttl_sec))
        token = secrets.token_urlsafe(24)
        now_mono = time.monotonic()
        expires_at = now_mono + ttl
        with self.lock:
            self._prune_tokens_locked(clean_room, now_mono)
            toks = self.room_tokens.setdefault(clean_room, {})
            # Keep at most 8 concurrent tokens per room to bound memory
            if len(toks) >= 8:
                oldest = min(toks.items(), key=lambda kv: kv[1])[0]
                del toks[oldest]
            toks[token] = expires_at
            self.token_protected_rooms.add(clean_room)
        return token, ttl

    def validate_token(
        self,
        room: str,
        provided_token: Optional[str],
        require_token: bool = False,
    ) -> tuple[bool, str]:
        clean_room = sanitize_room(room)
        now_mono = time.monotonic()
        with self.lock:
            self._prune_tokens_locked(clean_room, now_mono)
            toks = self.room_tokens.get(clean_room, {})
            room_protected = require_token or (clean_room in self.token_protected_rooms)
            if provided_token:
                matched = False
                for active_tok, exp in toks.items():
                    if exp > now_mono and hmac.compare_digest(provided_token, active_tok):
                        matched = True
                        break
                if matched:
                    return True, "ok"
                return False, "Invalid or expired session token"
            if room_protected:
                return False, "Missing session token for room"
            return True, "ok"

    def record_host_presence(self, room: str) -> None:
        clean_room = sanitize_room(room)
        now_mono = time.monotonic()
        with self.lock:
            self.host_last_seen[clean_room] = now_mono

    def enqueue_host_cmd(self, room: str, cmd: dict) -> int:
        clean_room = sanitize_room(room)
        now_mono = time.monotonic()
        with self.lock:
            self.seq += 1
            s = self.seq
            self.host_last_seen[clean_room] = now_mono
            self._prune_host_cmds_locked(clean_room, now_mono)
            queue = self.host_cmds.setdefault(clean_room, [])
            if cmd.get("type") == "host_heartbeat":
                queue[:] = [item for item in queue if item[1].get("type") != "host_heartbeat"]
            queue.append((s, cmd, now_mono))
            if len(queue) > 32:
                del queue[:-32]
            self._prune_stale_rooms_locked(now_mono, clean_room)
            return s

    def drain_host_cmds(self, room: str) -> tuple[bool, List[dict]]:
        clean_room = sanitize_room(room)
        now_mono = time.monotonic()
        with self.lock:
            self._prune_host_cmds_locked(clean_room, now_mono)
            raw_queue = self.host_cmds.pop(clean_room, [])
            last_host = self.host_last_seen.get(clean_room)
            host_present = last_host is not None and (now_mono - last_host) <= self.host_presence_ttl_sec
            return host_present, [item[1] for item in raw_queue]

    def publish(self, room: str, payload: str) -> int:
        clean_room = sanitize_room(room)
        c = self._cond_for(clean_room)
        now_mono = time.monotonic()
        with c:
            self.seq += 1
            s = self.seq
            self.latest[clean_room] = (s, payload, now_mono)
            self._prune_stale_rooms_locked(now_mono, clean_room)
            c.notify_all()
            return s

    def get_latest(self, room: str) -> Optional[str]:
        clean_room = sanitize_room(room)
        with self.lock:
            item = self.latest.get(clean_room)
            return item[1] if item else None

    def wait_next(self, room: str, last_seq: int, timeout: float = 15.0) -> tuple[int, Optional[str]]:
        clean_room = sanitize_room(room)
        c = self._cond_for(clean_room)
        with c:
            cur = self.latest.get(clean_room)
            if cur is not None and cur[0] > last_seq:
                return cur[0], cur[1]
            c.wait(timeout=timeout)
            cur = self.latest.get(clean_room)
            if cur is not None and cur[0] > last_seq:
                return cur[0], cur[1]
            return last_seq, None


def resolve_web_root(override_root: Optional[Path] = None) -> tuple[Path, str]:
    """Serve dist/index.html, dist/sonobody.html, local sonobody*.html, or root index.html."""
    if override_root is not None:
        r = override_root.resolve()
        if (r / "index.html").is_file():
            return r, "index.html"
        if (r / "sonobody.html").is_file():
            return r, "sonobody.html"
        return r, "index.html"
    dist_dir = ROOT / "dist"
    if (dist_dir / "index.html").is_file():
        return dist_dir, "index.html"
    if (dist_dir / "sonobody.html").is_file():
        return dist_dir, "sonobody.html"
    if (ROOT / "sonobody.html").is_file():
        return ROOT, "sonobody.html"
    candidates = sorted(ROOT.glob("sonobody*.html"), key=lambda p: p.stat().st_mtime, reverse=True)
    if candidates:
        return ROOT, candidates[0].name
    any_html = sorted(ROOT.glob("*.html"), key=lambda p: p.stat().st_mtime, reverse=True)
    if any_html:
        return ROOT, any_html[0].name
    return ROOT, "index.html"


def make_handler(
    relay: RoomRelay,
    web_root: Path,
    entry_file: str,
    lan_urls: List[str],
    port: int,
    require_token: bool = False,
):
    resolved_web_root = web_root.resolve()
    resolved_public_root = (ROOT / "public").resolve()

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

        def _extract_token(self, qs: Dict[str, List[str]], body_obj: Optional[dict] = None) -> Optional[str]:
            hdr = self.headers.get("X-SonoBody-Token")
            if hdr and hdr.strip():
                return hdr.strip()
            q_tok = (qs.get("token") or [""])[0].strip()
            if q_tok:
                return q_tok
            if isinstance(body_obj, dict) and isinstance(body_obj.get("token"), str):
                bt = body_obj["token"].strip()
                if bt:
                    return bt
            return None

        def do_POST(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)

            if parsed.path == "/api/session":
                try:
                    length = int(self.headers.get("Content-Length") or "0")
                except ValueError:
                    length = 0
                body_room: Optional[str] = None
                if 0 < length <= 4096:
                    raw = self.rfile.read(length).decode("utf-8", errors="replace")
                    try:
                        obj = json.loads(raw)
                        if isinstance(obj, dict) and isinstance(obj.get("room"), str):
                            body_room = obj["room"]
                    except json.JSONDecodeError:
                        self._send_json({"error": "Invalid JSON"}, 400)
                        return
                room = sanitize_room((qs.get("room") or [body_room or "DEFAULT"])[0])
                token, ttl = relay.issue_token(room)
                self._send_json({"ok": True, "room": room, "token": token, "expiresInSec": int(ttl)})
                return

            if parsed.path == "/api/host_cmd":
                room = sanitize_room((qs.get("room") or ["DEFAULT"])[0])
                try:
                    length = int(self.headers.get("Content-Length") or "0")
                except ValueError:
                    length = 0
                if length <= 0 or length > 16384:
                    self._send_json({"error": "Invalid body"}, 400)
                    return
                raw = self.rfile.read(length).decode("utf-8", errors="replace")
                try:
                    body_obj = json.loads(raw)
                except json.JSONDecodeError:
                    self._send_json({"error": "Invalid JSON"}, 400)
                    return
                if not isinstance(body_obj, dict):
                    self._send_json({"error": "JSON object required"}, 400)
                    return
                pkt_room = body_obj.get("room")
                if isinstance(pkt_room, str) and pkt_room.strip() and sanitize_room(pkt_room) != room:
                    self._send_json({"error": "Room mismatch"}, 403)
                    return
                token = self._extract_token(qs, body_obj)
                ok, reason = relay.validate_token(room, token, require_token=require_token)
                if not ok:
                    self._send_json({"error": reason}, 403)
                    return
                cmd_type = body_obj.get("type")
                if cmd_type not in ("hello_ack", "cal_guide", "host_cal_guide", "recalibrate_required", "host_heartbeat"):
                    self._send_json({"error": "Unsupported host command type"}, 400)
                    return
                seq = relay.enqueue_host_cmd(room, body_obj)
                self._send_json({"ok": True, "seq": seq, "room": room})
                return

            if parsed.path != "/api/imu":
                self._send_json({"error": "Not found"}, 404)
                return

            room = sanitize_room((qs.get("room") or ["DEFAULT"])[0])
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                length = 0
            if length <= 0 or length > 16384:
                self._send_json({"error": "Invalid body"}, 400)
                return
            raw = self.rfile.read(length).decode("utf-8", errors="replace")
            try:
                body_obj = json.loads(raw)
            except json.JSONDecodeError:
                self._send_json({"error": "Invalid JSON"}, 400)
                return
            if not isinstance(body_obj, dict):
                self._send_json({"error": "JSON object required"}, 400)
                return
            pkt_room = body_obj.get("room")
            if isinstance(pkt_room, str) and pkt_room.strip() and sanitize_room(pkt_room) != room:
                self._send_json({"error": "Room mismatch"}, 403)
                return

            token = self._extract_token(qs, body_obj)
            ok, reason = relay.validate_token(room, token, require_token=require_token)
            if not ok:
                self._send_json({"error": reason}, 403)
                return

            seq = relay.publish(room, raw)
            host_present, cmds = relay.drain_host_cmds(room)
            self._send_json({"ok": True, "seq": seq, "room": room, "hostPresent": host_present, "cmds": cmds})

        def _serve_static(self, raw_path: str, head_only: bool) -> None:
            rel = urllib.parse.unquote(raw_path.lstrip("/"))
            if not rel:
                rel = entry_file
            target = (resolved_web_root / rel).resolve()
            if not target.is_relative_to(resolved_web_root) or not target.is_file():
                alt = (resolved_public_root / rel).resolve()
                if alt.is_relative_to(resolved_public_root) and alt.is_file():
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
                try:
                    with target.open("rb") as f:
                        shutil.copyfileobj(f, self.wfile, length=65536)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

        def do_HEAD(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path in ("/api/info", "/api/imu", "/api/host_cmd", "/api/stream", "/api/session"):
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._serve_static(parsed.path, head_only=True)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)

            if parsed.path == "/api/info":
                payload: Dict[str, object] = {
                    "ok": True,
                    "port": port,
                    "lanUrls": lan_urls,
                    "entry": entry_file,
                    "protocolVersion": 4,
                    "tokenRequired": require_token,
                }
                if "room" in qs and (qs.get("issue_token") or ["0"])[0] == "1":
                    room = sanitize_room((qs.get("room") or ["DEFAULT"])[0])
                    tok, ttl = relay.issue_token(room)
                    payload["room"] = room
                    payload["token"] = tok
                    payload["expiresInSec"] = int(ttl)
                self._send_json(payload)
                return

            if parsed.path == "/api/imu":
                room = sanitize_room((qs.get("room") or ["DEFAULT"])[0])
                token = self._extract_token(qs)
                ok, reason = relay.validate_token(room, token, require_token=require_token)
                if not ok:
                    self._send_json({"error": reason}, 403)
                    return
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
                room = sanitize_room((qs.get("room") or ["DEFAULT"])[0])
                token = self._extract_token(qs)
                ok, reason = relay.validate_token(room, token, require_token=require_token)
                if not ok:
                    self._send_json({"error": reason}, 403)
                    return
                relay.record_host_presence(room)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()
                last_seq = 0
                try:
                    while True:
                        ok, _ = relay.validate_token(room, token, require_token=require_token)
                        if not ok:
                            return
                        relay.record_host_presence(room)
                        seq, payload = relay.wait_next(room, last_seq, timeout=12.0)
                        ok, _ = relay.validate_token(room, token, require_token=require_token)
                        if not ok:
                            return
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


def print_cert_trust_help(cert_path: Path, key_path: Path, fingerprint: str) -> None:
    print(f"[SonoBody HTTPS] Per-install TLS cert: {cert_path}")
    print(f"[SonoBody HTTPS] Private key (0600):   {key_path}")
    print(f"[SonoBody HTTPS] Cert SHA-256:         {fingerprint}")
    print("[SonoBody HTTPS] Trust help:")
    print("  - Desktop & Phone browsers show a one-time local cert warning for self-signed HTTPS;")
    print("    verify the SHA-256 fingerprint above and accept ('Advanced -> Proceed' once).")
    print("  - For seamless Service Worker / WebXR offline caching, you may also import")
    print(f"    {cert_path} into your OS/browser local certificate trust store (never share {key_path.name}).")


def main() -> None:
    parser = argparse.ArgumentParser(description="SonoBody v4.0 offline HTTPS + IMU/WebXR relay server")
    parser.add_argument("--port", type=int, default=8443, help="HTTPS port (default: 8443)")
    parser.add_argument(
        "--cert-dir",
        type=Path,
        default=default_cert_dir(),
        help="Directory for per-installation TLS certs (default: ~/.config/sonobody/certs)",
    )
    parser.add_argument("--root", type=Path, default=None, help="Override static web root directory")
    parser.add_argument("--require-token", action="store_true", help="Require room session tokens on all /api/imu & /api/stream calls")
    parser.add_argument("--token-ttl-sec", type=float, default=DEFAULT_TOKEN_TTL_SEC, help="Session token lifetime in seconds (default: 14400)")
    parser.add_argument("--regen-cert", action="store_true", help="Force regeneration of the local TLS certificate")
    parser.add_argument("--init-certs-only", action="store_true", help="Generate/verify TLS certs and exit without starting server")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open desktop browser")
    args = parser.parse_args()

    ips = detect_lan_ips()
    try:
        cert_path, key_path = ensure_self_signed_cert(args.cert_dir, ips, force_regen=args.regen_cert)
    except CertificateGenerationError as exc:
        print(f"[SonoBody HTTPS ERROR] {exc}", file=sys.stderr)
        sys.exit(1)

    fingerprint = cert_sha256_fingerprint(cert_path)
    print_cert_trust_help(cert_path, key_path, fingerprint)

    if args.init_certs_only:
        return

    web_root, entry_file = resolve_web_root(args.root)
    lan_urls = [f"https://{ip}:{args.port}" for ip in ips]

    relay = RoomRelay(default_ttl_sec=args.token_ttl_sec)
    handler = make_handler(relay, web_root, entry_file, lan_urls, args.port, require_token=args.require_token)
    srv = ThreadingHTTPServer(("0.0.0.0", args.port), handler)

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
    srv.ssl_ctx = ctx

    host_url = f"https://localhost:{args.port}"
    print(f"[SonoBody HTTPS] Serving {web_root / entry_file}")
    print(f"[SonoBody HTTPS] 1. Open on computer: {host_url}")
    for u in lan_urls:
        print(f"[SonoBody HTTPS] 2. Phone Wi-Fi URL:  {u}/sonobody_phone_probe.html")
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
