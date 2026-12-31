#!/usr/bin/env python3
"""Potassium Setup: installs the local auth crack for Potassium 2.7.x.

Plan A (hybrid):
  1. fake user.bin in %APPDATA%\\com.pot.potassium-tauri (skips the login screen)
  2. POTASSIUM-CRACK hosts block with only 127.0.0.1 auth-3430394859384.potassium.pro
  3. local root CA trusted in the CurrentUser Root and LocalMachine Root stores
  4. local auth server (authsrv.py) on 127.0.0.1:443, started hidden with pythonw
  5. watcher PotassiumAutoPatch registered as a scheduled task and started

Modes:
  python PotassiumSetup.py                 Tkinter GUI (Install and Repair buttons)
  python PotassiumSetup.py --silent        hidden install, log to Crack\\setup.log and stdout
  python PotassiumSetup.py --repair        hidden repair, log to Crack\\setup.log and stdout
  python PotassiumSetup.py --silent --repair  hidden repair
  python PotassiumSetup.py --test DIR      sandbox mode, nothing real is changed
"""
import base64
import datetime
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(HERE)
if REPO_DIR not in sys.path:
    sys.path.insert(0, REPO_DIR)

import potassium_core as core

APP_NAME = "PotassiumSetup"
TASK_NAME = "PotassiumAutoPatch"
DEFAULT_POT_DIR = r"C:\Games\jsjsjsjs\Roblox\OpXOyuApWKTlFzrV"
REAL_HOSTS_FILE = r"C:\Windows\System32\drivers\etc\hosts"
TAURI_DIR = "com.pot.potassium-tauri"
USER_BIN_USERNAME = "local"
JWT_YEARS = 10
RENEW_MARGIN = 3600

HOSTS_MARK = "POTASSIUM-CRACK"
HOSTS_START = "# POTASSIUM-CRACK start"
HOSTS_END = "# POTASSIUM-CRACK end"
HOSTS_IP = "127.0.0.1"
HOSTS_HOST = "auth-3430394859384.potassium.pro"
POT_HOSTS = (
    "api.potassium.pro",
    "files.potassium.pro",
    HOSTS_HOST,
    "chat.potassium.pro",
    "telemetry.potassium.pro",
)

REQUIRED_RUNTIME = (
    "potassium_core.py",
    "potassium_autopatch.py",
    "authsrv.py",
    "api_server.py",
    "wss_auth.py",
    "certs.py",
    "certstore.py",
    "static_key.json",
    "ca.crt",
    "server.crt",
    "server.key",
    "crack_ui.js",
    "panel_bridge.py",
    "panel.js",
)
RUNTIME_FILES = REQUIRED_RUNTIME + ("hashes.json",)
OPTIONAL_RUNTIME = ("PotassiumAutoPatch.exe",)
WEBVIEW2_POLICY_BACKUP = core.WEBVIEW2_POLICY_BACKUP


# --------------------------------------------------------------------------- paths


class Paths:
    """All folders and files the installer and the fix app use. Sandbox keeps everything in one folder."""

    def __init__(self, sandbox=None, pot_dir=None):
        self.sandbox = bool(sandbox)
        self.root = os.path.abspath(sandbox) if sandbox else None
        if self.sandbox:
            base = os.path.join(self.root, "Potassium")
            self.localappdata = os.path.join(self.root, "AppData", "Local")
            self.appdata = os.path.join(self.root, "AppData", "Roaming")
            self.crack = os.path.join(base, "Crack")
            self.config = os.path.join(base, "Config")
            self.hosts = os.path.join(self.root, "hosts")
            self.certstore = os.path.join(self.root, "certstore.json")
            self.tasks = os.path.join(self.root, "tasks.json")
            self.server_state = os.path.join(self.root, "server_state.json")
            self.watcher_state = os.path.join(self.root, "watcher_state.json")
            self.pot_dir = os.path.abspath(pot_dir) if pot_dir else os.path.join(self.root, "PotassiumDir")
        else:
            home = os.path.expanduser("~")
            self.localappdata = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
            self.appdata = os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming")
            base = os.path.join(self.localappdata, "Potassium")
            self.crack = os.path.join(base, "Crack")
            self.config = os.path.join(base, "Config")
            self.hosts = REAL_HOSTS_FILE
            self.certstore = ""
            self.tasks = ""
            self.server_state = ""
            self.watcher_state = ""
            self.pot_dir = os.path.abspath(pot_dir) if pot_dir else (os.environ.get("POTASSIUM_DIR") or DEFAULT_POT_DIR)
        self.backups = os.path.join(self.crack, "Backups")
        self.userbin_dir = os.path.join(self.appdata, TAURI_DIR)
        self.userbin = os.path.join(self.userbin_dir, "user.bin")
        self.userbin_bak = self.userbin + ".bak"
        self.pid_file = os.path.join(self.config, "potassium-authsrv.pid")
        self.watch_file = os.path.join(self.config, "potassium-crack-watch.json")
        self.agent_file = os.path.join(self.config, "potassium-crack-agent.json")
        self.setup_log = os.path.join(self.crack, "setup.log")
        self.fix_log = os.path.join(self.crack, "fix.log")


def _child_env():
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("_PYI_") or k.startswith("_MEI"):
            env.pop(k, None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _find_file(name):
    """Find a crack source file in the repo, the pot folder or the PyInstaller bundle."""
    cands = []
    env_src = os.environ.get("POTASSIUM_SRC_DIR")
    if env_src:
        cands += [env_src, os.path.join(env_src, "https"), os.path.join(env_src, "wss"), os.path.join(env_src, "repo")]
    mei = getattr(sys, "_MEIPASS", None)
    if mei:
        cands += [mei, os.path.join(mei, "https"), os.path.join(mei, "wss")]
    if getattr(sys, "frozen", False):
        cands.append(os.path.dirname(os.path.abspath(sys.executable)))
    here = os.path.dirname(os.path.abspath(__file__))
    repo = os.path.dirname(here)
    pot_root = os.path.dirname(repo)
    cands += [
        here,
        repo,
        os.path.join(pot_root, "https"),
        os.path.join(pot_root, "wss"),
        os.path.join(pot_root, "integration"),
        pot_root,
        os.getcwd(),
    ]
    for d in cands:
        if not d:
            continue
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    return None


def make_logger(log_path, also_print=True, gui_cb=None):
    def logf(msg):
        line = time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg) + "\n"
        try:
            folder = os.path.dirname(log_path)
            if folder:
                os.makedirs(folder, exist_ok=True)
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(line)
        except Exception:
            pass
        if gui_cb is not None:
            try:
                gui_cb(str(msg))
            except Exception:
                pass
        elif also_print:
            try:
                print(msg, flush=True)
            except Exception:
                pass

    return logf


def _step_line(name, ok, detail):
    return "%s %-9s %s" % ("OK   " if ok else "FAIL ", name, detail)


# --------------------------------------------------------------------------- hosts (single auth host)


def _hosts_line(line):
    s = line.strip()
    if not s or s.startswith("#"):
        return None, None
    parts = s.split("#", 1)[0].split()
    if len(parts) < 2:
        return None, None
    return parts[0], [p.lower() for p in parts[1:]]


def _is_mark(line):
    s = line.strip()
    return s.startswith("#") and HOSTS_MARK in s


def hosts_check_text(text):
    lines = (text or "").splitlines()
    present = any(_is_mark(l) for l in lines)
    ips = {}
    for line in lines:
        ip, hosts = _hosts_line(line)
        if ip is None:
            continue
        for h in hosts:
            if h in POT_HOSTS:
                ips.setdefault(h, []).append(ip)
    auth = ips.get(HOSTS_HOST) or []
    mapped = auth == [HOSTS_IP]
    missing = [] if auth else [HOSTS_HOST]
    stale = []
    if auth and not mapped:
        stale.append({"host": HOSTS_HOST, "ips": list(auth)})
    extra = []
    for h in POT_HOSTS:
        if h == HOSTS_HOST:
            continue
        got = ips.get(h) or []
        if got:
            stale.append({"host": h, "ips": list(got)})
            extra.append(h)
    ok = present and mapped and not stale
    return {"ok": ok, "present": present, "mapped": [HOSTS_HOST] if mapped else [],
            "missing": missing, "stale": stale, "extra": extra}


def hosts_apply_text(text, enable=True):
    text = text or ""
    if enable and hosts_check_text(text)["ok"]:
        return text, False
    lines = text.splitlines()
    out = []
    i = 0
    n = len(lines)
    while i < n:
        s = lines[i].strip()
        if _is_mark(lines[i]) and "end" not in s.lower():
            explicit_end = "start" in s.lower()
            i += 1
            if explicit_end:
                while i < n:
                    s2 = lines[i].strip()
                    i += 1
                    if _is_mark(lines[i - 1]) and "end" in s2.lower():
                        break
            else:
                while i < n:
                    ip, hosts = _hosts_line(lines[i])
                    if ip is not None and any(h in POT_HOSTS for h in hosts):
                        i += 1
                        continue
                    break
            continue
        ip, hosts = _hosts_line(lines[i])
        if ip is not None and any(h in POT_HOSTS for h in hosts):
            i += 1
            continue
        out.append(lines[i])
        i += 1
    while out and not out[-1].strip():
        out.pop()
    if enable:
        if out:
            out.append("")
        out.append(HOSTS_START)
        out.append("%s %s" % (HOSTS_IP, HOSTS_HOST))
        out.append(HOSTS_END)
    new_text = ("\n".join(out) + "\n") if out else ""
    return new_text, new_text != text


def hosts_check(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except Exception as e:
        return {"ok": False, "present": False, "mapped": [], "missing": [HOSTS_HOST], "stale": [],
                "extra": [], "error": str(e), "path": path}
    st = hosts_check_text(text)
    st["path"] = path
    st["error"] = None
    return st


def apply_hosts(paths, enable=True):
    p = paths.hosts
    existed = True
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except FileNotFoundError:
        if not paths.sandbox:
            return {"ok": False, "changed": False, "detail": "hosts file not found: %s" % p}
        text, existed = "", False
    except Exception as e:
        return {"ok": False, "changed": False, "detail": "hosts read failed: %s" % e}
    new_text, changed = hosts_apply_text(text, enable)
    if not changed:
        st = hosts_check_text(new_text)
        if enable:
            ok = st["ok"]
            detail = "hosts block already set" if ok else "hosts block is not right"
        else:
            ok = not st["present"] and not st["stale"] and not st["mapped"]
            detail = "hosts block already removed" if ok else "hosts block is still there"
        return {"ok": ok, "changed": False, "detail": detail, "state": st}
    if existed:
        orig = os.path.join(paths.backups, "hosts.orig")
        try:
            if not os.path.exists(orig):
                os.makedirs(paths.backups, exist_ok=True)
                shutil.copyfile(p, orig)
        except Exception:
            pass
    try:
        folder = os.path.dirname(p) or "."
        os.makedirs(folder, exist_ok=True)
        tmp = os.path.join(folder, "hosts.potassium-crack.new")
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(new_text)
        try:
            os.replace(tmp, p)
        except Exception:
            try:
                os.remove(tmp)
            except Exception:
                pass
            with open(p, "w", encoding="utf-8", newline="\n") as f:
                f.write(new_text)
    except Exception as e:
        return {"ok": False, "changed": False, "detail": "hosts write failed (run as admin): %s" % e}
    if not paths.sandbox:
        try:
            core.flush_dns()
        except Exception:
            pass
    st = hosts_check_text(new_text)
    if enable:
        ok = st["ok"]
        detail = "added %s %s" % (HOSTS_IP, HOSTS_HOST) if ok else "hosts block was written but is not right"
    else:
        ok = not st["present"] and not st["stale"] and not st["mapped"]
        detail = "hosts block removed" if ok else "hosts block is still there"
    return {"ok": ok, "changed": True, "detail": detail, "state": st}


# --------------------------------------------------------------------------- certificate (CurrentUser + LocalMachine Root)


def _sandbox_store_has(j, store, tp):
    s = j.get(store)
    if isinstance(s, dict):
        tps = s.get("thumbprints")
        if isinstance(tps, dict):
            return bool(tps.get(tp))
        return bool(s.get(tp))
    if store == "user" and isinstance(j.get("thumbprints"), dict):
        return bool(j["thumbprints"].get(tp))
    return False


def _sandbox_mark(paths, store, tp, value=True):
    j = core.read_json(paths.certstore, {})
    if not isinstance(j, dict):
        j = {}
    s = j.get(store)
    if not isinstance(s, dict):
        s = {}
    tps = s.get("thumbprints")
    if not isinstance(tps, dict):
        tps = {}
    if value:
        tps[tp] = True
    else:
        tps.pop(tp, None)
    s["thumbprints"] = tps
    j[store] = s
    core.write_json_atomic(paths.certstore, j, indent=2)


def cert_store_state(paths, cert_path):
    """CurrentUser and LocalMachine Root trust state for ca.crt. ok=True only when both have it."""
    out = {"ok": False, "user": False, "machine": False, "thumbprint": "", "cert": cert_path}
    if not cert_path or not os.path.isfile(cert_path):
        return out
    tp = core.cert_thumbprint(cert_path)
    if not tp:
        return out
    if paths.sandbox:
        j = core.read_json(paths.certstore, {})
        if not isinstance(j, dict):
            j = {}
        user = _sandbox_store_has(j, "user", tp)
        machine = _sandbox_store_has(j, "machine", tp)
    else:
        user = bool(core.cert_in_store(True, tp))
        machine = bool(core.cert_in_store(False, tp))
    return {"ok": bool(user and machine), "user": user, "machine": machine, "thumbprint": tp, "cert": cert_path}


def cert_trusted(paths, cert_path):
    st = cert_store_state(paths, cert_path)
    return bool(st["ok"]), st["thumbprint"]


def _certutil_add_root(cert, machine=False):
    exe = shutil.which("certutil") or "certutil"
    args = [exe] + ([] if machine else ["-user"]) + ["-addstore", "-f", "Root", cert]
    try:
        r = subprocess.run(args, capture_output=True, text=True,
                           creationflags=core.NO_WINDOW, timeout=60, close_fds=True)
        return r.returncode == 0
    except Exception:
        return False


def _load_certstore():
    p = _find_file("certstore.py")
    if not p:
        return None
    try:
        spec = importlib.util.spec_from_file_location("potassium_certstore", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def _is_access_denied(err):
    if isinstance(err, PermissionError):
        return True
    for attr in ("winerror", "errno"):
        if getattr(err, attr, None) == 5:
            return True
    if getattr(err, "args", None) and err.args[0] == 5:
        return True
    s = str(err).lower()
    return "access is denied" in s or "access denied" in s


def _sandbox_store_error(paths, store):
    j = core.read_json(paths.certstore, {})
    if not isinstance(j, dict):
        return None
    fail = j.get("fail")
    if isinstance(fail, dict) and store in fail:
        return fail.get(store)
    deny = j.get("deny")
    if isinstance(deny, list) and store in deny:
        return 5
    return None


def _store_add(paths, store, cert, pem, logf=None):
    if paths.sandbox:
        err = _sandbox_store_error(paths, store)
        if err is not None:
            if isinstance(err, int):
                raise PermissionError(err, "access denied (sandbox)")
            raise OSError(str(err))
        _sandbox_mark(paths, store, core.cert_thumbprint(cert), True)
        return True
    mod = _load_certstore()
    if mod is not None:
        try:
            if store == "machine":
                mod.add_to_machine_root(pem)
            else:
                mod.add_to_user_root(pem)
            return True
        except Exception as e:
            if store == "machine":
                raise
            if logf:
                logf("user Root: CryptoAPI helper failed: %s" % e)
    if _certutil_add_root(cert, machine=(store == "machine")):
        return True
    raise OSError("could not add to %s Root" % ("LocalMachine" if store == "machine" else "CurrentUser"))


def _store_remove(paths, store, cert, tp, logf=None):
    if paths.sandbox:
        err = _sandbox_store_error(paths, store)
        if err is not None:
            if isinstance(err, int):
                raise PermissionError(err, "access denied (sandbox)")
            raise OSError(str(err))
        _sandbox_mark(paths, store, tp, False)
        return True
    mod = _load_certstore()
    if mod is not None:
        try:
            if store == "machine":
                mod.remove_from_machine_root(tp)
            else:
                mod.remove_from_user_root(tp)
            return True
        except Exception as e:
            if store == "machine":
                raise
            if logf:
                logf("user Root: CryptoAPI helper failed: %s" % e)
    exe = shutil.which("certutil") or "certutil"
    args = [exe] + (["-user"] if store == "user" else []) + ["-delstore", "Root", tp]
    try:
        r = subprocess.run(args, capture_output=True, text=True,
                           creationflags=core.NO_WINDOW, timeout=60, close_fds=True)
        if r.returncode == 0:
            return True
    except Exception as e:
        if store == "machine":
            raise
    raise OSError("could not remove from %s Root" % ("LocalMachine" if store == "machine" else "CurrentUser"))


def _store_fail_msg(store, err):
    label = "machine" if store == "machine" else "user"
    if _is_access_denied(err):
        return "%s Root: not admin" % label
    return "%s Root: failed (%s)" % (label, err)


def trust_ca(paths, logf=None):
    cert = os.path.join(paths.crack, "ca.crt")
    if not os.path.isfile(cert):
        return {"ok": False, "detail": "ca.crt not found in Crack", "thumbprint": "", "user": False, "machine": False}
    try:
        pem = open(cert, "rb").read()
    except Exception as e:
        return {"ok": False, "detail": "ca.crt read failed: %s" % e, "thumbprint": "",
                "user": False, "machine": False}
    st = cert_store_state(paths, cert)
    tp = st["thumbprint"]
    if not tp:
        return {"ok": False, "detail": "ca.crt thumbprint failed", "thumbprint": "", "user": False, "machine": False}
    if st["user"] and st["machine"]:
        return {"ok": True, "detail": "already trusted in CurrentUser + LocalMachine Root (%s...)" % tp[:12],
                "thumbprint": tp, "user": True, "machine": True}
    notes = {}
    for store in ("user", "machine"):
        if st[store]:
            continue
        try:
            _store_add(paths, store, cert, pem, logf)
        except Exception as e:
            msg = _store_fail_msg(store, e)
            notes[store] = msg
            if logf:
                logf(msg)
    st2 = cert_store_state(paths, cert)
    user, machine = st2["user"], st2["machine"]
    if user and machine:
        return {"ok": True, "detail": "trusted in CurrentUser + LocalMachine Root (%s...)" % tp[:12],
                "thumbprint": tp, "user": True, "machine": True}
    if user:
        detail = "trusted in CurrentUser Root only (%s...); %s" % (
            tp[:12], notes.get("machine") or core.MACHINE_ROOT_HINT)
    elif machine:
        detail = "trusted in LocalMachine Root only (%s...); %s" % (
            tp[:12], notes.get("user") or "not trusted in CurrentUser Root")
    else:
        detail = "could not trust ca.crt in CurrentUser or LocalMachine Root (%s...); %s" % (
            tp[:12], "; ".join(notes.get(s) for s in ("user", "machine") if notes.get(s)) or "failed")
    return {"ok": False, "detail": detail, "thumbprint": tp, "user": user, "machine": machine}


def remove_ca(paths, logf=None):
    """Remove the local CA from CurrentUser Root and LocalMachine Root (silent, best effort)."""
    cert = os.path.join(paths.crack, "ca.crt")
    if not os.path.isfile(cert):
        return {"ok": True, "detail": "no local certificate found", "user": False, "machine": False}
    st = cert_store_state(paths, cert)
    tp = st["thumbprint"]
    if not tp:
        return {"ok": True, "detail": "no local certificate thumbprint", "user": False, "machine": False}
    for store in ("user", "machine"):
        if not st[store]:
            continue
        try:
            _store_remove(paths, store, cert, tp, logf)
        except Exception as e:
            msg = _store_fail_msg(store, e)
            if logf:
                logf(msg)
    st2 = cert_store_state(paths, cert)
    user, machine = st2["user"], st2["machine"]
    if not user and not machine:
        return {"ok": True, "detail": "certificate removed from CurrentUser + LocalMachine Root",
                "user": False, "machine": False}
    if not user and machine:
        return {"ok": True, "detail": "removed from CurrentUser Root; still in LocalMachine Root (run as admin)",
                "user": False, "machine": True}
    if user and not machine:
        return {"ok": False, "detail": "certificate is still trusted in CurrentUser Root",
                "user": True, "machine": False}
    return {"ok": False, "detail": "certificate is still trusted in CurrentUser + LocalMachine Root",
            "user": True, "machine": True}


# --------------------------------------------------------------------------- fake user.bin


def _b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def make_fake_jwt(now=None, years=JWT_YEARS):
    now_i = int(now if now is not None else time.time())
    exp = now_i + int(years * 365 * 24 * 3600)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {"sub": USER_BIN_USERNAME, "username": USER_BIN_USERNAME,
               "id": "0123456789abcdef01234567", "iat": now_i, "exp": exp}
    h = _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p = _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64url(b"\x00" * 32)
    return h + "." + p + "." + sig, exp


def jwt_exp(token):
    try:
        parts = str(token).split(".")
        if len(parts) != 3:
            return None
        payload = parts[1]
        pad = "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload + pad).decode("utf-8"))
        exp = data.get("exp") if isinstance(data, dict) else None
        if isinstance(exp, bool) or not isinstance(exp, (int, float)):
            return None
        return exp
    except Exception:
        return None


def user_bin_info(path, now=None):
    now = time.time() if now is None else now
    out = {"path": path, "exists": os.path.isfile(path), "ok": False, "username": None, "exp": None,
           "detail": "missing", "jwt": None}
    if not out["exists"]:
        return out
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            j = json.load(f)
    except Exception:
        out["detail"] = "not valid JSON"
        return out
    if not isinstance(j, dict):
        out["detail"] = "not a JSON object"
        return out
    jwt = j.get("jwt")
    username = j.get("username")
    out["username"] = username if isinstance(username, str) else None
    if not isinstance(jwt, str) or not jwt:
        out["detail"] = "jwt missing"
        return out
    out["jwt"] = jwt
    exp = jwt_exp(jwt)
    out["exp"] = exp
    if exp is None:
        out["detail"] = "jwt exp is missing or not a number"
        return out
    if exp <= now:
        out["detail"] = "expired on %s" % time.strftime("%Y-%m-%d", time.localtime(exp))
        return out
    if exp <= now + RENEW_MARGIN:
        out["detail"] = "expires soon (%s)" % time.strftime("%Y-%m-%d %H:%M", time.localtime(exp))
        return out
    if out["username"] != USER_BIN_USERNAME:
        out["detail"] = "username is %r (need %s)" % (out["username"], USER_BIN_USERNAME)
        return out
    out["ok"] = True
    out["detail"] = "username %s, expires %s" % (USER_BIN_USERNAME, time.strftime("%Y-%m-%d", time.localtime(exp)))
    return out


def _write_json_file(path, data):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    raw = json.dumps(data, separators=(",", ":")).encode("utf-8")
    tmp = path + ".new"
    with open(tmp, "wb") as f:
        f.write(raw)
    try:
        os.replace(tmp, path)
    except PermissionError:
        try:
            os.remove(path)
        except Exception:
            pass
        os.replace(tmp, path)


def _backup_user_file(paths, src, name):
    dst = os.path.join(paths.backups, name)
    if os.path.exists(dst) or not os.path.isfile(src):
        return []
    try:
        os.makedirs(paths.backups, exist_ok=True)
        shutil.copyfile(src, dst)
        return [name]
    except Exception:
        return []


def ensure_user_bin(paths, logf=None, force=False):
    os.makedirs(paths.userbin_dir, exist_ok=True)
    info = user_bin_info(paths.userbin)
    if info["ok"] and not force:
        need_bak = True
        try:
            need_bak = (not os.path.isfile(paths.userbin_bak)) or (
                open(paths.userbin_bak, "rb").read() != open(paths.userbin, "rb").read())
        except Exception:
            need_bak = True
        if need_bak:
            try:
                shutil.copyfile(paths.userbin, paths.userbin_bak)
            except Exception:
                pass
        return {"ok": True, "wrote": False, "detail": "fake session already set (%s)" % info["detail"],
                "exp": info["exp"]}
    saved = []
    if os.path.isfile(paths.userbin) and info.get("username") != USER_BIN_USERNAME:
        saved += _backup_user_file(paths, paths.userbin, "user.bin.orig")
    if os.path.isfile(paths.userbin_bak):
        bak_user = None
        try:
            with open(paths.userbin_bak, "r", encoding="utf-8-sig") as f:
                bak_j = json.load(f)
            if isinstance(bak_j, dict):
                bak_user = bak_j.get("username")
        except Exception:
            bak_user = None
        if bak_user != USER_BIN_USERNAME:
            saved += _backup_user_file(paths, paths.userbin_bak, "user.bin.bak.orig")
    token, exp = make_fake_jwt()
    data = {"jwt": token, "username": USER_BIN_USERNAME}
    try:
        _write_json_file(paths.userbin, data)
        _write_json_file(paths.userbin_bak, data)
    except Exception as e:
        return {"ok": False, "wrote": False, "detail": "could not write user.bin: %s" % e, "exp": None}
    check = user_bin_info(paths.userbin)
    detail = "wrote fake session (%s)" % check["detail"]
    if saved:
        detail += "; saved original to Backups\\" + ", Backups\\".join(saved)
    return {"ok": bool(check["ok"]), "wrote": True, "detail": detail, "exp": exp}


# --------------------------------------------------------------------------- runtime files


def newer_installed(crack_dir):
    try:
        with open(os.path.join(crack_dir, "crack_version.json"), "r", encoding="utf-8") as f:
            iv = str(json.load(f).get("version") or "")
    except Exception:
        return ""
    if iv and _ver_tuple(iv) > _ver_tuple(core.CRACK_VERSION):
        return iv
    return ""


def _ver_tuple(v):
    try:
        return tuple(int(x) for x in str(v).strip().split(".")[:4])
    except Exception:
        return (0,)


def _write_sandbox_hashes(paths, pot_dir):
    files = {}
    for rel in core.REQUIRED_FILES:
        p = core.rel_path(pot_dir, rel)
        if os.path.isfile(p):
            files[rel] = {"sha256": core.sha256_file(p), "size": os.path.getsize(p)}
    data = {"files": files, "meta": {"crack": core.CRACK_VERSION}}
    dst = os.path.join(paths.crack, "hashes.json")
    if core.read_json(dst, None) == data:
        return
    core.write_json_atomic(dst, data, indent=2)


def _merge_hashes(old, new):
    """Merge accepted/known hashes from the installed hashes.json into the shipped copy."""
    old = old if isinstance(old, dict) else {}
    new = new if isinstance(new, dict) else {}
    out = dict(new)
    old_files = old.get("files") if isinstance(old.get("files"), dict) else {}
    files = dict(new.get("files")) if isinstance(new.get("files"), dict) else {}
    for rel, val in old_files.items():
        if rel not in files or not isinstance(val, dict):
            continue
        cur = files[rel]
        if isinstance(cur, str):
            cur = {"sha256": cur, "size": None, "accepted": []}
        if not isinstance(cur, dict):
            continue
        acc = set(core._sha_list(cur.get("accepted"))) | set(core._sha_list(val.get("accepted")))
        for h in (val.get("sha256"), cur.get("sha256")):
            if isinstance(h, str) and len(h) == 64:
                acc.add(h.lower())
        sha = str(cur.get("sha256") or "").lower()
        entry = dict(cur)
        entry["accepted"] = (([sha] + sorted(h for h in acc if h != sha))[:8]) if sha else sorted(acc)[:8]
        files[rel] = entry
    out["files"] = files
    known = set(core._sha_list(old.get("known"))) | set(core._sha_list(new.get("known")))
    if known:
        out["known"] = sorted(known)
    return out


def copy_runtime_files(paths, pot_dir, logf=None):
    newer = newer_installed(paths.crack)
    if newer:
        detail = "kept newer installed crack v%s (this tool is v%s)" % (newer, core.CRACK_VERSION)
        if logf:
            logf("Installed crack v%s is newer than this tool (v%s); keeping the installed files." % (
                newer, core.CRACK_VERSION))
        return {"ok": True, "copied": [], "same": [], "missing_src": [], "skipped_newer": newer, "detail": detail}
    os.makedirs(paths.crack, exist_ok=True)
    copied, same, missing_src, optional_missing = [], [], [], []
    names = [n for n in RUNTIME_FILES if not (paths.sandbox and n == "hashes.json")]
    for name in names:
        src = _find_file(name)
        if not src:
            if name == "hashes.json":
                continue
            missing_src.append(name)
            continue
        dst = os.path.join(paths.crack, name)
        try:
            if name == "hashes.json" and os.path.isfile(dst) and not paths.sandbox:
                old = core.read_json(dst, {})
                new = core.read_json(src, {})
                merged = _merge_hashes(old, new)
                if merged == old:
                    same.append(name)
                    continue
                core.write_json_atomic(dst, merged, indent=2)
                copied.append(name)
                continue
            if os.path.isfile(dst) and core.sha256_file(dst) == core.sha256_file(src):
                same.append(name)
                continue
            shutil.copyfile(src, dst)
            copied.append(name)
        except Exception as e:
            missing_src.append("%s (%s)" % (name, e))
    for name in OPTIONAL_RUNTIME:
        src = _find_file(name)
        if not src:
            optional_missing.append(name)
            continue
        dst = os.path.join(paths.crack, name)
        try:
            if os.path.isfile(dst) and core.sha256_file(dst) == core.sha256_file(src):
                same.append(name)
                continue
            shutil.copyfile(src, dst)
            copied.append(name)
        except Exception:
            pass
    if paths.sandbox:
        _write_sandbox_hashes(paths, pot_dir)
    present = [n for n in REQUIRED_RUNTIME if os.path.isfile(os.path.join(paths.crack, n))]
    ok = not missing_src and len(present) == len(REQUIRED_RUNTIME)
    if missing_src:
        detail = "missing source files: " + ", ".join(missing_src)
    elif copied:
        detail = "copied %d file%s to Crack" % (len(copied), "" if len(copied) == 1 else "s")
    else:
        detail = "all %d files already up to date" % len(present)
    if ok and optional_missing:
        detail += " (PotassiumAutoPatch.exe not found; watcher uses pythonw)"
    return {"ok": ok, "copied": copied, "same": same, "missing_src": missing_src,
            "skipped_newer": "", "detail": detail}


def _ensure_sandbox_pot(paths):
    if os.path.isdir(paths.pot_dir):
        return
    for rel in core.REQUIRED_FILES:
        p = core.rel_path(paths.pot_dir, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(b"MZ sandbox potassium " + rel.encode("utf-8"))


def verify_potassium(paths, pot_dir):
    crack_hashes = os.path.join(paths.crack, "hashes.json")
    old_hashes = core.HASHES_FILE
    old_live = core.LIVE_HASHES_FILE
    old_cert = core.cert_in_store
    old_fv = core.file_version
    try:
        core.HASHES_FILE = crack_hashes if os.path.isfile(crack_hashes) else old_hashes
        core.LIVE_HASHES_FILE = os.path.join(paths.config, "potassium-live-hashes.json")
        if paths.sandbox:
            core.cert_in_store = lambda *a, **k: False
            core.file_version = lambda *a, **k: None
        cert = os.path.join(paths.crack, "ca.crt")
        return core.verify(pot_dir=pot_dir, hosts_path=paths.hosts, cert_path=cert,
                           check_server=False, pid_file=paths.pid_file)
    finally:
        core.HASHES_FILE = old_hashes
        core.LIVE_HASHES_FILE = old_live
        core.cert_in_store = old_cert
        core.file_version = old_fv


def keep_auth_state(paths, pot_dir, repair=False):
    """Fresh install never verifies auth. Repair keeps a verified file only while bin\\Potassium.dll matches."""
    vpath = core.auth_verified_path(paths.config)
    raw = core.read_json(vpath, {}) if os.path.isfile(vpath) else {}
    raw = raw if isinstance(raw, dict) else {}
    if repair:
        if raw.get("ok") is True:
            st = core.auth_verified_state(pot_dir, paths.config)
            if st.get("ok"):
                return {"ok": True, "kept": True, "detail": "auth verified kept (bin\\Potassium.dll matches)"}
            core.clear_auth_verified(pot_dir, paths.config,
                                     reason=st.get("reason") or "bin\\Potassium.dll changed", by="installer")
            return {"ok": True, "kept": False,
                    "detail": "auth verified cleared: " + (st.get("reason") or "dll changed")}
        return {"ok": True, "kept": False, "detail": "auth not verified"}
    if raw.get("ok") is True:
        core.clear_auth_verified(pot_dir, paths.config,
                                 reason="installer: run the hidden test first", by="installer")
        return {"ok": True, "kept": False, "detail": "auth not verified yet (run the hidden test first)"}
    return {"ok": True, "kept": False, "detail": "auth not verified yet"}


def webview2_policy_state(paths):
    j = core.read_json(os.path.join(paths.config, WEBVIEW2_POLICY_BACKUP), {})
    return j if isinstance(j, dict) else {}


def set_webview2_policy(paths, enable=True):
    """Set or remove the HKLM WebView2 CDP policy for Potassium.exe (sandbox safe)."""
    backup = os.path.join(paths.config, WEBVIEW2_POLICY_BACKUP)
    sandbox = os.path.join(paths.root, "webview2-policy.json") if paths.sandbox else None
    return core.set_webview2_policy(enable, backup_path=backup, sandbox_file=sandbox)


def start_panel_bridge(paths):
    """Start panel_bridge.py hidden (pythonw) with the API token and wait for its pid file."""
    script = os.path.join(paths.crack, "panel_bridge.py")
    if not os.path.isfile(script):
        return {"ok": False, "detail": "panel_bridge.py not found in Crack"}
    token_path = os.path.join(paths.config, "potassium-panel-token")
    if paths.sandbox:
        core.panel_token(token_path)
        core.write_json_atomic(os.path.join(paths.root, "panel-bridge.json"),
                               {"started": True, "script": script, "config_dir": paths.config,
                                "pot_dir": paths.pot_dir, "token": True, "token_file": token_path,
                                "ts": time.time()}, indent=2)
        return {"ok": True, "detail": "panel bridge started (sandbox)"}
    pid_file = os.path.join(paths.config, "potassium-panel.pid")
    info = core.read_json(pid_file, {})
    pid = info.get("pid") if isinstance(info, dict) else None
    if pid and core.pid_alive(pid) and "python" in (core.pid_name(pid) or "").lower():
        return {"ok": True, "detail": "panel bridge already running (pid %s)" % pid}
    token = core.panel_token(token_path)
    cmd = [core.pythonw_exe(), script, "--config-dir", paths.config, "--pot-dir", paths.pot_dir, "--token", token]
    try:
        subprocess.Popen(cmd, cwd=paths.crack, env=_child_env(),
                         creationflags=core.NO_WINDOW | core.NEW_PROCESS_GROUP, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        return {"ok": False, "detail": "panel bridge start failed: %s" % e}
    deadline = time.time() + 6.0
    while time.time() < deadline:
        time.sleep(0.25)
        info = core.read_json(pid_file, {})
        if isinstance(info, dict) and info.get("pid") and core.pid_alive(info["pid"]):
            return {"ok": True, "detail": "panel bridge started (pid %s)" % info["pid"]}
    return {"ok": False, "detail": "panel bridge did not write Config\\potassium-panel.pid"}


def backup_originals(paths, pot_dir):
    before = {rel for rel in core.REQUIRED_FILES if os.path.isfile(core.backup_path(rel, paths.backups))}
    core.backup_files(pot_dir=pot_dir, backup_dir=paths.backups)
    after = {rel for rel in core.REQUIRED_FILES if os.path.isfile(core.backup_path(rel, paths.backups))}
    need = [rel for rel in core.REQUIRED_FILES if os.path.isfile(core.rel_path(pot_dir, rel))]
    missing_bak = [rel for rel in need if rel not in after]
    new = sorted(after - before)
    if missing_bak:
        return {"ok": False, "new": new, "detail": "could not back up: " + ", ".join(missing_bak)}
    if new:
        return {"ok": True, "new": new, "detail": "backed up %d files to Backups" % len(new)}
    return {"ok": True, "new": [], "detail": "already backed up (%d files)" % len(after)}


# --------------------------------------------------------------------------- server process


def server_status(paths):
    if paths.sandbox:
        info = core.read_json(paths.pid_file, {})
        if not isinstance(info, dict):
            info = {}
        pid = info.get("pid")
        state = core.read_json(paths.server_state, {})
        alive = False
        if pid and isinstance(state, dict) and state.get("running"):
            try:
                alive = int(state.get("pid") or 0) == int(pid)
            except Exception:
                alive = False
        return {"running": alive, "pid": pid, "version": info.get("version") if alive else None,
                "port": info.get("port") or core.SERVER_PORT, "pid_alive": alive, "listening": alive,
                "pid_file": paths.pid_file, "ts": info.get("ts")}
    return core.server_status(pid_file=paths.pid_file, port=core.SERVER_PORT)


def server_start(paths, pot_dir, wait=10.0):
    st = server_status(paths)
    if st.get("running"):
        return {"ok": True, "started": False, "detail": "server already running (pid %s)" % st.get("pid"),
                "status": st}
    script = os.path.join(paths.crack, "authsrv.py")
    if not os.path.isfile(script):
        return {"ok": False, "started": False, "detail": "authsrv.py not found in Crack", "status": st}
    if paths.sandbox:
        pid = 41000 + (int(time.time() * 10) % 9000)
        core.write_json_atomic(paths.server_state, {
            "running": True, "pid": pid, "port": core.SERVER_PORT,
            "version": core.CRACK_VERSION, "ts": time.time()}, indent=2)
        core.write_json_atomic(paths.pid_file, {
            "pid": pid, "version": core.CRACK_VERSION, "port": core.SERVER_PORT,
            "api_port": core.API_PORT, "wss_port": core.WSS_PORT,
            "script": script, "ts": time.time()}, indent=2)
        return {"ok": True, "started": True,
                "detail": "server started (pid %d, port %d)" % (pid, core.SERVER_PORT),
                "status": server_status(paths)}
    py = core.pythonw_exe()
    cmd = [
        py, script,
        "--host", core.SERVER_HOST,
        "--port", str(core.SERVER_PORT),
        "--api-port", str(core.API_PORT),
        "--wss-port", str(core.WSS_PORT),
        "--pot-dir", pot_dir,
        "--repo-dir", paths.crack,
        "--cert", os.path.join(paths.crack, "server.crt"),
        "--key", os.path.join(paths.crack, "server.key"),
        "--pid-file", paths.pid_file,
    ]
    try:
        proc = subprocess.Popen(cmd, cwd=paths.crack, env=_child_env(),
                                creationflags=core.NO_WINDOW | core.NEW_PROCESS_GROUP, close_fds=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        return {"ok": False, "started": False, "detail": "server start failed: %s" % e, "status": st}
    core.write_pid_file(proc.pid, version=core.CRACK_VERSION, port=core.SERVER_PORT, api_port=core.API_PORT,
                        wss_port=core.WSS_PORT, path=paths.pid_file, script=script)
    deadline = time.time() + max(0.0, float(wait))
    while time.time() < deadline:
        time.sleep(0.3)
        st = server_status(paths)
        if st.get("running"):
            return {"ok": True, "started": True,
                    "detail": "server started (pid %d, port %d)" % (proc.pid, core.SERVER_PORT), "status": st}
        if proc.poll() is not None:
            break
    st = server_status(paths)
    return {"ok": bool(st.get("running")), "started": proc.poll() is None, "pid": proc.pid,
            "detail": "server did not start (check Config\\potassium-authsrv.log and Crack\\api.log)", "status": st}


# --------------------------------------------------------------------------- watcher and task


def _watcher_command(paths):
    exe = os.path.join(paths.crack, "PotassiumAutoPatch.exe")
    script = os.path.join(paths.crack, "potassium_autopatch.py")
    pot_exe = os.path.join(paths.pot_dir, "Potassium.exe")
    if os.path.isfile(exe):
        return exe, '--exe "%s"' % pot_exe
    return core.pythonw_exe(), '"%s" --exe "%s"' % (script, pot_exe)


def _xml_escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _task_xml(task_name, command, arguments, user):
    now = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    return (
        '<?xml version="1.0" encoding="UTF-16"?>\n'
        '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\n'
        '  <RegistrationInfo>\n'
        '    <Date>%s</Date>\n'
        '    <Author>%s</Author>\n'
        '    <URI>\\%s</URI>\n'
        '  </RegistrationInfo>\n'
        '  <Principals>\n'
        '    <Principal id="Author">\n'
        '      <UserId>%s</UserId>\n'
        '      <LogonType>InteractiveToken</LogonType>\n'
        '      <RunLevel>HighestAvailable</RunLevel>\n'
        '    </Principal>\n'
        '  </Principals>\n'
        '  <Settings>\n'
        '    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>\n'
        '    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>\n'
        '    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>\n'
        '    <IdleSettings>\n'
        '      <Duration>PT10M</Duration>\n'
        '      <WaitTimeout>PT1H</WaitTimeout>\n'
        '      <StopOnIdleEnd>false</StopOnIdleEnd>\n'
        '      <RestartOnIdle>false</RestartOnIdle>\n'
        '    </IdleSettings>\n'
        '    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>\n'
        '  </Settings>\n'
        '  <Triggers>\n'
        '    <TimeTrigger>\n'
        '      <StartBoundary>%s</StartBoundary>\n'
        '      <Repetition>\n'
        '        <Interval>PT2M</Interval>\n'
        '        <StopAtDurationEnd>false</StopAtDurationEnd>\n'
        '      </Repetition>\n'
        '    </TimeTrigger>\n'
        '    <LogonTrigger>\n'
        '      <Enabled>true</Enabled>\n'
        '    </LogonTrigger>\n'
        '  </Triggers>\n'
        '  <Actions Context="Author">\n'
        '    <Exec>\n'
        '      <Command>%s</Command>\n'
        '      <Arguments>%s</Arguments>\n'
        '    </Exec>\n'
        '  </Actions>\n'
        '</Task>\n'
    ) % (now, user, task_name, user, now, _xml_escape(command), _xml_escape(arguments))


def task_registered(paths):
    if paths.sandbox:
        tasks = core.read_json(paths.tasks, {})
        return isinstance(tasks, dict) and TASK_NAME in tasks
    try:
        r = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME], capture_output=True,
                           creationflags=core.NO_WINDOW, timeout=30, close_fds=True)
        return r.returncode == 0
    except Exception:
        return False


def register_task(paths, pot_dir):
    command, args = _watcher_command(paths)
    if paths.sandbox:
        tasks = core.read_json(paths.tasks, {})
        if not isinstance(tasks, dict):
            tasks = {}
        tasks[TASK_NAME] = {"command": command, "args": args, "ts": time.time()}
        core.write_json_atomic(paths.tasks, tasks, indent=2)
        return {"ok": True, "detail": "PotassiumAutoPatch task registered (sandbox)", "command": command, "args": args}
    domain = os.environ.get("USERDOMAIN", "")
    uname = os.environ.get("USERNAME", "")
    user = ("%s\\%s" % (domain, uname)) if domain else uname
    xml_path = os.path.join(paths.crack, "potassium-autopatch-task.xml")
    registered = False
    try:
        with open(xml_path, "w", encoding="utf-16") as f:
            f.write(_task_xml(TASK_NAME, command, args, user))
        r = subprocess.run(["schtasks", "/Create", "/TN", TASK_NAME, "/XML", xml_path, "/F"],
                           capture_output=True, creationflags=core.NO_WINDOW, timeout=60, close_fds=True)
        registered = r.returncode == 0
    except Exception:
        registered = False
    if not registered:
        try:
            r = subprocess.run(["schtasks", "/Create", "/TN", TASK_NAME,
                                "/TR", '"%s" %s' % (command, args),
                                "/SC", "ONLOGON", "/RL", "HIGHEST", "/F"],
                               capture_output=True, creationflags=core.NO_WINDOW, timeout=60, close_fds=True)
            registered = r.returncode == 0
        except Exception:
            registered = False
    if registered:
        return {"ok": True, "detail": "PotassiumAutoPatch task registered", "command": command, "args": args}
    try:
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, TASK_NAME, 0, winreg.REG_SZ, '"%s" %s' % (command, args))
        return {"ok": True, "detail": "task register failed; Run key set instead", "command": command, "args": args}
    except Exception as e:
        return {"ok": False, "detail": "task register failed: %s" % e, "command": command, "args": args}


def heartbeat_state(paths, max_age=30):
    p = paths.watch_file
    if not os.path.isfile(p):
        return {"ok": False, "path": p, "age": None, "data": {}, "detail": "missing"}
    j = core.read_json(p, {})
    if not isinstance(j, dict) or not j:
        return {"ok": False, "path": p, "age": None, "data": {}, "detail": "unreadable"}
    try:
        age = max(0.0, time.time() - float(j.get("ts") or 0))
    except Exception:
        age = 1e9
    ok = age <= max_age
    return {"ok": ok, "path": p, "age": age, "data": j, "detail": "fresh" if ok else "stale"}


def wait_heartbeat(paths, timeout=15.0):
    if paths.sandbox:
        timeout = min(float(timeout), 1.0)
    deadline = time.time() + float(timeout)
    while True:
        hb = heartbeat_state(paths)
        if hb["ok"] and hb["age"] is not None and hb["age"] < 15:
            return True
        if time.time() >= deadline:
            return False
        time.sleep(0.25 if paths.sandbox else 0.5)


def simulate_watcher(paths, pot_dir):
    """Sandbox watcher: write the same heartbeat and agent report the real watcher writes."""
    srv = server_status(paths)
    hb_ok = hosts_check(paths.hosts)["ok"]
    ca_state = cert_store_state(paths, os.path.join(paths.crack, "ca.crt"))
    ca_ok = ca_state["ok"]
    rep = verify_potassium(paths, pot_dir)
    files_ok = not (rep.get("missing") or [])
    hashes_ok = (not (rep.get("hash_bad") or [])) if rep.get("has_expected_hashes") else True
    ub = user_bin_info(paths.userbin)
    all_ok = bool(files_ok and hashes_ok and hb_ok and ca_ok and srv.get("running") and ub["ok"])
    status = "ok" if all_ok else "warn"
    summary = "all good" if all_ok else "some checks need attention"
    data = {
        "version": core.CRACK_VERSION,
        "ts": time.time(),
        "pot_dir": pot_dir,
        "patched": all_ok,
        "server": bool(srv.get("running")),
        "server_pid": srv.get("pid"),
        "server_version": srv.get("version"),
        "port": srv.get("port") or core.SERVER_PORT,
        "hosts": bool(hb_ok),
        "ca": bool(ca_ok),
        "ca_user": bool(ca_state["user"]),
        "ca_machine": bool(ca_state["machine"]),
        "files": bool(files_ok),
        "hashes": bool(hashes_ok),
        "app_version": "",
        "gui_name": os.path.basename(os.path.normpath(pot_dir)),
        "latest": None,
        "latest_ts": None,
        "agent_status": status,
        "agent_summary": summary,
        "auth_verified": bool(core.auth_verified_state(pot_dir, paths.config).get("ok")),
    }
    core.write_json_atomic(paths.watch_file, data, indent=2)
    agent = {
        "ts": time.time(),
        "version": core.CRACK_VERSION,
        "status": status,
        "summary": summary,
        "case_no": 0,
        "case": None,
        "case_ts": None,
        "fixed": [],
        "cases": [],
        "history": [],
        "checks": 6,
        "fixes": 0,
        "state": {"files": bool(files_ok), "hashes": bool(hashes_ok), "hosts": bool(hb_ok),
                  "ca": bool(ca_ok), "server": bool(srv.get("running"))},
        "learned": {},
        "memory": {},
    }
    core.write_json_atomic(paths.agent_file, agent, indent=1)


def start_watcher(paths, pot_dir):
    if paths.sandbox:
        command, args = _watcher_command(paths)
        pid = 42000 + (int(time.time() * 10) % 9000)
        core.write_json_atomic(paths.watcher_state, {
            "started": True, "pid": pid, "command": command, "args": args, "ts": time.time()}, indent=2)
        simulate_watcher(paths, pot_dir)
        return {"ok": True, "detail": "watcher started (pid %d)" % pid}
    exe = os.path.join(paths.crack, "PotassiumAutoPatch.exe")
    script = os.path.join(paths.crack, "potassium_autopatch.py")
    pot_exe = os.path.join(pot_dir, "Potassium.exe")
    if os.path.isfile(exe):
        cmd = [exe, "--exe", pot_exe]
    elif os.path.isfile(script):
        cmd = [core.pythonw_exe(), script, "--exe", pot_exe]
    else:
        return {"ok": False, "detail": "PotassiumAutoPatch.exe and potassium_autopatch.py not found in Crack"}
    try:
        proc = subprocess.Popen(cmd, cwd=paths.crack, env=_child_env(),
                                creationflags=core.NO_WINDOW | core.NEW_PROCESS_GROUP, close_fds=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        return {"ok": False, "detail": "watcher start failed: %s" % e}
    return {"ok": True, "detail": "watcher started (pid %d)" % proc.pid}


# --------------------------------------------------------------------------- diagnose


def _hosts_problem(st):
    if st.get("error"):
        return "cannot read hosts: %s" % st["error"]
    parts = []
    if not st.get("present"):
        parts.append("block missing")
    if st.get("missing"):
        parts.append("missing: " + ", ".join(st["missing"]))
    for s in st.get("stale") or []:
        parts.append("%s -> %s" % (s["host"], ", ".join(s["ips"])))
    return "; ".join(parts) or "block is not right"


def diagnose(paths, pot_dir):
    items = []

    def add(name, ok, detail, critical=True):
        items.append({"name": name, "ok": bool(ok), "detail": detail, "critical": bool(critical)})

    rep = verify_potassium(paths, pot_dir)
    missing = rep.get("missing") or []
    total = len(core.REQUIRED_FILES)
    detail = "%d/%d Potassium files found" % (total - len(missing), total)
    if missing:
        detail += " - missing: " + ", ".join(missing)
    add("files", not missing, detail)

    hash_bad = rep.get("hash_bad") or []
    self_updated = rep.get("self_updated") or []
    if not rep.get("has_expected_hashes"):
        add("hashes", False, "hashes.json not found in Crack", critical=False)
    elif hash_bad:
        add("hashes", False, "changed since hashes.json: " + ", ".join(hash_bad), critical=False)
    elif self_updated:
        add("hashes", True, "%d/%d hashes match hashes.json (self-updated, matches live /hashes: %s)" % (
            total, total, ", ".join(self_updated)), critical=False)
    else:
        add("hashes", True, "%d/%d hashes match hashes.json" % (total, total), critical=False)

    missing_rt = [n for n in REQUIRED_RUNTIME if not os.path.isfile(os.path.join(paths.crack, n))]
    rt_detail = "%d/%d crack files in Crack" % (len(REQUIRED_RUNTIME) - len(missing_rt), len(REQUIRED_RUNTIME))
    if missing_rt:
        rt_detail += " - missing: " + ", ".join(missing_rt)
    add("runtime", not missing_rt, rt_detail)

    hst = hosts_check(paths.hosts)
    add("hosts", hst["ok"], ("%s %s" % (HOSTS_IP, HOSTS_HOST)) if hst["ok"] else _hosts_problem(hst))

    cert = os.path.join(paths.crack, "ca.crt")
    cst = cert_store_state(paths, cert)
    tp = cst["thumbprint"]
    if not os.path.isfile(cert):
        add("ca", False, "ca.crt not found in Crack")
    elif cst["user"] and cst["machine"]:
        add("ca", True, "trusted in CurrentUser + LocalMachine Root (%s...)" % tp[:12])
    elif cst["user"]:
        add("ca", False, "trusted in CurrentUser Root only (%s...); %s" % (tp[:12], core.MACHINE_ROOT_HINT))
    elif cst["machine"]:
        add("ca", False, "trusted in LocalMachine Root only (%s...); not trusted in CurrentUser Root" % tp[:12])
    else:
        add("ca", False, "not trusted in CurrentUser Root or LocalMachine Root; " + core.MACHINE_ROOT_HINT)

    srv = server_status(paths)
    if srv.get("running"):
        add("server", True, "running (pid %s, port %s)" % (srv.get("pid"), srv.get("port") or core.SERVER_PORT))
    else:
        extra = ""
        if srv.get("pid"):
            extra = " (pid %s is dead)" % srv.get("pid")
        add("server", False, "not running" + extra)

    ub = user_bin_info(paths.userbin)
    if ub["ok"]:
        add("user.bin", True, ub["detail"])
    else:
        add("user.bin", False, "%s (%s)" % (ub["detail"], paths.userbin))

    hb = heartbeat_state(paths)
    if hb["ok"]:
        add("heartbeat", True, "fresh (%ds ago)" % int(hb["age"] or 0))
    elif hb["detail"] == "stale":
        add("heartbeat", False, "stale (%ds old)" % int(hb["age"] or 0))
    else:
        add("heartbeat", False, "missing (%s)" % paths.watch_file)

    agent = core.read_json(paths.agent_file, {})
    if isinstance(agent, dict) and agent:
        st = str(agent.get("status") or "unknown")
        sm = str(agent.get("summary") or "")
        add("agent", st in ("ok", "fixed"), "%s: %s" % (st, sm) if sm else st, critical=False)
    else:
        add("agent", False, "report missing (%s)" % paths.agent_file, critical=False)

    by_name = {c["name"]: c for c in items}
    critical_ok = all(c["ok"] for c in items if c["critical"])
    warnings = [c["name"] for c in items if not c["ok"] and not c["critical"]]
    return {"ok": critical_ok, "items": items, "by_name": by_name, "warnings": warnings}


# --------------------------------------------------------------------------- install


def install(paths, logf):
    steps = []

    def step(name, ok, detail):
        steps.append({"name": name, "ok": bool(ok), "detail": detail})
        logf(_step_line(name, ok, detail))

    for d in (paths.crack, paths.config, paths.backups, paths.userbin_dir):
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            pass
    pot_dir = paths.pot_dir
    if paths.sandbox:
        _ensure_sandbox_pot(paths)

    found = os.path.isdir(pot_dir)
    step("find", found, ("Potassium found: %s" % pot_dir) if found else ("Potassium folder not found: %s" % pot_dir))
    if not found:
        return _finish(steps)

    rep = verify_potassium(paths, pot_dir)
    missing = rep.get("missing") or []
    total = len(core.REQUIRED_FILES)
    detail = "%d/%d Potassium files found" % (total - len(missing), total)
    if missing:
        detail += " - missing: " + ", ".join(missing)
    step("files", not missing, detail)

    try:
        bk = backup_originals(paths, pot_dir)
        step("backup", bk["ok"], bk["detail"])
    except Exception as e:
        step("backup", False, "backup failed: %s" % e)

    try:
        rt = copy_runtime_files(paths, pot_dir, logf)
        step("runtime", rt["ok"], rt["detail"])
    except Exception as e:
        step("runtime", False, "copy failed: %s" % e)

    try:
        av = keep_auth_state(paths, pot_dir, repair=False)
        logf("auth state: " + av["detail"])
    except Exception as e:
        logf("auth state failed: %s" % e)

    try:
        wp = set_webview2_policy(paths, True)
        step("webview2", wp["ok"], wp["detail"])
    except Exception as e:
        step("webview2", False, "webview2 policy failed: %s" % e)

    try:
        ub = ensure_user_bin(paths, logf)
        step("user.bin", ub["ok"], ub["detail"])
    except Exception as e:
        step("user.bin", False, "user.bin failed: %s" % e)

    try:
        hr = apply_hosts(paths, True)
        step("hosts", hr["ok"], hr["detail"])
    except Exception as e:
        step("hosts", False, "hosts failed: %s" % e)

    try:
        cr = trust_ca(paths, logf)
        step("ca", cr["ok"], cr["detail"])
    except Exception as e:
        step("ca", False, "ca failed: %s" % e)

    try:
        sr = server_start(paths, pot_dir)
        step("server", sr["ok"], sr["detail"])
    except Exception as e:
        step("server", False, "server failed: %s" % e)

    try:
        if task_registered(paths):
            step("task", True, "PotassiumAutoPatch task already registered")
        else:
            tr = register_task(paths, pot_dir)
            step("task", tr["ok"], tr["detail"])
    except Exception as e:
        step("task", False, "task failed: %s" % e)

    try:
        hb = heartbeat_state(paths)
        if hb["ok"]:
            step("watcher", True, "watcher already running (heartbeat %ds ago)" % int(hb["age"] or 0))
        else:
            wr = start_watcher(paths, pot_dir)
            if not wr["ok"]:
                step("watcher", False, wr["detail"])
            else:
                hb_ok = wait_heartbeat(paths, timeout=15.0)
                if hb_ok:
                    step("watcher", True, "heartbeat ok (Config\\potassium-crack-watch.json)")
                else:
                    step("watcher", False, "started but no heartbeat after 15s (check Crack\\autopatch.log)")
    except Exception as e:
        step("watcher", False, "watcher failed: %s" % e)

    try:
        pb = start_panel_bridge(paths)
        step("panel", pb["ok"], pb["detail"])
    except Exception as e:
        step("panel", False, "panel bridge failed: %s" % e)

    return _finish(steps)


def _finish(steps):
    ok = bool(steps) and all(s["ok"] for s in steps)
    passed = sum(1 for s in steps if s["ok"])
    return {"ok": ok, "steps": steps, "passed": passed, "total": len(steps)}


def run_install(sandbox=None, pot_dir=None, logf=None, gui_cb=None):
    paths = Paths(sandbox=sandbox, pot_dir=pot_dir)
    try:
        os.makedirs(paths.crack, exist_ok=True)
    except Exception:
        pass
    if logf is None:
        logf = make_logger(paths.setup_log, also_print=(gui_cb is None), gui_cb=gui_cb)
    logf("=== PotassiumSetup v%s %s ===" % (core.CRACK_VERSION, time.strftime("%Y-%m-%d %H:%M:%S")))
    try:
        res = install(paths, logf)
    except Exception as e:
        logf("FAIL error     %s" % e)
        res = {"ok": False, "steps": [{"name": "error", "ok": False, "detail": str(e)}], "passed": 0, "total": 1}
    logf("Result: %s (%d/%d steps)" % ("OK" if res["ok"] else "FAIL", res["passed"], res["total"]))
    res["paths"] = paths
    return res


# --------------------------------------------------------------------------- repair


def close_potassium():
    try:
        r = subprocess.run(["taskkill", "/IM", "Potassium.exe", "/F"], capture_output=True,
                           creationflags=core.NO_WINDOW, timeout=30, close_fds=True)
        if r.returncode == 0:
            return True, "closed Potassium.exe"
        return True, "Potassium.exe was not running"
    except Exception as e:
        return False, "could not close Potassium.exe: %s" % e


def repair(paths, logf, close=False, tool="Installer-Potassium"):
    steps = []

    def step(name, ok, detail):
        steps.append({"name": name, "ok": bool(ok), "detail": detail})
        logf(_step_line(name, ok, detail))

    for d in (paths.crack, paths.config, paths.backups, paths.userbin_dir):
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            pass
    if paths.sandbox:
        _ensure_sandbox_pot(paths)

    if close:
        if paths.sandbox:
            step("close", True, "would close Potassium.exe (sandbox)")
        else:
            ok, detail = close_potassium()
            step("close", ok, detail)

    newer = newer_installed(paths.crack)
    if newer:
        logf("Installed crack v%s is newer than this tool (v%s). Keeping the installed files. "
             "Download the new %s to update." % (newer, core.CRACK_VERSION, tool))

    try:
        rt = copy_runtime_files(paths, paths.pot_dir, logf)
        step("runtime", rt["ok"], rt["detail"])
    except Exception as e:
        step("runtime", False, "copy failed: %s" % e)

    try:
        av = keep_auth_state(paths, paths.pot_dir, repair=True)
        logf("auth state: " + av["detail"])
    except Exception as e:
        logf("auth state failed: %s" % e)

    try:
        wp = set_webview2_policy(paths, True)
        step("webview2", wp["ok"], wp["detail"])
    except Exception as e:
        step("webview2", False, "webview2 policy failed: %s" % e)

    try:
        hr = apply_hosts(paths, True)
        step("hosts", hr["ok"], hr["detail"])
    except Exception as e:
        step("hosts", False, "hosts failed: %s" % e)

    try:
        cr = trust_ca(paths, logf)
        step("ca", cr["ok"], cr["detail"])
    except Exception as e:
        step("ca", False, "ca failed: %s" % e)

    try:
        ub = ensure_user_bin(paths, logf)
        step("user.bin", ub["ok"], ub["detail"])
    except Exception as e:
        step("user.bin", False, "user.bin failed: %s" % e)

    try:
        st = server_status(paths)
        if st.get("running"):
            step("server", True, "already running (pid %s)" % st.get("pid"))
        else:
            sr = server_start(paths, paths.pot_dir)
            step("server", sr["ok"], sr["detail"])
    except Exception as e:
        step("server", False, "server failed: %s" % e)

    try:
        hb = heartbeat_state(paths)
        if hb["ok"]:
            if not task_registered(paths):
                tr = register_task(paths, paths.pot_dir)
                step("task", tr["ok"], tr["detail"])
                if tr["ok"]:
                    step("watcher", True, "already running (heartbeat %ds ago)" % int(hb["age"] or 0))
                else:
                    step("watcher", False, "running, but task register failed")
            else:
                step("watcher", True, "already running (heartbeat %ds ago)" % int(hb["age"] or 0))
        else:
            if task_registered(paths):
                step("task", True, "PotassiumAutoPatch task already registered")
            else:
                tr = register_task(paths, paths.pot_dir)
                step("task", tr["ok"], tr["detail"])
            wr = start_watcher(paths, paths.pot_dir)
            step("start", wr["ok"], wr["detail"])
            hb_ok = bool(wr["ok"] and wait_heartbeat(paths, timeout=15.0))
            if hb_ok:
                step("watcher", True, "heartbeat ok (Config\\potassium-crack-watch.json)")
            else:
                step("watcher", False, "no heartbeat after 15s (check Crack\\autopatch.log)")
    except Exception as e:
        step("watcher", False, "watcher failed: %s" % e)

    try:
        pb = start_panel_bridge(paths)
        step("panel", pb["ok"], pb["detail"])
    except Exception as e:
        step("panel", False, "panel bridge failed: %s" % e)

    diag = diagnose(paths, paths.pot_dir)
    for c in diag["items"]:
        logf("%s %-9s %s" % ("OK   " if c["ok"] else "BAD  ", c["name"], c["detail"]))
    ok = bool(diag["ok"] and all(s["ok"] for s in steps))
    return {"ok": ok, "steps": steps, "diagnose": diag}


def run_repair(sandbox=None, pot_dir=None, logf=None, gui_cb=None, close=False,
               log_path=None, header="PotassiumSetup", tool="Installer-Potassium"):
    paths = Paths(sandbox=sandbox, pot_dir=pot_dir)
    try:
        os.makedirs(paths.crack, exist_ok=True)
    except Exception:
        pass
    if logf is None:
        logf = make_logger(log_path or paths.setup_log, also_print=(gui_cb is None), gui_cb=gui_cb)
    logf("=== %s v%s repair %s ===" % (header, core.CRACK_VERSION, time.strftime("%Y-%m-%d %H:%M:%S")))
    try:
        res = repair(paths, logf, close=close, tool=tool)
    except Exception as e:
        logf("FAIL error     %s" % e)
        res = {"ok": False, "steps": [{"name": "error", "ok": False, "detail": str(e)}],
               "diagnose": {"ok": False, "items": [], "by_name": {}, "warnings": []}}
    diag = res["diagnose"]
    warnings = diag.get("warnings") or []
    if res["ok"] and not warnings:
        logf("Result: OK")
    elif res["ok"]:
        logf("Result: OK (notes: %s)" % ", ".join(warnings))
    else:
        bad = [c["name"] for c in diag.get("items") or [] if not c["ok"] and c["critical"]]
        failed = [s["name"] for s in res["steps"] if not s["ok"]]
        parts = bad + [n for n in failed if n not in bad]
        logf("Result: FAIL (%s)" % (", ".join(parts) or "see log"))
    res["paths"] = paths
    return res


# --------------------------------------------------------------------------- CLI and GUI


def parse_args(argv):
    opts = {"silent": False, "test": None, "dir": None, "repair": False, "help": False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--silent":
            opts["silent"] = True
            i += 1
        elif a == "--repair":
            opts["repair"] = True
            i += 1
        elif a == "--test" and i + 1 < len(argv):
            opts["test"] = argv[i + 1]
            i += 2
        elif a.startswith("--test="):
            opts["test"] = a.split("=", 1)[1]
            i += 1
        elif a == "--dir" and i + 1 < len(argv):
            opts["dir"] = argv[i + 1]
            i += 2
        elif a.startswith("--dir="):
            opts["dir"] = a.split("=", 1)[1]
            i += 1
        elif a in ("-h", "--help"):
            opts["help"] = True
            i += 1
        else:
            i += 1
    return opts


USAGE = (
    "PotassiumSetup: installs and repairs the local auth crack for Potassium.\n"
    "  python PotassiumSetup.py                  open the GUI (Install and Repair buttons)\n"
    "  python PotassiumSetup.py --silent         run hidden, log to Crack\\setup.log\n"
    "  python PotassiumSetup.py --repair         run the repair hidden, log to Crack\\setup.log\n"
    "  python PotassiumSetup.py --silent --repair  hidden repair\n"
    "  python PotassiumSetup.py --test DIR       sandbox run inside DIR\n"
    "  --dir PATH                                Potassium install folder\n"
)


def run_gui(opts):
    import tkinter as tk

    BG = "#0e1016"
    CARD = "#151a24"
    LINE = "#242b3a"
    FG = "#f3f4f6"
    MUTED = "#94a3b8"
    ACCENT = "#8b5cf6"
    OK = "#22c55e"
    BAD = "#f87171"

    root = tk.Tk()
    root.title("Potassium Setup")
    root.configure(bg=BG)
    root.geometry("640x500")
    root.minsize(560, 420)
    try:
        root.update_idletasks()
        x = max(0, (root.winfo_screenwidth() - 640) // 2)
        y = max(0, (root.winfo_screenheight() - 500) // 3)
        root.geometry("640x500+%d+%d" % (x, y))
    except Exception:
        pass

    head = tk.Frame(root, bg=BG)
    head.pack(fill="x", padx=22, pady=(18, 4))
    tk.Label(head, text="Potassium Setup", font=("Segoe UI", 20, "bold"), bg=BG, fg=FG).pack(anchor="w")
    tk.Label(head, text="Installs or repairs the local auth server, skips the login screen and starts the hidden watcher.",
             font=("Segoe UI", 9), bg=BG, fg=MUTED).pack(anchor="w")
    tk.Frame(root, bg=ACCENT, height=2).pack(fill="x", padx=22, pady=(10, 10))

    status = tk.Label(root, text="Ready.", font=("Segoe UI", 11, "bold"), bg=BG, fg=ACCENT, anchor="w")
    status.pack(fill="x", padx=22)

    box = tk.Text(root, height=14, font=("Consolas", 9), bg=CARD, fg=FG, relief="flat",
                  highlightbackground=LINE, highlightthickness=1, wrap="word", padx=10, pady=8)
    box.pack(fill="both", expand=True, padx=22, pady=(6, 12))
    box.configure(state="disabled")

    foot = tk.Frame(root, bg=BG)
    foot.pack(fill="x", padx=22, pady=(0, 16))

    def append(msg):
        def add():
            box.configure(state="normal")
            box.insert("end", msg + "\n")
            box.see("end")
            box.configure(state="disabled")
        try:
            root.after(0, add)
        except Exception:
            pass

    def clear():
        box.configure(state="normal")
        box.delete("1.0", "end")
        box.configure(state="disabled")

    state = {"running": False}

    def work(mode):
        try:
            if mode == "repair":
                res = run_repair(sandbox=None, pot_dir=opts.get("dir"), gui_cb=append)
            else:
                res = run_install(sandbox=None, pot_dir=opts.get("dir"), gui_cb=append)
            ok = res["ok"]
        except Exception as e:
            append("Error: %s" % e)
            ok = False

        def done():
            state["running"] = False
            install_btn.configure(state="normal")
            repair_btn.configure(state="normal")
            if ok:
                text = ("Done. Everything looks good." if mode == "repair"
                        else "Done. Open Potassium when you want to play.")
                status.configure(text=text, fg=OK)
            else:
                status.configure(text="Done with problems. Read the log above.", fg=BAD)

        try:
            root.after(0, done)
        except Exception:
            pass

    def start(mode="install"):
        if state["running"]:
            return
        state["running"] = True
        install_btn.configure(state="disabled")
        repair_btn.configure(state="disabled")
        clear()
        status.configure(text="Installing..." if mode == "install" else "Repairing...", fg=ACCENT)
        import threading
        threading.Thread(target=work, args=(mode,), daemon=True).start()

    close_btn = tk.Button(foot, text="Close", command=root.destroy, font=("Segoe UI", 10, "bold"),
                          bg="#1f2937", fg=FG, activebackground="#374151", activeforeground=FG,
                          relief="flat", padx=16, pady=6, cursor="hand2")
    close_btn.pack(side="left")
    install_btn = tk.Button(foot, text="Install", command=lambda: start("install"), font=("Segoe UI", 10, "bold"),
                            bg=ACCENT, fg="#0b0714", activebackground="#a78bfa", activeforeground="#0b0714",
                            relief="flat", padx=18, pady=6, cursor="hand2")
    install_btn.pack(side="right")
    repair_btn = tk.Button(foot, text="Repair", command=lambda: start("repair"), font=("Segoe UI", 10, "bold"),
                           bg="#1f2937", fg=FG, activebackground="#374151", activeforeground=FG,
                           relief="flat", padx=18, pady=6, cursor="hand2")
    repair_btn.pack(side="right", padx=(0, 8))

    root.after(150, lambda: start("install"))
    root.mainloop()
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    opts = parse_args(argv)
    if opts["help"]:
        print(USAGE)
        return 0
    headless = opts["silent"] or bool(opts["test"]) or opts["repair"]
    if not headless:
        try:
            return run_gui(opts)
        except Exception:
            pass
    if opts["repair"]:
        res = run_repair(sandbox=opts["test"], pot_dir=opts["dir"])
    else:
        res = run_install(sandbox=opts["test"], pot_dir=opts["dir"])
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
