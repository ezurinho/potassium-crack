"""Local HTTPS API server for Potassium 2.7.x (HTTP(S) side).

Serves the endpoints from PROTOCOL.md section 6.2 on 127.0.0.1 (default port 443):
  POST /login                 -> 200 + Set-Cookie: jwt=<token>; Path=/; Secure; HttpOnly
  GET  /version               -> versionPotassium / versionRoblox / versionUI / versionUIv2
  GET  /resource              -> {"version": "<resource>"}
  GET  /gui_name              -> {"version": "<gui_name>"}
  GET  /hashes                -> local file names -> sha256 (live from disk, else hashes.json)
  GET  /<versionPotassium>.md -> short release notes
  GET|POST /chat              -> 200 empty / SSE-safe done frame
  POST /v1/re-events          -> 200 {"ok": true}
  anything else               -> 404 JSON

Every request is logged to api.log as: time client method path status body=<first 80 chars>.
Secrets (JWT values, passwords) are scrubbed before logging.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import ssl
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
POT_DIR = BASE_DIR.parent
DEFAULT_REPO_DIR = POT_DIR / "repo"
DEFAULT_BIN_DIR = Path(r"C:\Games\jsjsjsjs\Roblox\OpXOyuApWKTlFzrV\bin")
DEFAULT_CERT = BASE_DIR / "server.crt"
DEFAULT_KEY = BASE_DIR / "server.key"
DEFAULT_LOG = BASE_DIR / "api.log"
DEFAULT_HASHES_CONFIG = BASE_DIR / "hashes.json"

DEFAULT_VERSION = {
    "versionPotassium": "2.7.6",
    "versionRoblox": "version-dad5a61e875c45b3",
    "versionUI": "1.0.7",
    "versionUIv2": "1.8.1",
}
DEFAULT_RESOURCE = "UJHTsWfaQaTkMszMqHbjxeufjJRbDyJL"
DEFAULT_GUI_NAME = "OpXOyuApWKTlFzrV"
LOCAL_BIN_FILES = ("Potassium.dll", "Potassium.exe", "Decompiler.exe")

JWT_TTL_SECONDS = 10 * 365 * 24 * 60 * 60  # 10 years
LOG_BODY_LIMIT = 80
MAX_BODY_BYTES = 4 * 1024 * 1024
DUMMY_SIGNING_KEY = b"potassium-local-dummy-signature"

_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]*")
_COOKIE_JWT_RE = re.compile(r"(jwt=)[^;\s\"']+")
_PASSWORD_JSON_RE = re.compile(r'("password"\s*:\s*)"(?:[^"\\]|\\.)*"')
_PASSWORD_FORM_RE = re.compile(r"(?i)(password=)[^&\s]+")

_log_lock = threading.Lock()

# A response is (status, body bytes, content type, extra headers or None).
Response = tuple[int, bytes, str, list[tuple[str, str]] | None]


# --------------------------------------------------------------------------- config


def _read_json(path: Path):
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def load_versions(repo_dir: Path) -> dict[str, str]:
    versions = dict(DEFAULT_VERSION)
    cfg = _read_json(Path(repo_dir) / "version_local.json")
    if isinstance(cfg, dict):
        for key in versions:
            value = cfg.get(key)
            if isinstance(value, str) and value.strip():
                versions[key] = value.strip()
    return versions


def _config_string(repo_dir: Path, filename: str, keys: tuple[str, ...]) -> str | None:
    cfg = _read_json(Path(repo_dir) / filename)
    if isinstance(cfg, str) and cfg.strip():
        return cfg.strip()
    if isinstance(cfg, dict):
        for key in keys:
            value = cfg.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def load_resource(repo_dir: Path) -> str:
    value = _config_string(repo_dir, "resource_local.json", ("version", "resource"))
    if value:
        return value
    cfg = _read_json(Path(repo_dir) / "version_local.json")
    if isinstance(cfg, dict):
        for key in ("resource", "resourceVersion", "resource_version"):
            value = cfg.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return DEFAULT_RESOURCE


def load_gui_name(repo_dir: Path) -> str:
    value = _config_string(repo_dir, "gui_name_local.json", ("version", "gui_name"))
    if value:
        return value
    cfg = _read_json(Path(repo_dir) / "version_local.json")
    if isinstance(cfg, dict):
        for key in ("gui_name", "guiName", "gui_version"):
            value = cfg.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return DEFAULT_GUI_NAME


def sha256_file(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def load_hashes(repo_dir: Path, bin_dir: Path, hashes_config: Path) -> dict[str, str]:
    cfg = _read_json(Path(hashes_config))
    if not isinstance(cfg, dict):
        cfg = _read_json(Path(repo_dir) / "hashes.json")
    if not isinstance(cfg, dict):
        cfg = {}

    result: dict[str, str] = {}
    for name in LOCAL_BIN_FILES:
        digest = sha256_file(Path(bin_dir) / name)
        if digest is None:
            fallback = cfg.get(name)
            if isinstance(fallback, str) and fallback.strip():
                digest = fallback.strip().lower()
        if digest:
            result[name] = digest

    for key, value in cfg.items():
        if not isinstance(key, str) or not isinstance(value, str) or not value.strip():
            continue
        if key in result:
            continue
        result[key] = value.strip().lower()
    return result


def release_notes(version: str) -> str:
    return (
        f"# Potassium {version}\n\n"
        f"- Local auth server is running.\n"
        f"- Version {version} is pinned to your local install.\n"
        f"- Binaries and UI are served from local files.\n"
    )


# --------------------------------------------------------------------------- jwt


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def make_jwt(username: str, now: int | None = None) -> str:
    issued_at = int(time.time()) if now is None else int(now)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": username,
        "username": username,
        "id": secrets.token_hex(12),
        "iat": issued_at,
        "exp": issued_at + JWT_TTL_SECONDS,
    }
    header_b64 = _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(DUMMY_SIGNING_KEY, signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url(signature)}"


# --------------------------------------------------------------------------- logging


def sanitize_body_for_log(path: str, raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace")
    text = _PASSWORD_JSON_RE.sub(r'\1"***"', text)
    text = _PASSWORD_FORM_RE.sub(r"\1***", text)
    text = _JWT_RE.sub("<jwt>", text)
    text = _COOKIE_JWT_RE.sub(r"\1<redacted>", text)
    text = " ".join(text.split())
    return text[:LOG_BODY_LIMIT]


def log_line(log_path: Path, text: str) -> None:
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    line = f"{stamp} {text}\n"
    with _log_lock:
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(log_path, "a", encoding="utf-8") as handle:
                handle.write(line)
        except OSError:
            pass


# --------------------------------------------------------------------------- http


class ServerConfig:
    def __init__(self, repo_dir: Path, bin_dir: Path, hashes_config: Path, log_path: Path):
        self.repo_dir = Path(repo_dir)
        self.bin_dir = Path(bin_dir)
        self.hashes_config = Path(hashes_config)
        self.log_path = Path(log_path)


class LocalAPIServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address, handler_class, cfg: ServerConfig):
        self.cfg = cfg
        super().__init__(server_address, handler_class)

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, TimeoutError)):
            return
        try:
            detail = f"{type(exc).__name__}: {str(exc)[:120]}"
            log_line(self.cfg.log_path, f"conn-error {detail}")
        except Exception:
            pass


def _json_response(status: int, payload, extra_headers=None) -> Response:
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return status, body, "application/json; charset=utf-8", extra_headers


def _text_response(status: int, text: str, content_type: str, extra_headers=None) -> Response:
    return status, text.encode("utf-8"), content_type, extra_headers


class PotassiumHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "PotassiumLocalAPI/1.0"
    sys_version = ""
    timeout = 30

    def version_string(self):
        return self.server_version

    def log_message(self, fmt, *args):
        return

    def log_error(self, fmt, *args):
        return

    # -- verbs -------------------------------------------------------------

    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("HEAD")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_PATCH(self):
        self._dispatch("PATCH")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def do_OPTIONS(self):
        self._dispatch("OPTIONS")

    # -- plumbing ----------------------------------------------------------

    def _read_body(self) -> bytes:
        transfer = (self.headers.get("Transfer-Encoding") or "").lower()
        if "chunked" in transfer:
            chunks: list[bytes] = []
            total = 0
            while True:
                line = self.rfile.readline(65536)
                if not line:
                    break
                size_text = line.split(b";", 1)[0].strip()
                try:
                    size = int(size_text, 16)
                except ValueError:
                    break
                if size == 0:
                    while True:
                        trailer = self.rfile.readline(65536)
                        if not trailer or trailer in (b"\r\n", b"\n"):
                            break
                    break
                remaining = MAX_BODY_BYTES - total
                if remaining <= 0:
                    self.close_connection = True
                    break
                data = self.rfile.read(min(size, remaining))
                chunks.append(data)
                total += len(data)
                self.rfile.read(2)
                if size > remaining:
                    self.close_connection = True
                    break
            return b"".join(chunks)

        length_text = self.headers.get("Content-Length")
        if not length_text:
            return b""
        try:
            length = int(length_text)
        except ValueError:
            return b""
        if length <= 0:
            return b""
        return self.rfile.read(min(length, MAX_BODY_BYTES))

    def _send(self, response: Response) -> None:
        status, body, content_type, extra_headers = response
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for name, value in extra_headers:
                self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def _log(self, method: str, path: str, status: int, body: bytes, note: str = "") -> None:
        cfg = self.server.cfg
        excerpt = sanitize_body_for_log(path, body)
        client = self.client_address[0] if self.client_address else "-"
        text = f"{client} {method} {path} {status} body={excerpt}"
        if note:
            text += f" {note}"
        log_line(cfg.log_path, text)

    def _dispatch(self, method: str) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(parsed.path) or "/"
        if len(path) > 1 and path.endswith("/"):
            path = path[:-1]

        body = b""
        if method in ("POST", "PUT", "PATCH", "DELETE"):
            try:
                body = self._read_body()
            except (BrokenPipeError, ConnectionResetError, TimeoutError, ssl.SSLError):
                self.close_connection = True
                return

        note = ""
        try:
            response = self._route(method, path, body)
        except (BrokenPipeError, ConnectionResetError, TimeoutError, ssl.SSLError):
            self.close_connection = True
            return
        except Exception as exc:  # keep serving even if one request fails
            note = f"error={type(exc).__name__}:{str(exc)[:80]}"
            response = _json_response(500, {"error": "internal_error"})

        self._log(method, path, response[0], body, note)
        try:
            self._send(response)
        except (BrokenPipeError, ConnectionResetError, TimeoutError, ssl.SSLError):
            self.close_connection = True

    def _route(self, method: str, path: str, body: bytes) -> Response:
        cfg: ServerConfig = self.server.cfg

        if path == "/login":
            if method != "POST":
                return _json_response(405, {"error": "method_not_allowed"})
            username = "local"
            if body:
                try:
                    parsed = json.loads(body.decode("utf-8", errors="replace"))
                except ValueError:
                    parsed = None
                if isinstance(parsed, dict):
                    raw = parsed.get("username")
                    if isinstance(raw, str) and raw.strip():
                        username = raw.strip()[:64]
            token = make_jwt(username)
            return _json_response(
                200,
                {"username": username, "token": token},
                extra_headers=[("Set-Cookie", f"jwt={token}; Path=/; Secure; HttpOnly")],
            )

        if path == "/version":
            if method not in ("GET", "HEAD"):
                return _json_response(405, {"error": "method_not_allowed"})
            return _json_response(200, load_versions(cfg.repo_dir))

        if path == "/resource":
            if method not in ("GET", "HEAD"):
                return _json_response(405, {"error": "method_not_allowed"})
            return _json_response(200, {"version": load_resource(cfg.repo_dir)})

        if path == "/gui_name":
            if method not in ("GET", "HEAD"):
                return _json_response(405, {"error": "method_not_allowed"})
            return _json_response(200, {"version": load_gui_name(cfg.repo_dir)})

        if path == "/hashes":
            if method not in ("GET", "HEAD"):
                return _json_response(405, {"error": "method_not_allowed"})
            return _json_response(200, load_hashes(cfg.repo_dir, cfg.bin_dir, cfg.hashes_config))

        if path == "/chat":
            if method == "GET":
                return _text_response(200, "", "text/plain; charset=utf-8")
            if method == "POST":
                frame = 'data: {"delta":"","done":true,"remaining":{"messages":null,"tokens":null,"percent":null}}\n\n'
                return _text_response(200, frame, "text/event-stream; charset=utf-8")
            return _json_response(405, {"error": "method_not_allowed"})

        if path == "/v1/re-events":
            if method != "POST":
                return _json_response(405, {"error": "method_not_allowed"})
            return _json_response(200, {"ok": True})

        versions = load_versions(cfg.repo_dir)
        if path == f"/{versions['versionPotassium']}.md":
            if method not in ("GET", "HEAD"):
                return _json_response(405, {"error": "method_not_allowed"})
            return _text_response(200, release_notes(versions["versionPotassium"]), "text/markdown; charset=utf-8")

        return _json_response(404, {"error": "not_found", "path": path})


# --------------------------------------------------------------------------- startup


def create_https_server(host: str, port: int, cert_path: Path, key_path: Path, cfg: ServerConfig) -> LocalAPIServer:
    httpd = LocalAPIServer((host, port), PotassiumHandler, cfg)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
    httpd.socket = context.wrap_socket(httpd.socket, server_side=True, do_handshake_on_connect=False)
    return httpd


def create_http_server(host: str, port: int, cfg: ServerConfig) -> LocalAPIServer:
    return LocalAPIServer((host, port), PotassiumHandler, cfg)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local HTTPS API server for Potassium 2.7.x (HTTP(S) endpoints).")
    parser.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=443, help="HTTPS port (default: 443)")
    parser.add_argument("--http-port", type=int, default=0, help="optional plain HTTP port (0 = off; use 80 for wrapper)")
    parser.add_argument("--cert", default=str(DEFAULT_CERT), help="server certificate PEM")
    parser.add_argument("--key", default=str(DEFAULT_KEY), help="server private key PEM")
    parser.add_argument("--repo-dir", default=str(DEFAULT_REPO_DIR), help="config folder (version_local.json, hashes.json)")
    parser.add_argument("--bin-dir", default=str(DEFAULT_BIN_DIR), help="folder with local Potassium binaries")
    parser.add_argument("--hashes-config", default=str(DEFAULT_HASHES_CONFIG), help="hashes.json fallback path")
    parser.add_argument("--log", default=str(DEFAULT_LOG), help="request log file")
    parser.add_argument("--pid-file", default="", help="optional file to write the server PID into")
    parser.add_argument("--generate-certs", action="store_true", help="generate certificates with certs.py when missing")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    cert_path = Path(args.cert)
    key_path = Path(args.key)
    if not cert_path.is_file() or not key_path.is_file():
        if args.generate_certs:
            import certs

            paths = certs.ensure(cert_path.parent, verbose=False)
            cert_path = paths["server.crt"]
            key_path = paths["server.key"]
        else:
            print(
                f"error: certificate or key not found ({cert_path}, {key_path}). Run: python certs.py",
                file=sys.stderr,
            )
            return 2

    cfg = ServerConfig(
        repo_dir=Path(args.repo_dir),
        bin_dir=Path(args.bin_dir),
        hashes_config=Path(args.hashes_config),
        log_path=Path(args.log),
    )
    try:
        cfg.log_path.parent.mkdir(parents=True, exist_ok=True)
        cfg.log_path.touch(exist_ok=True)
    except OSError:
        pass

    try:
        httpsd = create_https_server(args.host, args.port, cert_path, key_path, cfg)
    except OSError as exc:
        print(f"error: cannot bind HTTPS {args.host}:{args.port}: {exc}", file=sys.stderr)
        return 1

    httpd = None
    if args.http_port:
        try:
            httpd = create_http_server(args.host, args.http_port, cfg)
        except OSError as exc:
            httpsd.server_close()
            print(f"error: cannot bind HTTP {args.host}:{args.http_port}: {exc}", file=sys.stderr)
            return 1
        threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.5}, daemon=True).start()

    pid_path = Path(args.pid_file) if args.pid_file else None
    if pid_path:
        try:
            pid_path.parent.mkdir(parents=True, exist_ok=True)
            pid_path.write_text(str(os.getpid()), encoding="ascii")
        except OSError:
            pid_path = None

    print(
        f"Potassium local API listening on https://{args.host}:{args.port}"
        + (f" and http://{args.host}:{args.http_port}" if args.http_port else ""),
        flush=True,
    )
    try:
        httpsd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            httpsd.shutdown()
        except Exception:
            pass
        httpsd.server_close()
        if httpd is not None:
            try:
                httpd.shutdown()
            except Exception:
                pass
            httpd.server_close()
        if pid_path is not None:
            try:
                pid_path.unlink()
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
