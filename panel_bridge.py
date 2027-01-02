#!/usr/bin/env python3
"""Potassium Crack panel bridge.

Hidden helper for the in-app Crack panel. Stdlib only. Run as administrator
with pythonw (or let the watcher start it):

  * polls http://127.0.0.1:9333/json every 2 s for the Potassium page
    (http://tauri.localhost) and injects panel.js through WebView2 CDP;
  * serves the small control API on 127.0.0.1:18445 (CORS open):
      GET  /status                  status JSON for the panel
      POST /action?name=<action>    writes the request key to
                                    Config\\potassium-crack-settings.json
  * writes Config\\potassium-panel.pid and logs to Config\\potassium-panel.log.

The CDP port only answers on 127.0.0.1 and only exists while the HKLM WebView2
policy (AdditionalBrowserArguments) is set. See INTEGRATION.md.
"""
import argparse
import atexit
import base64
import glob
import hashlib
import hmac
import json
import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "0.2.10"
DEFAULT_CDP_PORT = 9333
DEFAULT_API_PORT = 18445
DEFAULT_API_HOST = "127.0.0.1"
DEFAULT_POLL = 2.0
DEFAULT_PRESENCE_EVERY = 5
DEFAULT_CACHE_TTL = 3.0
WATCH_ALIVE_SECONDS = 45
AGENT_ALIVE_SECONDS = 60
MAX_LOG_BYTES = 400_000
TAURI_PREFIXES = ("http://tauri.localhost", "https://tauri.localhost")

ACTIONS = {
    "diagnose": "crack.diagnose_requested",
    "agent_run": "crack.agent_run_requested",
    "check_update": "crack.update_check_requested",
    "update": "crack.update_requested",
    "pause": "crack.pause_until",
    "repair": "crack.repair_requested",
    "restore": "crack.restore_requested",
    "start_watcher": "crack.start_watcher_requested",
    "uninstall": "crack.uninstall_requested",
}
PAUSE_SECONDS = 3600
SETTING_KEYS = ("crack.auto_update", "crack.auto_repair")
FFLAGS_PRESETS = ("fps", "ping", "low", "d3d11", "max", "default")
RELEASES_API = "https://api.github.com/repos/ezurinho/potassium-crack/releases/latest"
LOG_TAIL = 40

PRESENCE_JS = (
    "!!(window.__pcPanel && document.getElementById('pc-fab') "
    "&& document.getElementById('pc-panel'))"
)

GUARD_JS = r"""(function () {
  if (window.__PC_GUARD_INSTALLED__ && window.__PC_GUARD_READY__ && window.__PC_GUARD_V3__) return;
  window.__PC_GUARD_INSTALLED__ = true;
  window.__PC_GUARD_V3__ = true;
  if (typeof window.__PC_AUTH_OK === "undefined") window.__PC_AUTH_OK = false;
  if (typeof window.__PC_ATTACH_BLOCKED__ !== "number") window.__PC_ATTACH_BLOCKED__ = 0;
  if (typeof window.__PC_AUTO_BLOCKED__ !== "number") window.__PC_AUTO_BLOCKED__ = 0;
  var BLOCK = { attach: 1, attach_pid: 1, attach_process: 1, attach_client: 1, attach_roblox: 1,
    attach_all: 1, auto_attach: 1, inject: 1, inject_dll: 1 };
  function isAttach(cmd) {
    if (typeof cmd !== "string") return false;
    var c = cmd.toLowerCase();
    if (BLOCK[c] === 1) return true;
    return c.indexOf("attach_") === 0 || c.indexOf("attach-") === 0
      || c.indexOf("attach.") === 0 || c.indexOf("attach:") === 0;
  }
  function isAuto(cmd, args) {
    if (typeof cmd === "string") {
      var c = cmd.toLowerCase();
      if (c === "auto_attach" || c === "attach_all" || c === "auto_attach_all") return true;
    }
    if (!args || typeof args !== "object") return false;
    return args.auto === true || args.auto === 1 || args.autoAttach === true || args.auto_attach === true;
  }
  function payloadOf(init) {
    try {
      var b = init && init.body;
      if (typeof b === "string") { try { return JSON.parse(b); } catch (e) { return null; } }
      if (b && typeof TextDecoder !== "undefined") {
        var u8 = b instanceof Uint8Array ? b : (b instanceof ArrayBuffer ? new Uint8Array(b) : null);
        if (u8) { try { return JSON.parse(new TextDecoder("utf-8").decode(u8)); } catch (e) { return null; } }
      }
    } catch (e) {}
    return null;
  }
  function fakeResponse(kind, data) {
    var headers = new Headers();
    headers.set("Content-Type", "application/json");
    headers.set("Tauri-Response", kind === "ok" ? "ok" : "error");
    return new Response(JSON.stringify(data === undefined ? null : data), { status: 200, headers: headers });
  }
  function wrapFetch() {
    if (typeof window.fetch !== "function") return false;
    if (window.fetch.__pcGuard) return true;
    var orig = window.fetch;
    function guardedFetch(input, init) {
      try {
        var url = typeof input === "string" ? input : ((input && input.url) || "");
        if (/^https?:\/\/ipc\.localhost\//i.test(url)) {
          var cmd = "";
          try { cmd = decodeURIComponent(url.replace(/^https?:\/\/ipc\.localhost\//i, "").split("?")[0]); } catch (e) { cmd = url; }
          var args = payloadOf(init);
          if (isAuto(cmd, args)) {
            window.__PC_AUTO_BLOCKED__ = (window.__PC_AUTO_BLOCKED__ || 0) + 1;
            try { console.warn("[Potassium Crack] auto attach is removed"); } catch (e) {}
            return Promise.resolve(fakeResponse("ok", null));
          }
          if (isAttach(cmd) && window.__PC_AUTH_OK !== true) {
            window.__PC_ATTACH_BLOCKED__ = (window.__PC_ATTACH_BLOCKED__ || 0) + 1;
            try { console.warn("[Potassium Crack] blocked attach: auth not verified"); } catch (e) {}
            return Promise.resolve(fakeResponse("error", { kind: "message", message: "Auth not verified: attach is blocked" }));
          }
        }
      } catch (e) {}
      return orig.apply(this, arguments);
    }
    guardedFetch.__pcGuard = true;
    try { window.fetch = guardedFetch; } catch (e) {}
    try {
      if (window.fetch !== guardedFetch) {
        Object.defineProperty(window, "fetch", { value: guardedFetch, configurable: true, writable: true });
      }
    } catch (e) {}
    try { return window.fetch === guardedFetch; } catch (e) { return false; }
  }
  function wrap(obj, key) {
    if (!obj) return false;
    var orig;
    try { orig = obj[key]; } catch (e) { return false; }
    if (typeof orig !== "function") return false;
    if (orig.__pcGuard) return true;
    function guarded() {
      var cmd = arguments[0], args = arguments[1];
      if (isAuto(cmd, args)) {
        window.__PC_AUTO_BLOCKED__ = (window.__PC_AUTO_BLOCKED__ || 0) + 1;
        try { console.warn("[Potassium Crack] auto attach is removed"); } catch (e) {}
        return Promise.resolve(null);
      }
      if (isAttach(cmd) && window.__PC_AUTH_OK !== true) {
        window.__PC_ATTACH_BLOCKED__ = (window.__PC_ATTACH_BLOCKED__ || 0) + 1;
        try { console.warn("[Potassium Crack] blocked attach: auth not verified"); } catch (e) {}
        return Promise.reject(new Error("Auth not verified: attach is blocked"));
      }
      return orig.apply(this, arguments);
    }
    guarded.__pcGuard = true;
    try { obj[key] = guarded; } catch (e) {}
    try {
      if (obj[key] !== guarded) {
        Object.defineProperty(obj, key, { value: guarded, configurable: true, writable: true });
      }
    } catch (e) {}
    try { return obj[key] === guarded; } catch (e) { return false; }
  }
  function install() {
    var ok = false;
    try { if (window.__TAURI_INTERNALS__) ok = wrap(window.__TAURI_INTERNALS__, "invoke") || ok; } catch (e) {}
    try { if (window.__TAURI__) ok = wrap(window.__TAURI__, "invoke") || ok; } catch (e) {}
    try { if (window.__TAURI__ && window.__TAURI__.core) ok = wrap(window.__TAURI__.core, "invoke") || ok; } catch (e) {}
    try { ok = wrapFetch() || ok; } catch (e) {}
    if (ok) window.__PC_GUARD_READY__ = true;
    return ok;
  }
  function autoOff() {
    try {
      var raw = localStorage.getItem("potassium.settings");
      if (raw) {
        var j = JSON.parse(raw);
        if (j && j.autoAttach) {
          j.autoAttach = false;
          localStorage.setItem("potassium.settings", JSON.stringify(j));
        }
      }
    } catch (e) {}
    try {
      var labels = document.querySelectorAll("label");
      for (var i = 0; i < labels.length; i++) {
        var l = labels[i];
        var t = String(l.textContent || "").replace(/\s+/g, " ").trim();
        if (t.indexOf("Auto attach") === 0 || t.indexOf("Auto-attach") === 0) {
          var inp = l.querySelector("input");
          if (inp && inp.checked) { try { inp.click(); } catch (e) {} }
          if (l.style.display !== "none") l.style.display = "none";
        }
      }
    } catch (e) {}
  }
  if (install()) window.__PC_GUARD_READY__ = true;
  if (!window.__PC_GUARD_READY__ && !window.__PC_GUARD_TIMER__) {
    var tries = 0;
    window.__PC_GUARD_TIMER__ = setInterval(function () {
      tries += 1;
      if (install() || tries >= 200) {
        clearInterval(window.__PC_GUARD_TIMER__);
        window.__PC_GUARD_TIMER__ = null;
        window.__PC_GUARD_READY__ = true;
      }
    }, 25);
  }
  autoOff();
  if (!window.__PC_AUTO_TIMER__) {
    window.__PC_AUTO_TIMER__ = setInterval(autoOff, 1500);
  }
})();"""


def auth_sync_js(ok):
    flag = "true" if ok else "false"
    return (
        "(function(){window.__PC_AUTH_OK=%s;"
        "var n=Number(window.__PC_ATTACH_BLOCKED__)||0;window.__PC_ATTACH_BLOCKED__=0;"
        "var a=Number(window.__PC_AUTO_BLOCKED__)||0;window.__PC_AUTO_BLOCKED__=0;"
        "return {present:%s,guard:!!window.__PC_GUARD_READY__,blocked:n,auto:a};})()"
    ) % (flag, PRESENCE_JS)


def sha256_file(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


# --------------------------------------------------------------------------- helpers


def default_local_dir():
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return os.path.join(base, "Potassium")
    return os.path.join(os.path.expanduser("~"), ".potassium")


def default_pot_dir():
    return os.environ.get("POTASSIUM_DIR") or r"C:\Games\jsjsjsjs\Roblox\OpXOyuApWKTlFzrV"


def default_user_bin():
    app = os.environ.get("POTASSIUM_APP_DATA") or os.path.join(
        os.environ.get("APPDATA", os.path.join(os.path.expanduser("~"), "AppData", "Roaming")),
        "com.pot.potassium-tauri",
    )
    return os.environ.get("POTASSIUM_USER_BIN") or os.path.join(app, "user.bin")


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            j = json.load(f)
        return j if j is not None else ({} if default is None else default)
    except Exception:
        return {} if default is None else default


def write_json_atomic(path, data, indent=2):
    try:
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        tmp = path + ".new"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=indent)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def pid_alive(pid):
    try:
        pid = int(pid)
    except Exception:
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            h = k32.OpenProcess(0x1000, False, pid)
            if not h:
                return False
            code = ctypes.c_ulong()
            ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
            k32.CloseHandle(h)
            return bool(ok) and code.value == 259
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def pid_create_time(pid):
    """Process start time as epoch seconds, or 0 when unknown."""
    if os.name != "nt":
        return 0.0
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, int(pid))
        if not h:
            return 0.0
        try:
            c, e, kt, ut = (ctypes.c_ulonglong() for _ in range(4))
            ok = k32.GetProcessTimes(ctypes.c_void_p(h), ctypes.byref(c), ctypes.byref(e),
                                     ctypes.byref(kt), ctypes.byref(ut))
            if not ok:
                return 0.0
            return (c.value - 116444736000000000) / 10000000.0
        finally:
            k32.CloseHandle(ctypes.c_void_p(h))
    except Exception:
        return 0.0


def pid_same_as(pid, ts, window=45.0):
    """True when pid is alive and started close to ts (so a reused pid does not match)."""
    if not pid_alive(pid):
        return False
    created = pid_create_time(pid)
    if not created:
        return True
    try:
        return abs(created - float(ts)) <= window
    except Exception:
        return True


def ver_tuple(v):
    out = []
    for part in str(v or "").split("."):
        try:
            out.append(int(part))
        except ValueError:
            out.append(0)
    return tuple(out)


def short_err(exc, limit=160):
    return str(exc).replace("\n", " ").replace("\r", " ")[:limit]


def age_of(now, ts):
    try:
        t = float(ts or 0)
    except Exception:
        return None
    if t <= 0:
        return None
    return round(max(0.0, now - t), 2)


def ts_of(ts):
    try:
        t = float(ts or 0)
    except Exception:
        return None
    return t if t > 0 else None


def http_get_json(url, timeout=1.5):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def pick_target(targets):
    """Pick the Potassium page target (url starts with http://tauri.localhost)."""
    pages = [
        t for t in (targets or [])
        if isinstance(t, dict) and t.get("type") == "page" and t.get("webSocketDebuggerUrl")
    ]
    for t in pages:
        url = str(t.get("url") or "")
        if url.startswith(TAURI_PREFIXES):
            return t
    return None


# --------------------------------------------------------------------------- websocket + CDP


class WSClient:
    """Minimal RFC 6455 client (same logic as pot\\patch\\harness.py)."""

    def __init__(self, url, timeout=10.0):
        u = urllib.parse.urlparse(url)
        if u.scheme != "ws":
            raise ValueError("only ws:// supported, got %r" % (url,))
        host = u.hostname
        port = u.port or 80
        path = u.path or "/"
        if u.query:
            path += "?" + u.query
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            "GET %s HTTP/1.1\r\n"
            "Host: %s:%d\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            "Sec-WebSocket-Key: %s\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        ) % (path, host, port, key)
        self.sock.sendall(request.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("websocket handshake closed")
            buf += chunk
        head, rest = buf.split(b"\r\n\r\n", 1)
        status = head.split(b"\r\n", 1)[0].decode("latin1", "replace")
        if " 101 " not in status:
            raise ConnectionError("websocket handshake failed: %s" % status)
        self.buf = rest
        self.closed = False

    def _read_exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(max(4096, n - len(self.buf)))
            if not chunk:
                raise ConnectionError("websocket closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _send_frame(self, opcode, payload):
        header = bytearray([0x80 | opcode])
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack("!H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack("!Q", n)
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + mask + masked)

    def send_text(self, text):
        self._send_frame(0x1, text.encode("utf-8"))

    def recv_message(self):
        fragments = []
        while True:
            h = self._read_exact(2)
            fin = bool(h[0] & 0x80)
            opcode = h[0] & 0x0F
            masked = bool(h[1] & 0x80)
            length = h[1] & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8))[0]
            mask = self._read_exact(4) if masked else None
            data = self._read_exact(length)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if opcode == 0x9:
                self._send_frame(0xA, data)
                continue
            if opcode == 0xA:
                continue
            if opcode == 0x8:
                self.closed = True
                raise ConnectionError("websocket close frame received")
            if opcode in (0x0, 0x1, 0x2):
                fragments.append(data)
                if fin:
                    return b"".join(fragments).decode("utf-8", "replace")

    def close(self):
        try:
            self._send_frame(0x8, b"")
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


class CDPClient:
    def __init__(self, ws_url, timeout=15.0):
        self.ws = WSClient(ws_url, timeout=timeout)
        self.next_id = 0
        self.events = []

    def send(self, method, params=None, timeout=20.0):
        self.next_id += 1
        mid = self.next_id
        msg = {"id": mid, "method": method}
        if params is not None:
            msg["params"] = params
        self.ws.sock.settimeout(timeout)
        try:
            self.ws.send_text(json.dumps(msg))
            deadline = time.time() + timeout
            while time.time() < deadline:
                raw = self.ws.recv_message()
                obj = json.loads(raw)
                if obj.get("id") == mid:
                    if "error" in obj:
                        raise RuntimeError("CDP %s error: %s" % (method, obj["error"]))
                    return obj.get("result", {})
                self.events.append(obj)
                if len(self.events) > 200:
                    self.events = self.events[-100:]
        except socket.timeout:
            raise TimeoutError("CDP %s timed out" % method)
        raise TimeoutError("CDP %s timed out" % method)

    def close(self):
        self.ws.close()


# --------------------------------------------------------------------------- control API


class ControlServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"
    allow_reuse_port = False

    def __init__(self, addr, handler, bridge):
        self.bridge = bridge
        super().__init__(addr, handler)


class ControlHandler(BaseHTTPRequestHandler):
    server_version = "PotassiumPanel/" + VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Panel-Token, X-PC-Request")
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Cache-Control", "no-store")

    def _send_json(self, code, obj, extra_headers=None):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self._cors()
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except Exception:
                pass

    def _authorized(self, query):
        token = self.server.bridge.token
        if not token:
            return True
        got = self.headers.get("X-Panel-Token") or (query.get("token") or [""])[0]
        return hmac.compare_digest(str(got), token)

    def _read_body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except Exception:
            n = 0
        if n <= 0:
            return b""
        if n > 65536:
            self.close_connection = True
            return None
        try:
            return self.rfile.read(n)
        except Exception:
            return b""

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(u.query)
        if not self._authorized(query):
            return self._send_json(401, {"ok": False, "error": "unauthorized"})
        if u.path == "/status":
            return self._send_json(200, self.server.bridge.build_status())
        if u.path in ("/", "/ping", "/health"):
            return self._send_json(200, {"ok": True, "service": "potassium-panel", "version": VERSION})
        if u.path == "/logs":
            return self._send_json(200, self.server.bridge.tail_logs())
        if u.path == "/changelog":
            force = (query.get("force") or ["0"])[0] in ("1", "true", "yes")
            return self._send_json(200, self.server.bridge.changelog(force=force))
        if u.path == "/fflags":
            return self._send_json(200, self.server.bridge.fflags_status())
        if u.path == "/action":
            return self._send_json(405, {"ok": False, "error": "use POST"}, {"Allow": "POST, OPTIONS"})
        return self._send_json(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        u = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(u.query)
        if not self._authorized(query):
            self._read_body()
            return self._send_json(401, {"ok": False, "error": "unauthorized"})
        body = self._read_body()
        if body is None:
            return self._send_json(413, {"ok": False, "error": "body too large"})
        if u.path == "/setting":
            name = (query.get("name") or [""])[0].strip().lower()
            value = None
            if body:
                try:
                    j = json.loads(body.decode("utf-8", "replace"))
                    if isinstance(j, dict):
                        value = j.get("value")
                        if not name:
                            name = str(j.get("name") or "").strip().lower()
                except Exception:
                    pass
            if not name:
                return self._send_json(400, {"ok": False, "error": "missing setting name", "settings": list(SETTING_KEYS)})
            res = self.server.bridge.do_setting(name, value)
            if res is None:
                return self._send_json(400, {"ok": False, "error": "unknown setting", "settings": list(SETTING_KEYS)})
            if not res.get("ok"):
                return self._send_json(500, res)
            return self._send_json(200, res)
        if u.path == "/fflags/apply":
            preset = (query.get("preset") or [""])[0].strip().lower()
            if body:
                try:
                    j = json.loads(body.decode("utf-8", "replace"))
                    if isinstance(j, dict) and j.get("preset"):
                        preset = str(j.get("preset")).strip().lower()
                except Exception:
                    pass
            res = self.server.bridge.fflags_apply(preset)
            if not res.get("ok"):
                return self._send_json(400, res)
            return self._send_json(200, res)
        if u.path != "/action":
            if u.path == "/status":
                return self._send_json(405, {"ok": False, "error": "use GET"}, {"Allow": "GET, OPTIONS"})
            return self._send_json(404, {"ok": False, "error": "not found"})
        name = (query.get("name") or [""])[0].strip().lower()
        if not name and body:
            try:
                j = json.loads(body.decode("utf-8", "replace"))
                if isinstance(j, dict):
                    name = str(j.get("name") or "").strip().lower()
            except Exception:
                pass
        if not name:
            return self._send_json(400, {"ok": False, "error": "missing action name", "actions": sorted(ACTIONS)})
        res = self.server.bridge.do_action(name)
        if res is None:
            return self._send_json(400, {"ok": False, "error": "unknown action", "actions": sorted(ACTIONS)})
        if not res.get("ok"):
            return self._send_json(500, res)
        return self._send_json(200, res)


# --------------------------------------------------------------------------- bridge


class Bridge:
    def __init__(self, opts):
        self.opts = opts
        self.script_path = os.path.abspath(__file__)
        self.here = os.path.dirname(self.script_path)
        self.config_dir = os.path.abspath(opts.config_dir) if opts.config_dir else os.path.join(default_local_dir(), "Config")
        self.local_dir = os.path.dirname(self.config_dir.rstrip("\\/")) or self.config_dir
        self.crack_settings_file = os.environ.get("POTASSIUM_CRACK_SETTINGS") or os.path.join(
            self.config_dir, "potassium-crack-settings.json")
        self.settings_file = os.environ.get("POTASSIUM_SETTINGS_FILE") or os.path.join(self.local_dir, "settings.json")
        self.watch_file = os.path.join(self.config_dir, "potassium-crack-watch.json")
        self.agent_file = os.path.join(self.config_dir, "potassium-crack-agent.json")
        self.diagnose_file = os.path.join(self.config_dir, "potassium-diagnose.json")
        self.authsrv_pid_file = os.path.join(self.config_dir, "potassium-authsrv.pid")
        self.pid_file = os.path.join(self.config_dir, "potassium-panel.pid")
        self.log_file = os.path.join(self.config_dir, "potassium-panel.log")
        self.autopatch_log = os.environ.get("POTASSIUM_AUTOPATCH_LOG") or os.path.join(self.here, "autopatch.log")
        self.changelog_url = os.environ.get("POTASSIUM_CHANGELOG_URL") or RELEASES_API
        self._changelog = (0.0, None)
        self._changelog_lock = threading.Lock()
        self.pot_dir = os.path.abspath(opts.pot_dir) if opts.pot_dir else default_pot_dir()
        self.user_bin = os.path.abspath(opts.user_bin) if opts.user_bin else default_user_bin()
        self.panel_js = os.path.abspath(opts.panel_js) if opts.panel_js else os.path.join(self.here, "panel.js")
        self.api_port = int(opts.port)
        self.cdp_port = int(opts.cdp_port)
        self.poll_interval = max(0.05, float(opts.poll_interval))
        self.presence_every = max(0, int(opts.presence_every))
        self.cache_ttl = max(0.0, float(opts.cache_ttl))
        self.cdp_enabled = not opts.no_cdp
        self.no_spawn = bool(opts.no_spawn)
        self.quiet = bool(getattr(opts, "once", False) or getattr(opts, "status", False))
        self.token = (opts.token if opts.token is not None else os.environ.get("POTASSIUM_PANEL_TOKEN") or "").strip()
        self.core = None
        self.fflags = None
        self.repo_dir = None
        self._notes = []
        self._log_lock = threading.Lock()
        self._lock = threading.RLock()
        self._verify_cache = None
        self._panel_cache = (None, None)
        self._panel_warned = False
        self._cdp_note = ""
        self._ticks = 0
        self.auth_state = {"ok": False, "reason": "auth not checked"}
        self._auth_logged = None
        self.attach_blocked = 0
        self.auto_blocked = 0
        self._already_running = False
        self.stop_event = threading.Event()
        self.started = time.time()
        self.httpd = None
        self.cdp_thread = None
        self.cdp_client = None
        self.cdp_target_id = None
        self.cdp_ws_url = None
        self.cdp_state = {
            "available": False, "connected": False, "injected": False, "target_url": None,
            "last_error": None, "injected_at": None, "inject_count": 0,
            "guard_installed": False, "guard_at": None,
        }
        self.load_core()

    # ---- setup

    def load_core(self):
        if self.here not in sys.path:
            sys.path.insert(0, self.here)
        try:
            import fflags_presets as ff
            self.fflags = ff
        except Exception as e:
            self._notes.append("cannot import fflags_presets: %s" % short_err(e))
        cands = []
        if self.opts.repo_dir:
            cands.append(self.opts.repo_dir)
        if os.environ.get("POTASSIUM_REPO_DIR"):
            cands.append(os.environ["POTASSIUM_REPO_DIR"])
        cands.append(self.here)
        cands.append(os.path.join(os.path.dirname(self.here), "repo"))
        for c in cands:
            if c and os.path.isfile(os.path.join(c, "potassium_core.py")):
                self.repo_dir = os.path.abspath(c)
                break
        if not self.repo_dir:
            self._notes.append("potassium_core.py not found; using built-in status checks")
            return
        if self.repo_dir not in sys.path:
            sys.path.insert(0, self.repo_dir)
        try:
            import potassium_core as core
        except Exception as e:
            self._notes.append("cannot import potassium_core: %s" % short_err(e))
            return
        self.core = core
        core.CONFIG_DIR = self.config_dir
        core.CRACK_SETTINGS_FILE = self.crack_settings_file
        core.SETTINGS_FILE = self.settings_file
        core.WATCH_FILE = self.watch_file
        core.AGENT_FILE = self.agent_file
        core.PID_FILE = self.authsrv_pid_file
        core.POT_DIR = self.pot_dir
        core.USER_BIN = self.user_bin
        if self.opts.hashes_file:
            core.HASHES_FILE = os.path.abspath(self.opts.hashes_file)
        if self.opts.hosts_file:
            core.HOSTS_FILE = os.path.abspath(self.opts.hosts_file)
        if self.opts.ca_cert:
            core.CA_CERT = os.path.abspath(self.opts.ca_cert)

    def log(self, msg):
        if self.quiet:
            return
        try:
            line = time.strftime("%Y-%m-%d %H:%M:%S") + " " + str(msg) + "\n"
            with self._log_lock:
                folder = os.path.dirname(self.log_file)
                if folder:
                    os.makedirs(folder, exist_ok=True)
                with open(self.log_file, "a", encoding="utf-8") as f:
                    f.write(line)
                try:
                    if os.path.getsize(self.log_file) > MAX_LOG_BYTES:
                        with open(self.log_file, "r", encoding="utf-8", errors="replace") as f:
                            lines = f.readlines()[-1000:]
                        with open(self.log_file, "w", encoding="utf-8") as f:
                            f.writelines(lines)
                except Exception:
                    pass
        except Exception:
            pass

    # ---- status data

    def load_settings(self):
        if self.core is not None:
            try:
                return self.core.load_settings()
            except Exception as e:
                self.log("load_settings failed: %s" % short_err(e))
        out = {}
        for p in (self.settings_file, self.crack_settings_file):
            j = read_json(p)
            if not isinstance(j, dict):
                continue
            for k, v in j.items():
                if k == "crack" and isinstance(v, dict):
                    for kk, vv in v.items():
                        out["crack." + kk] = vv
                elif isinstance(k, str) and k.startswith("crack."):
                    out[k] = v
        return out

    def user_bin_status(self):
        if self.core is not None:
            try:
                return self.core.user_bin_status(self.user_bin)
            except Exception as e:
                self.log("user_bin_status failed: %s" % short_err(e))
        p = self.user_bin
        j = read_json(p)
        if not isinstance(j, dict) or not j.get("jwt"):
            return {"ok": False, "exists": os.path.isfile(p), "path": p, "username": None, "exp": None,
                    "detail": "user.bin missing"}
        exp = None
        try:
            part = str(j.get("jwt")).split(".")[1]
            part += "=" * (-len(part) % 4)
            exp = json.loads(base64.urlsafe_b64decode(part.encode("ascii"))).get("exp")
        except Exception:
            exp = None
        ok = isinstance(exp, (int, float)) and exp > time.time()
        return {"ok": ok, "exists": True, "path": p, "username": j.get("username"), "exp": exp,
                "detail": "local session ok" if ok else "user.bin session is not valid"}

    def fallback_verify(self):
        hb = read_json(self.watch_file)
        if not isinstance(hb, dict):
            hb = {}
        info = read_json(self.authsrv_pid_file)
        if not isinstance(info, dict):
            info = {}
        try:
            port = int(info.get("port") or hb.get("port") or 443)
        except Exception:
            port = 443
        running = False
        if info.get("pid") and pid_alive(info["pid"]):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.3)
            try:
                s.connect(("127.0.0.1", port))
                running = True
            except Exception:
                running = False
            finally:
                s.close()
        checks = {
            "files": bool(hb.get("files")), "hashes": bool(hb.get("hashes")),
            "hosts": bool(hb.get("hosts")), "ca": bool(hb.get("ca")),
            "server": bool(running or hb.get("server")),
        }
        patched = all(checks.values())
        return {
            "ok": patched, "patched": patched, "crack_version": VERSION,
            "app_version": hb.get("app_version") or "", "gui_name": hb.get("gui_name") or "",
            "checks": checks, "files": {}, "missing": [], "hash_bad": [],
            "hosts": {"ok": checks["hosts"], "mapped": [], "missing": [], "stale": []},
            "ca": {"ok": checks["ca"], "user": checks["ca"], "machine": checks["ca"],
                   "detail": "trusted in CurrentUser + LocalMachine Root" if checks["ca"] else "not trusted",
                   "hint": "" if checks["ca"] else "CA not trusted in LocalMachine Root (run Repair as admin)"},
            "server": {"running": checks["server"], "port": port, "pid": info.get("pid"),
                       "version": info.get("version")},
            "problems": [],
        }

    def verify_report(self):
        now = time.time()
        with self._lock:
            if self._verify_cache and now - self._verify_cache[0] < self.cache_ttl:
                return self._verify_cache[1]
        rep = None
        if self.core is not None:
            try:
                rep = self.core.verify(pot_dir=self.pot_dir)
            except Exception as e:
                self.log("verify failed: %s" % short_err(e))
        if not isinstance(rep, dict):
            rep = self.fallback_verify()
        with self._lock:
            self._verify_cache = (now, rep)
        return rep

    def compute_auth_state(self):
        if self.core is not None and hasattr(self.core, "auth_verified_state"):
            try:
                st = self.core.auth_verified_state(self.pot_dir, self.config_dir)
                if isinstance(st, dict):
                    return {"ok": bool(st.get("ok")), "reason": str(st.get("reason") or "")}
            except Exception as e:
                self.log("auth_verified_state failed: %s" % short_err(e))
        vpath = os.path.join(self.config_dir, "potassium-auth-verified.json")
        j = read_json(vpath, {})
        if not isinstance(j, dict) or not j:
            return {"ok": False, "reason": "auth not verified yet (run the hidden test)"}
        if j.get("ok") is not True:
            return {"ok": False, "reason": str(j.get("reason") or "auth not verified")}
        sha = sha256_file(os.path.join(self.pot_dir, "bin", "Potassium.dll"))
        if not sha:
            return {"ok": False, "reason": "bin\\Potassium.dll not found; auth not verified"}
        if str(j.get("dll_sha") or "").strip().lower() != sha:
            return {"ok": False, "reason": "bin\\Potassium.dll changed since auth was verified"}
        return {"ok": True, "reason": "auth verified (%s)" % (j.get("by") or "unknown")}

    def refresh_auth_state(self):
        st = self.compute_auth_state()
        with self._lock:
            self.auth_state = st
            changed = self._auth_logged is None or self._auth_logged != st["ok"]
            self._auth_logged = st["ok"]
        if changed:
            if st["ok"]:
                self.log("auth: verified (%s)" % st["reason"])
            else:
                self.log("auth: not verified (%s); attach blocked" % st["reason"])
        return st

    def auth_error_info(self):
        data = read_json(os.path.join(self.config_dir, "potassium-auth-error.json"), {})
        return data if isinstance(data, dict) and data else None

    def build_status(self):
        now = time.time()
        rep = self.verify_report()
        auth = self.refresh_auth_state()
        auth_err = self.auth_error_info()
        watch = read_json(self.watch_file)
        if not isinstance(watch, dict):
            watch = {}
        agent = read_json(self.agent_file)
        if not isinstance(agent, dict):
            agent = {}
        diag = read_json(self.diagnose_file)
        if not isinstance(diag, dict):
            diag = {}
        settings = self.load_settings()
        ub = self.user_bin_status()
        checks = rep.get("checks") if isinstance(rep.get("checks"), dict) else {}
        server = rep.get("server") if isinstance(rep.get("server"), dict) else {}
        hosts = rep.get("hosts") if isinstance(rep.get("hosts"), dict) else {}
        ca = rep.get("ca") if isinstance(rep.get("ca"), dict) else {}
        hb_ts = ts_of(watch.get("ts"))
        hb_age = age_of(now, hb_ts)
        ag_ts = ts_of(agent.get("ts"))
        ag_age = age_of(now, ag_ts)
        dg_ts = ts_of(diag.get("ts"))
        dg_age = age_of(now, dg_ts)
        with self._lock:
            bridge_state = {
                "version": VERSION, "pid": os.getpid(), "started": self.started,
                "api_port": self.api_port, "cdp_port": self.cdp_port, "cdp_enabled": self.cdp_enabled,
                "cdp_available": bool(self.cdp_state["available"]),
                "cdp_connected": bool(self.cdp_state["connected"]),
                "injected": bool(self.cdp_state["injected"]),
                "inject_count": int(self.cdp_state["inject_count"] or 0),
                "target_url": self.cdp_state["target_url"],
                "last_error": self.cdp_state["last_error"],
                "guard_installed": bool(self.cdp_state.get("guard_installed")),
                "attach_blocked": int(self.attach_blocked),
                "core": self.core is not None,
            }
        local_ver = str(rep.get("crack_version") or (self.core.CRACK_VERSION if self.core is not None else VERSION))
        latest = str(watch.get("latest") or "")
        upd = {
            "local": local_ver,
            "latest": latest,
            "latest_ts": ts_of(watch.get("latest_ts")),
            "ok": watch.get("update_ok"),
            "error": watch.get("update_error") or "",
            "ts": ts_of(watch.get("update_ts")),
            "available": bool(latest and ver_tuple(latest) > ver_tuple(local_ver)),
        }
        pause_until = int(settings.get("crack.pause_until") or 0)
        if pause_until and pause_until <= now:
            pause_until = 0
        ff_info = {"preset": "", "label": "", "updated": 0}
        if self.fflags is not None:
            try:
                st_ff = self.fflags.load_state(self.fflags.default_state_path(self.config_dir))
                ff_info = {"preset": st_ff.get("preset") or "",
                           "label": self.fflags.PRESET_LABELS.get(st_ff.get("preset") or "", ""),
                           "updated": st_ff.get("updated") or 0}
            except Exception:
                pass
        failed = None
        for c in agent.get("cases") or []:
            if isinstance(c, dict) and c.get("state") in ("warn", "manual"):
                failed = {"reason": c.get("detail") or c.get("title") or c.get("id") or "problem found",
                          "id": c.get("id"), "state": c.get("state")}
                break
        if failed is None and auth_err:
            failed = {"reason": "auth error: %s" % (auth_err.get("text") or auth_err.get("code")), "id": "auth_error",
                      "state": "warn"}
        all_checks = {
            "files": bool(checks.get("files")),
            "hashes": bool(checks.get("hashes")),
            "hosts": bool(checks.get("hosts")),
            "ca": bool(checks.get("ca")),
            "server": bool(checks.get("server")),
            "user_bin": bool(ub.get("ok")),
        }
        return {
            "ok": True,
            "service": "potassium-panel",
            "panel_version": VERSION,
            "ts": now,
            "crack_version": rep.get("crack_version") or (self.core.CRACK_VERSION if self.core is not None else VERSION),
            "patched": bool(rep.get("patched")),
            "potassium": {
                "app_version": rep.get("app_version") or watch.get("app_version") or "",
                "gui_name": rep.get("gui_name") or watch.get("gui_name") or "",
            },
            "checks": all_checks,
            "files": {
                "ok": all_checks["files"] and all_checks["hashes"],
                "missing": rep.get("missing") or [],
                "hash_bad": rep.get("hash_bad") or [],
            },
            "server": {
                "running": bool(server.get("running")),
                "port": server.get("port") or watch.get("port") or 443,
                "pid": server.get("pid") or watch.get("server_pid"),
                "version": server.get("version") or watch.get("server_version"),
            },
            "hosts": {
                "ok": bool(hosts.get("ok")),
                "mapped": hosts.get("mapped") or [],
                "missing": hosts.get("missing") or [],
                "stale": hosts.get("stale") or [],
                "detail": "on" if hosts.get("ok") else "off",
            },
            "ca": {
                "ok": bool(ca.get("ok")),
                "user": bool(ca.get("user")),
                "machine": bool(ca.get("machine")),
                "detail": ca.get("detail") or ("trusted" if ca.get("ok") else "not trusted"),
                "hint": ca.get("hint") or "",
            },
            "user_bin": {
                "ok": bool(ub.get("ok")),
                "exists": bool(ub.get("exists")),
                "username": ub.get("username"),
                "detail": ub.get("detail") or "",
            },
            "auth_verified": {"ok": bool(auth.get("ok")), "reason": auth.get("reason") or ""},
            "auth_error": auth_err,
            "attach_blocked": int(self.attach_blocked),
            "auto_blocked": int(self.auto_blocked),
            "pause_until": pause_until,
            "update": upd,
            "fflags": ff_info,
            "failed": failed,
            "changelog_url": self.changelog_url,
            "releases_url": "https://github.com/ezurinho/potassium-crack/releases/latest",
            "watcher": {
                "alive": bool(hb_age is not None and hb_age < WATCH_ALIVE_SECONDS),
                "age": hb_age,
                "ts": hb_ts,
                "version": watch.get("version"),
                "patched": bool(watch.get("patched")),
                "latest": watch.get("latest"),
                "latest_ts": watch.get("latest_ts"),
                "update_ok": watch.get("update_ok"),
                "update_error": watch.get("update_error") or "",
                "update_ts": watch.get("update_ts"),
                "update_available": bool(watch.get("update_available")),
                "agent_status": watch.get("agent_status"),
                "agent_summary": watch.get("agent_summary"),
                "auth_verified": bool(watch.get("auth_verified")),
            },
            "agent": {
                "status": agent.get("status"),
                "summary": agent.get("summary"),
                "ts": ag_ts,
                "age": ag_age,
                "alive": bool(ag_age is not None and ag_age <= AGENT_ALIVE_SECONDS),
                "case_no": agent.get("case_no") or 0,
                "case": agent.get("case"),
                "fixes": agent.get("fixes") or 0,
                "checks": agent.get("checks"),
                "state": agent.get("state") or {},
                "learned": agent.get("learned") or {},
                "cases": agent.get("cases") or [],
                "history": (agent.get("history") or [])[-8:],
                "fixed": agent.get("fixed") or [],
            },
            "diagnose": {
                "ts": dg_ts,
                "age": dg_age,
                "ok": bool(diag.get("ok")),
                "items": diag.get("items") or [],
                "problems": diag.get("problems") or [],
            },
            "settings": settings,
            "problems": rep.get("problems") or [],
            "bridge": bridge_state,
        }

    # ---- actions

    def roblox_running(self):
        if self.core is not None:
            try:
                pids = self.core.find_process_pids("RobloxPlayerBeta.exe")
                if pids:
                    return list(pids)
            except Exception:
                pass
        try:
            r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq RobloxPlayerBeta.exe", "/FO", "CSV", "/NH"],
                               capture_output=True, text=True, timeout=10,
                               creationflags=getattr(self.core, "NO_WINDOW", 0x08000000) if self.core is not None else 0x08000000)
            out = []
            for line in (r.stdout or "").splitlines():
                parts = [x.strip('"') for x in line.split('","')]
                if len(parts) > 1 and parts[0].lower() == "robloxplayerbeta.exe":
                    try:
                        out.append(int(parts[1]))
                    except ValueError:
                        pass
            return out
        except Exception:
            return []

    def find_roblox_exe(self):
        la = os.environ.get("LOCALAPPDATA") or ""
        roots = []
        if la:
            for strap in ("Fishstrap", "Bloxstrap", "Froststrap", "Voidstrap", "Hydroxide", "Roblox"):
                roots.append(os.path.join(la, strap, "Versions"))
        cands = []
        for root in roots:
            try:
                for path in glob.glob(os.path.join(root, "version-*", "RobloxPlayerBeta.exe")):
                    try:
                        cands.append((os.path.getmtime(path), path))
                    except OSError:
                        pass
            except Exception:
                pass
        if not cands:
            return ""
        cands.sort(reverse=True)
        return cands[0][1]

    def launch_roblox(self):
        pids = self.roblox_running()
        if pids:
            return {"ok": True, "action": "launch_roblox", "started": False, "already": True,
                    "pids": pids, "detail": "Roblox is already running"}
        exe = self.find_roblox_exe()
        if not exe or not os.path.isfile(exe):
            return {"ok": False, "action": "launch_roblox", "started": False,
                    "error": "RobloxPlayerBeta.exe not found"}
        try:
            proc = subprocess.Popen(
                [exe], cwd=os.path.dirname(exe),
                creationflags=0x00000008 | 0x00000200,
                close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except Exception as e:
            self.log("launch_roblox failed: %s" % short_err(e))
            return {"ok": False, "action": "launch_roblox", "started": False, "error": short_err(e)}
        self.log("launch_roblox: started %s pid=%s" % (exe, proc.pid))
        return {"ok": True, "action": "launch_roblox", "started": True, "pid": proc.pid, "exe": exe}

    def do_action(self, name):
        if name == "launch_roblox":
            return self.launch_roblox()
        key = ACTIONS.get(name)
        if not key:
            return None
        value = int(time.time() * 1000)
        data = read_json(self.crack_settings_file)
        if not isinstance(data, dict):
            data = {}
        if name == "pause":
            cur = int(data.get(key) or 0)
            value = 0 if cur > time.time() else int(time.time()) + PAUSE_SECONDS
        data[key] = value
        if not write_json_atomic(self.crack_settings_file, data, indent=2):
            return {"ok": False, "error": "cannot write settings file", "path": self.crack_settings_file}
        self.log("action %s -> %s=%s" % (name, key, value))
        res = {"ok": True, "action": name, "key": key, "ts": value, "value": value}
        if name == "start_watcher":
            ws = self.try_start_watcher()
            if ws is not None:
                res["watcher_start"] = ws
        return res

    def tail_logs(self, limit=LOG_TAIL):
        lines = []
        for path in (self.autopatch_log, self.log_file):
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        line = line.rstrip("\r\n")
                        if line.strip():
                            lines.append(line[-400:])
            except OSError:
                continue
        return {"ok": True, "lines": lines[-int(limit):]}

    def changelog(self, force=False):
        now = time.time()
        with self._changelog_lock:
            ts, cached = self._changelog
            if not force and cached is not None and now - ts < 600:
                return cached
        out = {"ok": False, "version": "", "body": "", "error": ""}
        try:
            req = urllib.request.Request(self.changelog_url, headers={
                "User-Agent": "PotassiumCrack/" + VERSION, "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=8) as r:
                j = json.loads(r.read().decode("utf-8", "replace"))
            if isinstance(j, dict):
                out = {"ok": bool(j.get("body")), "version": str(j.get("tag_name") or j.get("name") or ""),
                       "body": str(j.get("body") or ""), "error": "" if j.get("body") else "empty changelog"}
        except Exception as e:
            out["error"] = short_err(e)
        with self._changelog_lock:
            self._changelog = (now, out)
        return out

    def fflags_status(self):
        if self.fflags is None:
            return {"ok": False, "error": "fflags presets not available", "preset": "", "presets": list(FFLAGS_PRESETS)}
        try:
            st = self.fflags.status(config_dir=self.config_dir)
            st["ok"] = True
            return st
        except Exception as e:
            return {"ok": False, "error": short_err(e), "preset": "", "presets": list(FFLAGS_PRESETS)}

    def fflags_apply(self, preset):
        if self.fflags is None:
            return {"ok": False, "error": "fflags presets not available"}
        try:
            res = self.fflags.apply_preset(preset, config_dir=self.config_dir)
        except Exception as e:
            return {"ok": False, "error": short_err(e)}
        self.log("fflags preset %s -> ok=%s dirs=%s/%s" % (preset, res.get("ok"), res.get("count"), res.get("total")))
        return res

    def do_setting(self, name, value):
        if name not in SETTING_KEYS:
            return None
        value = bool(value)
        data = read_json(self.crack_settings_file)
        if not isinstance(data, dict):
            data = {}
        data[name] = value
        if not write_json_atomic(self.crack_settings_file, data, indent=2):
            return {"ok": False, "error": "cannot write settings file", "path": self.crack_settings_file}
        self.log("setting %s=%s" % (name, value))
        return {"ok": True, "key": name, "value": value}

    def try_start_watcher(self):
        if self.no_spawn:
            return {"ok": True, "skipped": True, "detail": "watcher start disabled (--no-spawn)"}
        if self.core is None:
            return {"ok": False, "skipped": True, "detail": "potassium_core.py not available"}
        age = age_of(time.time(), read_json(self.watch_file).get("ts"))
        if age is not None and age < WATCH_ALIVE_SECONDS:
            return {"ok": True, "started": False, "detail": "watcher already running"}
        try:
            r = self.core.watcher_start(pot_dir=self.pot_dir)
        except Exception as e:
            r = {"ok": False, "detail": "watcher start failed: %s" % short_err(e)}
        self.log("start_watcher: %s" % (r.get("detail") if isinstance(r, dict) else r))
        return r if isinstance(r, dict) else {"ok": bool(r), "detail": str(r)}

    # ---- panel.js + CDP injection

    def panel_source(self):
        try:
            mtime = os.path.getmtime(self.panel_js)
        except OSError:
            if not self._panel_warned:
                self._panel_warned = True
                self.log("panel.js not found at %s" % self.panel_js)
            return None
        with self._lock:
            if self._panel_cache[0] != mtime:
                try:
                    with open(self.panel_js, "r", encoding="utf-8") as f:
                        self._panel_cache = (mtime, f.read())
                except Exception as e:
                    self.log("cannot read panel.js: %s" % short_err(e))
                    return None
            src = self._panel_cache[1]
        prefix = []
        if self.token:
            prefix.append("window.__PC_TOKEN__ = %s;" % json.dumps(self.token))
        if self.api_port != DEFAULT_API_PORT:
            prefix.append("window.__PC_API__ = %s;" % json.dumps("http://%s:%d" % (DEFAULT_API_HOST, self.api_port)))
        return ("\n".join(prefix) + "\n" + src) if prefix else src

    def _set_cdp_state(self, **kw):
        with self._lock:
            self.cdp_state.update(kw)

    def cdp_note(self, text):
        if text != self._cdp_note:
            self._cdp_note = text
            if text:
                self.log("cdp: " + text)

    def cdp_loop(self):
        while not self.stop_event.is_set():
            try:
                self.cdp_tick()
            except Exception:
                self.log("cdp loop error: " + traceback.format_exc().replace("\n", " | ")[:400])
            self.stop_event.wait(self.poll_interval)

    def cdp_tick(self):
        try:
            targets = http_get_json("http://%s:%d/json" % (DEFAULT_API_HOST, self.cdp_port), timeout=1.2)
        except Exception:
            self._set_cdp_state(available=False)
            if self.cdp_client is not None:
                self.close_cdp("cdp port closed")
            self.cdp_note("port %d not answering" % self.cdp_port)
            return
        target = pick_target(targets if isinstance(targets, list) else [])
        self._set_cdp_state(available=bool(target))
        if not target:
            if self.cdp_client is not None:
                self.close_cdp("target gone")
            self.cdp_note("port %d is up, waiting for the tauri.localhost page" % self.cdp_port)
            return
        ws_url = str(target.get("webSocketDebuggerUrl") or "")
        tid = target.get("id")
        if self.cdp_client is not None and (tid != self.cdp_target_id or ws_url != self.cdp_ws_url):
            self.close_cdp("target changed")
        if self.cdp_client is None:
            self.cdp_connect(target)
            return
        self._ticks += 1
        try:
            self.cdp_sync(self.cdp_client, inject_missing=True)
        except Exception as e:
            self.close_cdp("connection lost (%s)" % short_err(e, 100))

    def cdp_connect(self, target):
        source = self.panel_source()
        if not source:
            return
        ws_url = str(target.get("webSocketDebuggerUrl") or "")
        if not ws_url:
            self.cdp_note("target has no webSocketDebuggerUrl")
            return
        try:
            cdp = CDPClient(ws_url, timeout=5.0)
        except Exception as e:
            self._set_cdp_state(connected=False, injected=False, last_error=short_err(e))
            self.cdp_note("connect failed (%s)" % short_err(e, 100))
            return
        self.cdp_client = cdp
        self.cdp_target_id = target.get("id")
        self.cdp_ws_url = ws_url
        self._set_cdp_state(connected=True, target_url=str(target.get("url") or ""), last_error=None)
        try:
            try:
                cdp.send("Page.enable", timeout=5.0)
            except RuntimeError as e:
                self.log("cdp Page.enable error: %s" % short_err(e))
            self.cdp_inject(cdp, "first sight")
            self.cdp_note("")
        except Exception as e:
            self._set_cdp_state(last_error=short_err(e))
            self.close_cdp("inject failed (%s)" % short_err(e, 100))

    def _add_document_script(self, cdp, source, timeout=8.0):
        try:
            return cdp.send(
                "Page.addScriptToEvaluateOnNewDocument",
                {"source": source, "runImmediately": True},
                timeout=timeout,
            )
        except RuntimeError:
            return cdp.send(
                "Page.addScriptToEvaluateOnNewDocument", {"source": source}, timeout=timeout)

    def cdp_inject_guard(self, cdp, why="first sight"):
        try:
            added = self._add_document_script(cdp, GUARD_JS)
            res = cdp.send("Runtime.evaluate", {"expression": GUARD_JS, "returnByValue": True}, timeout=8.0)
        except Exception as e:
            self._set_cdp_state(last_error=short_err(e))
            raise
        err = None
        if isinstance(res, dict) and res.get("exceptionDetails"):
            det = res.get("exceptionDetails") or {}
            ex = det.get("exception") or {}
            err = str(ex.get("description") or det.get("text") or "guard threw")[:300]
        with self._lock:
            self.cdp_state["guard_installed"] = err is None
            self.cdp_state["guard_at"] = time.time()
        self.log("cdp: injected auth guard (%s, %d bytes, script=%s)%s" % (
            why, len(GUARD_JS), (added or {}).get("identifier"), (" error=" + err) if err else ""))
        return err is None

    def cdp_sync(self, cdp, inject_missing=False):
        st = self.refresh_auth_state()
        res = cdp.send(
            "Runtime.evaluate",
            {"expression": auth_sync_js(bool(st.get("ok"))), "returnByValue": True},
            timeout=4.0,
        )
        val = ((res or {}).get("result") or {}).get("value")
        if not isinstance(val, dict):
            return val
        blocked = int(val.get("blocked") or 0)
        if blocked > 0:
            with self._lock:
                self.attach_blocked += blocked
            self.log("blocked attach call x%d (auth not verified)" % blocked)
        auto = int(val.get("auto") or 0)
        if auto > 0:
            with self._lock:
                self.auto_blocked += auto
            self.log("blocked auto attach call x%d (auto attach removed)" % auto)
        if inject_missing:
            if val.get("present") is False and self.presence_every > 0 and self._ticks % self.presence_every == 0:
                self.cdp_inject(cdp, "panel missing")
            elif val.get("guard") is False:
                self.cdp_inject_guard(cdp, "guard missing")
        return val

    def cdp_inject(self, cdp, why):
        source = self.panel_source()
        if not source:
            return False
        try:
            self.cdp_inject_guard(cdp, why)
            added = self._add_document_script(cdp, source)
            res = cdp.send("Runtime.evaluate", {"expression": source, "returnByValue": True}, timeout=8.0)
            self.cdp_sync(cdp, inject_missing=False)
        except Exception as e:
            self._set_cdp_state(injected=False, last_error=short_err(e))
            raise
        err = None
        if isinstance(res, dict) and res.get("exceptionDetails"):
            det = res.get("exceptionDetails") or {}
            ex = det.get("exception") or {}
            err = str(ex.get("description") or det.get("text") or "panel.js threw")[:300]
        with self._lock:
            self.cdp_state["injected"] = err is None
            self.cdp_state["injected_at"] = time.time()
            self.cdp_state["inject_count"] = int(self.cdp_state.get("inject_count") or 0) + 1
            self.cdp_state["last_error"] = err
        self.log("cdp: injected panel.js (%s, %d bytes, script=%s)%s" % (
            why, len(source), (added or {}).get("identifier"), (" error=" + err) if err else ""))
        return err is None

    def close_cdp(self, reason=None):
        c = self.cdp_client
        self.cdp_client = None
        self.cdp_target_id = None
        self.cdp_ws_url = None
        self._set_cdp_state(connected=False, injected=False, guard_installed=False)
        if c is not None:
            try:
                c.close()
            except Exception:
                pass
        if reason:
            self.log("cdp: closed (%s)" % reason)

    # ---- lifecycle

    def _pid_name(self, pid):
        if self.core is not None:
            try:
                return self.core.pid_name(pid)
            except Exception:
                return ""
        return ""

    def start(self):
        os.makedirs(self.config_dir, exist_ok=True)
        existing = read_json(self.pid_file)
        if isinstance(existing, dict) and existing.get("pid"):
            try:
                epid = int(existing["pid"])
            except Exception:
                epid = 0
            ts = existing.get("ts") or 0
            if epid and epid != os.getpid() and pid_same_as(epid, ts):
                name = self._pid_name(epid)
                if not name or "python" in name.lower():
                    self._already_running = True
                    self.log("already running (pid %d); exiting" % epid)
                    return None
        handler = type("BoundControlHandler", (ControlHandler,), {})
        try:
            httpd = ControlServer((DEFAULT_API_HOST, self.api_port), handler, self)
        except OSError as e:
            self.log("cannot bind %s:%d (%s)" % (DEFAULT_API_HOST, self.api_port, e))
            return None
        self.httpd = httpd
        write_json_atomic(self.pid_file, {
            "pid": os.getpid(), "version": VERSION, "port": self.api_port, "cdp_port": self.cdp_port,
            "script": self.script_path, "ts": time.time(),
        }, indent=2)
        atexit.register(self.cleanup)
        for sig in ("SIGINT", "SIGTERM"):
            try:
                signal.signal(getattr(signal, sig), self._on_signal)
            except Exception:
                pass
        for note in self._notes:
            self.log(note)
        self._notes = []
        if self.cdp_enabled:
            self.cdp_thread = threading.Thread(target=self.cdp_loop, name="pc-cdp", daemon=True)
            self.cdp_thread.start()
        self.log("started pid=%d api=http://%s:%d cdp_port=%d cdp=%s core=%s config=%s" % (
            os.getpid(), DEFAULT_API_HOST, self.api_port, self.cdp_port,
            "on" if self.cdp_enabled else "off", "yes" if self.core is not None else "no", self.config_dir))
        return httpd

    def _on_signal(self, signum, frame):
        self.stop_event.set()
        threading.Thread(target=self._shutdown_http, daemon=True).start()

    def _shutdown_http(self):
        try:
            if self.httpd is not None:
                self.httpd.shutdown()
        except Exception:
            pass

    def cleanup(self):
        self.stop_event.set()
        try:
            self.close_cdp()
        except Exception:
            pass
        try:
            cur = read_json(self.pid_file)
            if isinstance(cur, dict) and int(cur.get("pid") or 0) == os.getpid():
                os.remove(self.pid_file)
        except Exception:
            pass

    def stop(self):
        self.stop_event.set()
        self.cleanup()
        self.log("stopped")

    def serve(self):
        httpd = self.start()
        if httpd is None:
            return 0 if self._already_running else 1
        try:
            httpd.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            pass
        finally:
            try:
                httpd.server_close()
            except Exception:
                pass
            self.stop()
        return 0


# --------------------------------------------------------------------------- CLI


def fetch_running_status(port, token=""):
    url = "http://%s:%d/status" % (DEFAULT_API_HOST, int(port))
    headers = {"X-Panel-Token": token} if token else {}
    req = urllib.request.Request(url, headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=15.0) as r:
            return json.loads(r.read().decode("utf-8", "replace")), None
    except Exception as e:
        return None, short_err(e)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Potassium Crack panel bridge (hidden helper).")
    p.add_argument("--port", type=int, default=DEFAULT_API_PORT, help="control API port (default 18445)")
    p.add_argument("--cdp-port", type=int, default=DEFAULT_CDP_PORT, help="WebView2 CDP port (default 9333)")
    p.add_argument("--config-dir", default=None, help="Config folder (default %%LOCALAPPDATA%%\\Potassium\\Config)")
    p.add_argument("--pot-dir", default=None, help="Potassium install folder")
    p.add_argument("--repo-dir", default=None, help="folder with potassium_core.py")
    p.add_argument("--panel-js", default=None, help="path to panel.js")
    p.add_argument("--user-bin", default=None, help="path to user.bin")
    p.add_argument("--hashes-file", default=None, help=argparse.SUPPRESS)
    p.add_argument("--hosts-file", default=None, help=argparse.SUPPRESS)
    p.add_argument("--ca-cert", default=None, help=argparse.SUPPRESS)
    p.add_argument("--poll-interval", type=float, default=DEFAULT_POLL, help="CDP poll seconds (default 2)")
    p.add_argument("--presence-every", type=int, default=DEFAULT_PRESENCE_EVERY,
                   help="check the panel is still in the page every N polls (0 = off)")
    p.add_argument("--cache-ttl", type=float, default=DEFAULT_CACHE_TTL,
                   help="verify() cache seconds (default 3.0)")
    p.add_argument("--token", default=None, help="optional API token (default env POTASSIUM_PANEL_TOKEN or none)")
    p.add_argument("--no-cdp", action="store_true", help="do not poll or inject through CDP")
    p.add_argument("--no-spawn", action="store_true", help="never start the watcher from /action?name=start_watcher")
    p.add_argument("--once", action="store_true", help="print the status JSON once and exit")
    p.add_argument("--status", action="store_true", help="print /status from the running helper and exit")
    return p.parse_args(argv)


def main(argv=None):
    opts = parse_args(argv)
    bridge = Bridge(opts)
    if opts.once:
        print(json.dumps(bridge.build_status(), indent=2, ensure_ascii=False))
        return 0
    if opts.status:
        st, err = fetch_running_status(bridge.api_port, bridge.token)
        if st is None:
            print(json.dumps({"ok": False, "error": "Crack helper is not running.", "detail": err}, indent=2))
            return 1
        print(json.dumps(st, indent=2, ensure_ascii=False))
        return 0
    return bridge.serve()


if __name__ == "__main__":
    sys.exit(main())
