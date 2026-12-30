#!/usr/bin/env python3
"""Potassium local auth server launcher.

Starts the local HTTPS API (..\\https\\api_server.py) and the local TLS WebSocket
auth server (..\\wss\\wss_auth.py) when they are present, behind one listener on
127.0.0.1:443. The listener reads the TLS server name (SNI) and forwards the
connection: auth-3430394859384.potassium.pro goes to the WSS server, every other
name goes to the HTTPS API server.

Usage:
  python authsrv.py [--port 443] [--api-port 18443] [--wss-port 18444]
                    [--pot-dir DIR] [--pid-file PATH] [--http-port 0] [--check]
"""
import argparse
import importlib.util
import json
import os
import signal
import socket
import struct
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
POT_ROOT = os.path.dirname(HERE)
HTTPS_DIR = os.path.join(POT_ROOT, "https")
WSS_DIR = os.path.join(POT_ROOT, "wss")
if not os.path.isfile(os.path.join(HTTPS_DIR, "api_server.py")):
    HTTPS_DIR = HERE
if not os.path.isfile(os.path.join(WSS_DIR, "wss_auth.py")):
    WSS_DIR = HERE
DEFAULT_POT_DIR = os.environ.get("POTASSIUM_DIR") or r"C:\Games\jsjsjsjs\Roblox\OpXOyuApWKTlFzrV"
AUTH_PREFIX = "auth-"
LOG_PATH = ""
_CONSOLE = sys.stdout is not None
CRACK_VERSION = "0.1.0"
try:
    import potassium_core as core
    CRACK_VERSION = core.CRACK_VERSION
    DEFAULT_POT_DIR = core.POT_DIR
except Exception:
    core = None


def _log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg)
    if LOG_PATH:
        try:
            folder = os.path.dirname(LOG_PATH)
            if folder:
                os.makedirs(folder, exist_ok=True)
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass
    if _CONSOLE:
        try:
            print(line, flush=True)
        except Exception:
            pass


def _redirect_output(log_path):
    try:
        folder = os.path.dirname(log_path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        f = open(log_path, "a", encoding="utf-8", buffering=1)
    except Exception:
        return None
    if sys.stdout is None:
        sys.stdout = f
    if sys.stderr is None:
        sys.stderr = f
    return f


def _load_module(dirs, names, attrs):
    for folder in dirs:
        if not folder or not os.path.isdir(folder):
            continue
        if folder not in sys.path:
            sys.path.insert(0, folder)
        for name in names:
            path = os.path.join(folder, name + ".py")
            if not os.path.isfile(path):
                continue
            modname = "potassium_srv_%s_%s" % (os.path.basename(folder).lower() or "repo", name)
            try:
                spec = importlib.util.spec_from_file_location(modname, path)
                mod = importlib.util.module_from_spec(spec)
                sys.modules[modname] = mod
                spec.loader.exec_module(mod)
            except Exception as e:
                _log("authsrv: import %s failed: %s" % (path, e))
                continue
            if all(hasattr(mod, a) for a in attrs):
                return {"name": name, "module": mod, "path": path}
    return None


def _ensure_certs(https_dir, cert, key):
    if os.path.isfile(cert) and os.path.isfile(key):
        return True
    certs_py = os.path.join(https_dir, "certs.py")
    if not os.path.isfile(certs_py):
        return False
    try:
        if https_dir not in sys.path:
            sys.path.insert(0, https_dir)
        spec = importlib.util.spec_from_file_location("potassium_srv_certs", certs_py)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["potassium_srv_certs"] = mod
        spec.loader.exec_module(mod)
        mod.ensure(os.path.dirname(cert), verbose=False)
    except Exception as e:
        _log("authsrv: cert generation failed: %s" % e)
    return os.path.isfile(cert) and os.path.isfile(key)


def _port_open(port, host="127.0.0.1", timeout=0.3):
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            s.connect((host, int(port)))
            return True
        finally:
            s.close()
    except Exception:
        return False


def parse_sni(data):
    """Return the TLS server name (SNI) from a ClientHello record, or ''."""
    try:
        if len(data) < 5 or data[0] != 0x16:
            return ""
        rec_len = struct.unpack(">H", data[3:5])[0]
        if len(data) < 5 + rec_len:
            return ""
        body = data[5:5 + rec_len]
        if len(body) < 42 or body[0] != 0x01:
            return ""
        p = 4 + 2 + 32
        sid_len = body[p]
        p += 1 + sid_len
        if p + 2 > len(body):
            return ""
        cs_len = struct.unpack(">H", body[p:p + 2])[0]
        p += 2 + cs_len
        if p >= len(body):
            return ""
        comp_len = body[p]
        p += 1 + comp_len
        if p + 2 > len(body):
            return ""
        ext_len = struct.unpack(">H", body[p:p + 2])[0]
        p += 2
        end = min(len(body), p + ext_len)
        while p + 4 <= end:
            etype, elen = struct.unpack(">HH", body[p:p + 4])
            p += 4
            if p + elen > end:
                break
            if etype == 0:
                q = p + 2
                while q + 3 <= p + elen:
                    ntype = body[q]
                    nlen = struct.unpack(">H", body[q + 1:q + 3])[0]
                    q += 3
                    if ntype == 0 and q + nlen <= p + elen:
                        return body[q:q + nlen].decode("ascii", "replace").lower()
                    q += nlen
            p += elen
    except Exception:
        return ""
    return ""


def _pipe(a, b):
    def one(src, dst):
        try:
            while True:
                data = src.recv(65536)
                if not data:
                    break
                dst.sendall(data)
        except Exception:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_WR)
            except Exception:
                pass

    t = threading.Thread(target=one, args=(b, a), daemon=True)
    t.start()
    one(a, b)
    t.join(timeout=30)
    for s in (a, b):
        try:
            s.close()
        except Exception:
            pass


class SniRouter(threading.Thread):
    def __init__(self, host, port, api_addr, wss_addr, stop_event):
        super().__init__(daemon=True, name="potassium-sni-router")
        self.host = host
        self.port = int(port)
        self.api_addr = api_addr
        self.wss_addr = wss_addr
        self.stop_event = stop_event
        self.sock = None
        self.ready = threading.Event()
        self.error = None

    def run(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            srv.bind((self.host, self.port))
            srv.listen(64)
            srv.settimeout(0.5)
        except Exception as e:
            self.error = str(e)
            self.ready.set()
            try:
                srv.close()
            except Exception:
                pass
            return
        self.sock = srv
        self.ready.set()
        while not self.stop_event.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()
        try:
            srv.close()
        except Exception:
            pass

    def _handle(self, conn):
        up = None
        try:
            conn.settimeout(10)
            head = b""
            while len(head) < 5:
                chunk = conn.recv(5 - len(head))
                if not chunk:
                    return
                head += chunk
            if head[0] == 0x16:
                need = 5 + struct.unpack(">H", head[3:5])[0]
                need = min(need, 5 + 16384)
                while len(head) < need:
                    chunk = conn.recv(need - len(head))
                    if not chunk:
                        break
                    head += chunk
            sni = parse_sni(head)
            target = self.wss_addr if sni.startswith(AUTH_PREFIX) else self.api_addr
            up = socket.create_connection(target, timeout=10)
            up.settimeout(None)
            conn.settimeout(None)
            if head:
                up.sendall(head)
            _pipe(conn, up)
        except Exception:
            try:
                conn.close()
            except Exception:
                pass
            if up is not None:
                try:
                    up.close()
                except Exception:
                    pass


def _run_api(info, host, port, cert, key, pot_dir, repo_dir, log_path, http_port):
    argv = ["--host", host, "--port", str(port), "--cert", cert, "--key", key,
            "--repo-dir", repo_dir, "--bin-dir", os.path.join(pot_dir, "bin"), "--log", log_path]
    if http_port:
        argv += ["--http-port", str(http_port)]
    info["module"].main(argv)


def _run_wss(info, host, port, cert, key, static_key, log_path):
    argv = ["--host", host, "--port", str(port), "--cert", cert, "--key", key,
            "--static-key-file", static_key, "--log", log_path, "--quiet"]
    info["module"].main(argv)


def build_parser():
    parser = argparse.ArgumentParser(description="Potassium local auth server launcher (HTTPS API + WSS auth).")
    parser.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=443, help="public TLS port (default: 443)")
    parser.add_argument("--api-port", type=int, default=18443, help="internal HTTPS API port (default: 18443)")
    parser.add_argument("--wss-port", type=int, default=18444, help="internal WSS auth port (default: 18444)")
    parser.add_argument("--http-port", type=int, default=0, help="optional plain HTTP port passed to the API server")
    parser.add_argument("--pot-dir", default=DEFAULT_POT_DIR, help="Potassium install folder")
    parser.add_argument("--repo-dir", default=HERE, help="repo folder with hashes.json")
    parser.add_argument("--cert", default="", help="TLS certificate PEM (default: ..\\https\\server.crt)")
    parser.add_argument("--key", default="", help="TLS private key PEM (default: ..\\https\\server.key)")
    parser.add_argument("--pid-file", default="", help="write the server PID and version to this file")
    parser.add_argument("--check", action="store_true", help="print what would run as JSON and exit")
    return parser


def main(argv=None):
    global LOG_PATH
    args = build_parser().parse_args(argv)
    pid_path = args.pid_file
    if pid_path:
        log_dir = os.path.dirname(pid_path)
    elif core is not None:
        log_dir = core.CONFIG_DIR
    else:
        log_dir = HERE
    LOG_PATH = "" if args.check else os.path.join(log_dir, "potassium-authsrv.log")
    if not args.check:
        _redirect_output(LOG_PATH)

    cert = args.cert or os.path.join(HTTPS_DIR, "server.crt")
    key = args.key or os.path.join(HTTPS_DIR, "server.key")
    static_key = os.path.join(WSS_DIR, "static_key.json")
    api = _load_module([HTTPS_DIR, HERE], ["api_server", "https_server", "server", "local_auth"], ["main"])
    wss = _load_module([WSS_DIR, HERE], ["wss_auth", "wss_server", "server"], ["main"])

    summary = {
        "version": CRACK_VERSION,
        "host": args.host,
        "port": args.port,
        "api_port": args.api_port,
        "wss_port": args.wss_port,
        "pot_dir": args.pot_dir,
        "api": api["path"] if api else None,
        "wss": wss["path"] if wss else None,
        "cert": cert,
        "key": key,
        "static_key": static_key,
        "pid_file": pid_path,
    }
    if args.check:
        print(json.dumps(summary, indent=2))
        return 0
    if api is None and wss is None:
        _log("authsrv: no server code found in %s or %s" % (HTTPS_DIR, WSS_DIR))
        return 1
    if (api is not None or wss is not None) and not _ensure_certs(HTTPS_DIR, cert, key):
        _log("authsrv: certificate or key not found (%s, %s)" % (cert, key))
        return 2

    stop_event = threading.Event()
    threads = []
    if api is not None:
        t = threading.Thread(target=_run_api, name="potassium-api",
                             args=(api, args.host, args.api_port, cert, key, args.pot_dir, args.repo_dir,
                                   os.path.join(HTTPS_DIR, "api.log"), args.http_port), daemon=True)
        t.start()
        threads.append(t)
    if wss is not None:
        t = threading.Thread(target=_run_wss, name="potassium-wss",
                             args=(wss, args.host, args.wss_port, cert, key, static_key,
                                   os.path.join(WSS_DIR, "wss.log")), daemon=True)
        t.start()
        threads.append(t)

    deadline = time.time() + 10.0
    while time.time() < deadline:
        api_ok = api is None or _port_open(args.api_port, args.host)
        wss_ok = wss is None or _port_open(args.wss_port, args.host)
        if api_ok and wss_ok:
            break
        time.sleep(0.2)
    api_ok = api is not None and _port_open(args.api_port, args.host)
    wss_ok = wss is not None and _port_open(args.wss_port, args.host)
    if (api is not None and not api_ok) or (wss is not None and not wss_ok):
        _log("authsrv: upstream not ready (api=%s wss=%s)" % (api_ok, wss_ok))
        return 1

    router = SniRouter(args.host, args.port, (args.host, args.api_port), (args.host, args.wss_port), stop_event)
    router.start()
    router.ready.wait(5.0)
    if router.error:
        _log("authsrv: cannot listen on %s:%d: %s" % (args.host, args.port, router.error))
        return 1

    if core is not None:
        core.write_pid_file(os.getpid(), version=CRACK_VERSION, port=args.port, api_port=args.api_port,
                            wss_port=args.wss_port, path=pid_path or core.PID_FILE, script=os.path.abspath(__file__))
    elif pid_path:
        try:
            os.makedirs(os.path.dirname(pid_path) or ".", exist_ok=True)
            with open(pid_path, "w", encoding="utf-8") as f:
                json.dump({"pid": os.getpid(), "version": CRACK_VERSION, "port": args.port,
                           "api_port": args.api_port, "wss_port": args.wss_port, "ts": time.time()}, f, indent=2)
        except Exception:
            pass
    _log("authsrv: listening on %s:%d (api=%s wss=%s)" % (args.host, args.port, api_ok, wss_ok))

    def _stop(*_a):
        stop_event.set()

    for sig in (getattr(signal, "SIGINT", None), getattr(signal, "SIGTERM", None)):
        if sig is None:
            continue
        try:
            signal.signal(sig, _stop)
        except Exception:
            pass
    try:
        while not stop_event.is_set():
            stop_event.wait(0.5)
    except KeyboardInterrupt:
        stop_event.set()
    if core is not None:
        core.remove_pid_file(pid_path or core.PID_FILE)
    _log("authsrv: stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
