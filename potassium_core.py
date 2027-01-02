#!/usr/bin/env python3
"""Potassium core: install checks, hosts, certificate, server and backup helpers.

Used by potassium_autopatch.py, the Crack panel helpers, the Installer and Arreglar.
Nothing here starts Potassium or touches the real hosts file or certificate store
unless a caller asks for it.
"""
import base64
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time

CRACK_VERSION = "0.2.10"
REPO_URL = "https://github.com/ezurinho/potassium-crack"
UPDATE_MANIFEST = os.environ.get("POTASSIUM_UPDATE_URL", REPO_URL + "/releases/latest/download/version.json")

NO_WINDOW = 0x08000000
NEW_PROCESS_GROUP = 0x00000200

def _default_repo_dir():
    """Folder with the crack runtime files. When frozen, prefer the exe folder
    (the installed AutoPatch folder) and fall back to the bundled copy."""
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        if os.path.isfile(os.path.join(exe_dir, "authsrv.py")):
            return exe_dir
        mei = getattr(sys, "_MEIPASS", "") or ""
        if mei and os.path.isfile(os.path.join(mei, "authsrv.py")):
            return mei
        if mei and os.path.isfile(os.path.join(mei, "repo", "authsrv.py")):
            return os.path.join(mei, "repo")
        return exe_dir
    return os.path.dirname(os.path.abspath(__file__))


REPO_DIR = _default_repo_dir()
POT_DIR = os.environ.get("POTASSIUM_DIR") or r"C:\Games\jsjsjsjs\Roblox\OpXOyuApWKTlFzrV"
POT_LOCAL_DIR = os.environ.get("POTASSIUM_LOCAL_DIR") or os.path.join(
    os.environ.get("LOCALAPPDATA", r"C:\Users\Administrator\AppData\Local"), "Potassium")
CONFIG_DIR = os.environ.get("POTASSIUM_CONFIG_DIR") or os.path.join(POT_LOCAL_DIR, "Config")
SETTINGS_FILE = os.environ.get("POTASSIUM_SETTINGS_FILE") or os.path.join(POT_LOCAL_DIR, "settings.json")
CRACK_SETTINGS_FILE = os.environ.get("POTASSIUM_CRACK_SETTINGS") or os.path.join(CONFIG_DIR, "potassium-crack-settings.json")
WATCH_FILE = os.path.join(CONFIG_DIR, "potassium-crack-watch.json")
AGENT_FILE = os.path.join(CONFIG_DIR, "potassium-crack-agent.json")
BACKUP_DIR = os.environ.get("POTASSIUM_BACKUP_DIR") or os.path.join(
    os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else REPO_DIR, "Backups")
HOSTS_FILE = os.environ.get("POTASSIUM_HOSTS_FILE") or r"C:\Windows\System32\drivers\etc\hosts"
PID_FILE = os.path.join(CONFIG_DIR, "potassium-authsrv.pid")
SERVER_SCRIPT = os.path.join(REPO_DIR, "authsrv.py")
HASHES_FILE = os.path.join(REPO_DIR, "hashes.json")
LIVE_HASHES_FILE = os.path.join(CONFIG_DIR, "potassium-live-hashes.json")
LIVE_HASHES_URLS = tuple(u for u in (
    os.environ.get("POTASSIUM_LIVE_HASHES_URL", ""),
    "https://files.potassium.pro/hashes",
    "https://api.potassium.pro/hashes",
) if u)
LIVE_HASHES_MAX_AGE = 1800
CA_CERT = os.environ.get("POTASSIUM_CA_CERT") or ""

SERVER_HOST = "127.0.0.1"
SERVER_PORT = 443
API_PORT = 18443
WSS_PORT = 18444

HOSTS_MARK = "POTASSIUM-CRACK"
HOSTS_START = "# POTASSIUM-CRACK start"
HOSTS_END = "# POTASSIUM-CRACK end"
HOSTS_IP = "127.0.0.1"
HOSTNAMES = (
    "auth-3430394859384.potassium.pro",
)
LEGACY_HOSTNAMES = (
    "api.potassium.pro",
    "files.potassium.pro",
    "auth-3430394859384.potassium.pro",
    "chat.potassium.pro",
    "telemetry.potassium.pro",
)
REQUIRED_FILES = (
    "Potassium.exe",
    "bin/Potassium.exe",
    "bin/Potassium.dll",
    "bin/Decompiler.exe",
)


# --------------------------------------------------------------------------- basics


_PROC_CACHE = {"ts": 0.0, "procs": None}
PROC_SNAPSHOT_TTL = 1.0
_FILE_CHECK_CACHE = {}


def _snapshot_procs(max_age=None):
    """Cached Toolhelp snapshot {pid: (lower_name, ppid)}. Never spawns a process."""
    import ctypes
    import ctypes.wintypes as wt
    if max_age is None:
        max_age = PROC_SNAPSHOT_TTL
    now = time.time()
    cached = _PROC_CACHE.get("procs")
    if cached is not None and now - float(_PROC_CACHE.get("ts") or 0) < max_age:
        return cached
    try:
        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", wt.WCHAR * 260),
            ]
        k32 = ctypes.windll.kernel32
        k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
        k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
        k32.Process32FirstW.restype = wt.BOOL
        k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.c_void_p]
        k32.Process32NextW.restype = wt.BOOL
        k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.c_void_p]
        k32.CloseHandle.restype = wt.BOOL
        k32.CloseHandle.argtypes = [wt.HANDLE]
        snap = k32.CreateToolhelp32Snapshot(0x2, 0)
        if not snap or int(snap) == ctypes.c_void_p(-1).value:
            return None
        out = {}
        try:
            entry = PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            if not k32.Process32FirstW(snap, ctypes.byref(entry)):
                return None
            while True:
                out[int(entry.th32ProcessID)] = (entry.szExeFile.lower(), int(entry.th32ParentProcessID))
                if not k32.Process32NextW(snap, ctypes.byref(entry)):
                    break
        finally:
            k32.CloseHandle(snap)
        _PROC_CACHE["ts"] = now
        _PROC_CACHE["procs"] = out
        return out
    except Exception:
        return None


def list_process_names():
    """Lower-case names of running processes from the cached Toolhelp snapshot."""
    snap = _snapshot_procs()
    if not snap:
        return set()
    return {name for name, _ppid in snap.values()}


def find_process_pids(name):
    """Running PIDs for name from the cached Toolhelp snapshot."""
    snap = _snapshot_procs()
    if not snap:
        return []
    low = name.lower()
    return [pid for pid, (pname, _ppid) in snap.items() if pname == low]


def _cached_file_check(path):
    """(size, sha256, version) cached by path + size + mtime. Re-hashes only when the file changes."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = (os.path.abspath(path), st.st_size, st.st_mtime_ns)
    hit = _FILE_CHECK_CACHE.get(key)
    if hit is not None:
        return hit
    try:
        data = open(path, "rb").read()
    except Exception:
        return None
    info = (len(data), sha256(data), file_version(path))
    if len(_FILE_CHECK_CACHE) > 64:
        _FILE_CHECK_CACHE.clear()
    _FILE_CHECK_CACHE[key] = info
    return info


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def rel_path(pot_dir, rel):
    """Join a forward-slash relative path like bin/Potassium.dll onto pot_dir."""
    return os.path.join(pot_dir, *rel.split("/"))


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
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


def _sha_list(val):
    if isinstance(val, str) and len(val) == 64:
        return [val.lower()]
    if isinstance(val, dict) and isinstance(val.get("sha256"), str) and len(val["sha256"]) == 64:
        return [val["sha256"].lower()]
    if isinstance(val, (list, tuple)):
        return [h for x in val for h in _sha_list(x)]
    return []


def load_expected_hashes(path=None):
    """Expected SHA-256 per install file from hashes.json. Returns {} when missing."""
    p = path or HASHES_FILE
    raw = read_json(p, {})
    if not isinstance(raw, dict):
        return {}
    known = _sha_list(raw.get("known"))
    out = {}
    files = raw.get("files")
    if isinstance(files, dict):
        for rel, val in files.items():
            if isinstance(val, str) and len(val) == 64:
                out[rel] = {"sha256": val.lower(), "size": None, "accepted": sorted(set(known))}
            elif isinstance(val, dict) and isinstance(val.get("sha256"), str):
                out[rel] = {
                    "sha256": val["sha256"].lower(),
                    "size": val.get("size"),
                    "accepted": sorted(set(_sha_list(val.get("accepted")) + known)),
                }
    for rel in REQUIRED_FILES:
        if rel in out or not rel.startswith("bin/"):
            continue
        val = raw.get(rel.split("/")[-1])
        if isinstance(val, str) and len(val) == 64:
            out[rel] = {"sha256": val.lower(), "size": None, "accepted": sorted(set(known))}
    return out


def parse_live_hashes(text):
    text, out = (text or "").strip(), {}
    if text.startswith("{"):
        try:
            raw = json.loads(text)
        except Exception:
            raw = {}
        for k, v in (raw.items() if isinstance(raw, dict) else []):
            if isinstance(k, str) and isinstance(v, str) and len(v.strip()) == 64:
                out[k] = v.strip().lower()
            elif isinstance(k, str) and isinstance(v, dict) and isinstance(v.get("sha256"), str):
                out[k] = v["sha256"].strip().lower()
        return out
    for line in text.splitlines():
        k, sep, v = line.partition("=")
        if sep and k.strip() and len(v.strip()) == 64:
            out[k.strip()] = v.strip().lower()
    return out


def fetch_live_hashes(timeout=3, urls=None):
    import urllib.request
    for url in (urls or LIVE_HASHES_URLS):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "PotassiumAutoPatch"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = parse_live_hashes(r.read(65536).decode("utf-8", "replace"))
            if data:
                return data
        except Exception:
            continue
    return {}


def cached_live_hashes():
    j = read_json(LIVE_HASHES_FILE, {})
    h = j.get("hashes") if isinstance(j, dict) and isinstance(j.get("hashes"), dict) else {}
    return {k: v.lower() for k, v in h.items() if isinstance(v, str) and len(v) == 64}


def live_hashes(max_age=LIVE_HASHES_MAX_AGE, timeout=3, refresh=False, urls=None):
    j = read_json(LIVE_HASHES_FILE, {})
    j, now, cached = j if isinstance(j, dict) else {}, time.time(), cached_live_hashes()
    try:
        ts, tried = float(j.get("ts") or 0), float(j.get("attempt_ts") or 0)
    except Exception:
        ts, tried = 0.0, 0.0
    if not refresh and now - max(ts, tried) < max_age:
        return cached
    got = fetch_live_hashes(timeout=timeout, urls=urls)
    write_json_atomic(LIVE_HASHES_FILE, {
        "ts": now if got else ts, "attempt_ts": now, "ok": bool(got), "hashes": got or cached,
    }, indent=2)
    return got or cached


def live_accept_map(live):
    out = {rel: set() for rel in REQUIRED_FILES}
    for k, v in (live or {}).items():
        lk = k.lower()
        if lk.endswith(".dll") and lk != "decompiler.dll":
            out["bin/Potassium.dll"].add(v)
        elif lk.endswith(".exe") and lk != "decompiler.exe":
            out["bin/Potassium.exe"].add(v)
        elif lk == "decompiler.exe":
            out["bin/Decompiler.exe"].add(v)
    return out


def refresh_hashes(pot_dir=None, live=None):
    """Promote the files on disk to hashes.json and keep old/live hashes in accepted."""
    base, p, raw = pot_dir or POT_DIR, HASHES_FILE, read_json(HASHES_FILE, {})
    raw = raw if isinstance(raw, dict) else {}
    files = raw.get("files") if isinstance(raw.get("files"), dict) else {}
    accept, changed, now = live_accept_map(live if live is not None else cached_live_hashes()), {}, time.time()
    for rel in REQUIRED_FILES:
        fp = rel_path(base, rel)
        sha = sha256_file(fp) if os.path.isfile(fp) else None
        if not sha:
            continue
        old = files.get(rel) if isinstance(files.get(rel), dict) else {}
        old_sha = str(old.get("sha256") or "").lower()
        acc = set(_sha_list(old.get("accepted"))) | set(accept.get(rel) or ()) | ({old_sha} if old_sha else set()) | {sha}
        entry = {"sha256": sha, "size": os.path.getsize(fp),
                 "accepted": ([sha] + sorted(h for h in acc if h != sha))[:8]}
        if entry != old:
            changed[rel] = {"from": old_sha, "to": sha}
        files[rel] = entry
        if rel.startswith("bin/") and raw.get(rel.split("/")[-1]) != sha:
            raw[rel.split("/")[-1]] = sha
            changed.setdefault(rel, {"from": old_sha, "to": sha})
    raw["files"], raw["meta"] = files, dict(raw.get("meta") or {}, updated_ts=now)
    return {"ok": bool(write_json_atomic(p, raw, indent=2)), "changed": changed, "hashes_file": p}


def file_version(path):
    """Windows file version as 'a.b.c.d', or None."""
    try:
        import ctypes
        import ctypes.wintypes as wt
        ver = ctypes.windll.version
        size = ver.GetFileVersionInfoSizeW(path, None)
        if not size:
            return None
        buf = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(path, 0, size, buf):
            return None
        p = ctypes.c_void_p()
        ln = ctypes.c_uint()
        if not ver.VerQueryValueW(buf, "\\", ctypes.byref(p), ctypes.byref(ln)):
            return None

        class F(ctypes.Structure):
            _fields_ = [("a", wt.DWORD), ("b", wt.DWORD), ("ms", wt.DWORD), ("ls", wt.DWORD),
                        ("pms", wt.DWORD), ("pls", wt.DWORD), ("c", wt.DWORD), ("d", wt.DWORD),
                        ("e", wt.DWORD), ("f", wt.DWORD), ("g", wt.DWORD), ("h", wt.DWORD), ("i", wt.DWORD)]

        info = ctypes.cast(p, ctypes.POINTER(F)).contents
        return "%d.%d.%d.%d" % (info.ms >> 16, info.ms & 0xffff, info.ls >> 16, info.ls & 0xffff)
    except Exception:
        return None


def version_info(pot_dir=None):
    base = pot_dir or POT_DIR
    return {
        "gui_name": os.path.basename(os.path.normpath(base)),
        "app_version": file_version(rel_path(base, "Potassium.exe")) or "",
        "loader_version": file_version(rel_path(base, "bin/Potassium.exe")) or "",
        "dll_version": file_version(rel_path(base, "bin/Potassium.dll")) or "",
        "decompiler_version": file_version(rel_path(base, "bin/Decompiler.exe")) or "",
    }


def is_patched(state):
    """True when the crack is fully active: files, hashes, hosts, certificate and server."""
    if not isinstance(state, dict):
        return False
    checks = state.get("checks") if isinstance(state.get("checks"), dict) else state
    return bool(checks.get("files") and checks.get("hashes") and checks.get("hosts")
                and checks.get("ca") and checks.get("server"))


# --------------------------------------------------------------------------- settings


def load_settings():
    """Crack settings from Potassium settings.json plus Config\\potassium-crack-settings.json."""
    out = {}
    for p in (SETTINGS_FILE, CRACK_SETTINGS_FILE):
        j = read_json(p, {})
        if not isinstance(j, dict):
            continue
        for k, v in j.items():
            if k == "crack" and isinstance(v, dict):
                for kk, vv in v.items():
                    out["crack." + kk] = vv
            elif isinstance(k, str) and k.startswith("crack."):
                out[k] = v
    return out


def update_settings(**kv):
    data = read_json(CRACK_SETTINGS_FILE, {})
    if not isinstance(data, dict):
        data = {}
    data.update(kv)
    return write_json_atomic(CRACK_SETTINGS_FILE, data, indent=2)


# --------------------------------------------------------------------------- backups


def backup_path(rel, backup_dir=None):
    return os.path.join(backup_dir or BACKUP_DIR, *rel.split("/"))


def manifest_path(backup_dir=None):
    return os.path.join(backup_dir or BACKUP_DIR, "manifest.json")


def load_manifest(backup_dir=None):
    m = read_json(manifest_path(backup_dir), {})
    if isinstance(m, dict) and isinstance(m.get("files"), dict):
        return m
    return {"files": {}}


def save_manifest(manifest, backup_dir=None):
    return write_json_atomic(manifest_path(backup_dir), manifest, indent=2)


def _write_file(dst, data):
    folder = os.path.dirname(dst)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = dst + ".new"
    with open(tmp, "wb") as f:
        f.write(data)
    try:
        os.replace(tmp, dst)
    except PermissionError:
        old = dst + ".old"
        try:
            if os.path.exists(old):
                os.remove(old)
        except Exception:
            old = dst + ".old.%d" % int(time.time())
        os.rename(dst, old)
        try:
            os.replace(tmp, dst)
        except Exception:
            try:
                os.rename(old, dst)
            except Exception:
                pass
            raise
    return sha256(data)


def backup_files(pot_dir=None, backup_dir=None, force=False):
    """Copy the original Potassium files to Backups\\ once. Returns {rel: backup_path}."""
    base = pot_dir or POT_DIR
    bdir = backup_dir or BACKUP_DIR
    manifest = load_manifest(bdir)
    out = {}
    changed = False
    for rel in REQUIRED_FILES:
        src = rel_path(base, rel)
        dst = backup_path(rel, bdir)
        if not os.path.isfile(src):
            continue
        if os.path.isfile(dst) and not force:
            out[rel] = dst
            if rel not in manifest["files"]:
                manifest["files"][rel] = {"sha256": sha256_file(dst), "size": os.path.getsize(dst), "ts": time.time()}
                changed = True
            continue
        try:
            data = open(src, "rb").read()
            _write_file(dst, data)
        except Exception:
            continue
        manifest["files"][rel] = {"sha256": sha256(data), "size": len(data), "ts": time.time()}
        out[rel] = dst
        changed = True
    if changed or out:
        manifest["pot_dir"] = base
        manifest["ts"] = time.time()
        save_manifest(manifest, bdir)
    return out


def restore_files(pot_dir=None, backup_dir=None, only_missing=True):
    """Copy files back from Backups. Returns the list of restored relative paths."""
    base = pot_dir or POT_DIR
    bdir = backup_dir or BACKUP_DIR
    restored = []
    for rel in REQUIRED_FILES:
        src = backup_path(rel, bdir)
        dst = rel_path(base, rel)
        if not os.path.isfile(src):
            continue
        if os.path.isfile(dst):
            if only_missing:
                continue
            if sha256_file(dst) == sha256_file(src):
                continue
        try:
            _write_file(dst, open(src, "rb").read())
        except Exception:
            continue
        restored.append(rel)
    return restored


# --------------------------------------------------------------------------- hosts


def _host_line_ip(line):
    s = line.strip()
    if not s or s.startswith("#"):
        return None, None
    parts = s.split("#", 1)[0].split()
    if len(parts) < 2:
        return None, None
    return parts[0], [p.lower() for p in parts[1:]]


def _strip_hosts_block(lines):
    out = []
    i = 0
    n = len(lines)
    while i < n:
        s = lines[i].strip()
        if s.startswith("#") and HOSTS_MARK in s and "end" not in s.lower():
            explicit_end = "start" in s.lower()
            i += 1
            if explicit_end:
                while i < n:
                    s2 = lines[i].strip()
                    i += 1
                    if s2.startswith("#") and HOSTS_MARK in s2 and "end" in s2.lower():
                        break
            else:
                while i < n:
                    ip, hosts = _host_line_ip(lines[i])
                    if ip is not None and any(h in LEGACY_HOSTNAMES for h in hosts):
                        i += 1
                        continue
                    break
            continue
        out.append(lines[i])
        i += 1
    return out


def hosts_check_text(text):
    """Check a hosts file body. Returns {ok, present, mapped, missing, stale}."""
    lines = text.splitlines()
    present = any(l.strip().startswith("#") and HOSTS_MARK in l for l in lines)
    ips = {}
    for line in lines:
        ip, hosts = _host_line_ip(line)
        if ip is None:
            continue
        for h in hosts:
            if h in LEGACY_HOSTNAMES:
                ips.setdefault(h, []).append(ip)
    mapped, missing, stale = [], [], []
    for h in HOSTNAMES:
        got = ips.get(h) or []
        if HOSTS_IP in got:
            mapped.append(h)
        elif got:
            stale.append({"host": h, "ips": got})
        else:
            missing.append(h)
        bad = [ip for ip in got if ip != HOSTS_IP]
        if bad and not any(s["host"] == h for s in stale):
            stale.append({"host": h, "ips": bad})
    for h in LEGACY_HOSTNAMES:
        if h in HOSTNAMES:
            continue
        got = ips.get(h) or []
        if got:
            stale.append({"host": h, "ips": got})
    ok = present and not missing and not stale and len(mapped) == len(HOSTNAMES)
    return {"ok": ok, "present": present, "mapped": mapped, "missing": missing, "stale": stale}


def hosts_apply_text(text, enable=True):
    """Return (new_text, changed). Adds or removes the marked POTASSIUM-CRACK block."""
    if enable and hosts_check_text(text)["ok"]:
        return text, False
    lines = _strip_hosts_block(text.splitlines())
    body = []
    for line in lines:
        ip, hosts = _host_line_ip(line)
        if ip is not None and any(h in LEGACY_HOSTNAMES for h in hosts):
            continue
        body.append(line)
    while body and not body[-1].strip():
        body.pop()
    if enable:
        if body:
            body.append("")
        body.append(HOSTS_START)
        for h in HOSTNAMES:
            body.append("%s %s" % (HOSTS_IP, h))
        body.append(HOSTS_END)
    new_text = ("\n".join(body) + "\n") if body else ""
    return new_text, new_text != text


def hosts_check(path=None):
    p = path or HOSTS_FILE
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except Exception as e:
        return {"ok": False, "present": False, "mapped": [], "missing": list(HOSTNAMES), "stale": [],
                "error": str(e), "path": p}
    st = hosts_check_text(text)
    st["path"] = p
    st["error"] = None
    return st


def hosts_write(text, path=None, backup_dir=None):
    """Write the hosts file safely. Keeps the first original in Backups\\hosts.orig."""
    p = path or HOSTS_FILE
    bdir = backup_dir or BACKUP_DIR
    if os.path.isfile(p):
        orig = os.path.join(bdir, "hosts.orig")
        try:
            if not os.path.exists(orig):
                os.makedirs(bdir, exist_ok=True)
                shutil.copyfile(p, orig)
        except Exception:
            pass
    folder = os.path.dirname(p) or "."
    tmp = os.path.join(folder, "hosts.potassium-crack.new")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        try:
            os.replace(tmp, p)
        except Exception:
            try:
                os.remove(tmp)
            except Exception:
                pass
            with open(p, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        return True
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return False


def flush_dns():
    try:
        r = subprocess.run(["ipconfig", "/flushdns"], capture_output=True, creationflags=NO_WINDOW, timeout=30)
        return r.returncode == 0
    except Exception:
        return False


def hosts_block(enable, path=None, backup_dir=None, flush=True):
    """Add or remove the POTASSIUM-CRACK hosts block. Returns a result dict."""
    p = path or HOSTS_FILE
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except Exception as e:
        return {"ok": False, "changed": False, "detail": "hosts read failed: %s" % e, "state": hosts_check(p)}
    new_text, changed = hosts_apply_text(text, enable)
    if not changed:
        st = hosts_check_text(new_text)
        st["path"] = p
        if enable:
            ok = bool(st["ok"])
            detail = "hosts block already set" if ok else "hosts block is not right"
        else:
            ok = not st["present"] and not st["mapped"] and not st["stale"]
            detail = "hosts block already removed" if ok else "hosts block is still there"
        return {"ok": ok, "changed": False, "detail": detail, "state": st}
    if not hosts_write(new_text, p, backup_dir):
        return {"ok": False, "changed": False, "detail": "hosts write failed (run as admin)", "state": hosts_check(p)}
    if flush:
        flush_dns()
    st = hosts_check_text(new_text)
    st["path"] = p
    if enable:
        ok = bool(st["ok"])
        detail = "hosts block added" if ok else "hosts block was written but is not right"
    else:
        ok = not st["present"] and not st["mapped"] and not st["stale"]
        detail = "hosts block removed" if ok else "hosts block is still there"
    return {"ok": ok, "changed": True, "detail": detail, "state": st}


# --------------------------------------------------------------------------- certificate


def cert_der(cert_path):
    """DER bytes of a PEM or DER certificate (first certificate in the file)."""
    data = open(cert_path, "rb").read()
    if b"-----BEGIN CERTIFICATE-----" in data:
        text = data.decode("ascii", "replace")
        parts = []
        inside = False
        for line in text.splitlines():
            if "-----BEGIN CERTIFICATE-----" in line:
                inside = True
                continue
            if "-----END CERTIFICATE-----" in line:
                break
            if inside:
                parts.append(line.strip())
        return base64.b64decode("".join(parts))
    return data


def cert_thumbprint(cert_path):
    """SHA-1 thumbprint (40 uppercase hex chars) of the certificate, like certutil shows it."""
    try:
        return hashlib.sha1(cert_der(cert_path)).hexdigest().upper()
    except Exception:
        return ""


def ca_cert_path():
    if CA_CERT and os.path.isfile(CA_CERT):
        return CA_CERT
    pot_root = os.path.dirname(REPO_DIR)
    cands = [
        os.path.join(CONFIG_DIR, "ca.crt"),
        os.path.join(REPO_DIR, "certs", "ca.crt"),
        os.path.join(REPO_DIR, "ca.crt"),
        os.path.join(pot_root, "https", "ca.crt"),
        os.path.join(pot_root, "https", "certs", "ca.crt"),
    ]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return cands[3]


MACHINE_ROOT_HINT = "CA not trusted in LocalMachine Root (run Repair as admin)"


def certutil(args, timeout=60):
    exe = shutil.which("certutil") or "certutil"
    try:
        r = subprocess.run([exe] + list(args), capture_output=True, text=True, creationflags=NO_WINDOW, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return -1, str(e)


def cert_in_store(user, thumbprint):
    """True when the thumbprint is in the Root store (CurrentUser when user=True, else LocalMachine)."""
    tp = (thumbprint or "").replace(" ", "").upper()
    if len(tp) != 40:
        return False
    try:
        import winreg
    except Exception:
        return False
    root = winreg.HKEY_CURRENT_USER if user else winreg.HKEY_LOCAL_MACHINE
    path = r"SOFTWARE\Microsoft\SystemCertificates\Root\Certificates\%s" % tp
    try:
        with winreg.OpenKey(root, path):
            return True
    except Exception:
        return False


def _certstore_module():
    """Load certstore.py (silent CryptoAPI helper) from the repo, Crack folder or bundle."""
    cands = []
    mei = getattr(sys, "_MEIPASS", None)
    if mei:
        cands.append(os.path.join(mei, "certstore.py"))
    here = os.path.dirname(os.path.abspath(__file__))
    cands += [
        os.path.join(REPO_DIR, "certstore.py"),
        os.path.join(here, "certstore.py"),
    ]
    pot_root = os.path.dirname(REPO_DIR)
    cands += [
        os.path.join(pot_root, "integration", "certstore.py"),
        os.path.join(pot_root, "repo", "certstore.py"),
        os.path.join(os.path.dirname(here), "integration", "certstore.py"),
    ]
    for p in cands:
        if not p or not os.path.isfile(p):
            continue
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("potassium_certstore", p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
        except Exception:
            continue
    return None


def _store_add(store, cert):
    """Add the certificate to one Root store silently (CryptoAPI, certutil fallback)."""
    mod = _certstore_module()
    if mod is not None:
        try:
            pem = open(cert, "rb").read()
            if store == "machine":
                mod.add_to_machine_root(pem)
            else:
                mod.add_to_user_root(pem)
            return True, ""
        except Exception as e:
            return False, str(e)
    args = (["-user"] if store == "user" else []) + ["-addstore", "-f", "Root", cert]
    rc, out = certutil(args)
    if rc == 0:
        return True, ""
    return False, (out.strip()[:160] or "certutil failed")


def _store_remove(store, thumbprint):
    """Remove the certificate from one Root store silently (CryptoAPI, certutil fallback)."""
    mod = _certstore_module()
    if mod is not None:
        try:
            if store == "machine":
                mod.remove_from_machine_root(thumbprint)
            else:
                mod.remove_from_user_root(thumbprint)
            return True, ""
        except Exception as e:
            return False, str(e)
    args = (["-user"] if store == "user" else []) + ["-delstore", "Root", thumbprint]
    rc, out = certutil(args)
    if rc == 0:
        return True, ""
    return False, (out.strip()[:160] or "certutil failed")


def ca_trusted(cert_path=None):
    """Root store state. ok=True only when the CA is in both CurrentUser Root and LocalMachine Root."""
    cert = cert_path or ca_cert_path()
    tp = cert_thumbprint(cert) if cert and os.path.isfile(cert) else ""
    if not tp:
        return {"ok": False, "machine": False, "user": False, "thumbprint": "", "cert": cert,
                "detail": "ca.crt not found", "hint": ""}
    machine = cert_in_store(False, tp)
    user = cert_in_store(True, tp)
    if machine and user:
        detail, hint = "trusted in CurrentUser + LocalMachine Root", ""
    elif user:
        detail, hint = "trusted in CurrentUser Root only; " + MACHINE_ROOT_HINT, MACHINE_ROOT_HINT
    elif machine:
        detail, hint = "trusted in LocalMachine Root only; CA not trusted in CurrentUser Root (run Repair)", ""
    else:
        detail, hint = "not trusted in CurrentUser Root or LocalMachine Root; " + MACHINE_ROOT_HINT, MACHINE_ROOT_HINT
    return {"ok": bool(machine and user), "machine": machine, "user": user, "thumbprint": tp, "cert": cert,
            "detail": detail, "hint": hint}


def ca_trust(enable=True, cert_path=None, stores="both"):
    """Add or remove the local certificate in CurrentUser Root and LocalMachine Root (silent)."""
    cert = cert_path or ca_cert_path()
    if not cert or not os.path.isfile(cert):
        return {"ok": False, "machine": False, "user": False, "thumbprint": "", "cert": cert,
                "detail": "ca.crt not found", "hint": ""}
    tp = cert_thumbprint(cert)
    want_machine = stores in ("both", "machine")
    want_user = stores in ("both", "user")
    errors = {}
    if enable:
        if want_user and not cert_in_store(True, tp):
            ok, err = _store_add("user", cert)
            if not ok:
                errors["user"] = err
        if want_machine and not cert_in_store(False, tp):
            ok, err = _store_add("machine", cert)
            if not ok:
                errors["machine"] = err
    else:
        if want_user and cert_in_store(True, tp):
            ok, err = _store_remove("user", tp)
            if not ok:
                errors["user"] = err
        if want_machine and cert_in_store(False, tp):
            ok, err = _store_remove("machine", tp)
            if not ok:
                errors["machine"] = err
    res = ca_trusted(cert)
    res["cert"] = cert
    res["errors"] = errors
    if not enable:
        removed_user = bool(want_user and not res["user"])
        removed_machine = bool(want_machine and not res["machine"])
        left = []
        if want_user and res["user"]:
            left.append("CurrentUser Root")
        if want_machine and res["machine"]:
            left.append("LocalMachine Root")
        ok = not left
        if ok:
            if removed_user and removed_machine:
                detail = "certificate removed from CurrentUser + LocalMachine Root"
            elif removed_user:
                detail = "certificate removed from CurrentUser Root"
            elif removed_machine:
                detail = "certificate removed from LocalMachine Root"
            else:
                detail = "certificate already removed"
        elif res["user"] and res["machine"]:
            detail = "certificate is still trusted in CurrentUser + LocalMachine Root (run as admin)"
        elif res["user"]:
            detail = "certificate is still trusted in CurrentUser Root"
        else:
            detail = "removed from CurrentUser Root; still in LocalMachine Root (run as admin)"
        res.update({"ok": ok, "detail": detail, "hint": "", "removed": {"user": removed_user, "machine": removed_machine},
                    "left": left})
        return res
    if stores == "user":
        ok = bool(res["user"])
    elif stores == "machine":
        ok = bool(res["machine"])
    else:
        ok = bool(res["machine"] and res["user"])
    res["ok"] = ok
    if res["machine"] and res["user"]:
        detail = "trusted in CurrentUser + LocalMachine Root"
    elif res["user"]:
        detail = "trusted in CurrentUser Root only; " + MACHINE_ROOT_HINT
    elif res["machine"]:
        detail = "trusted in LocalMachine Root only; CA not trusted in CurrentUser Root (run Repair)"
    else:
        detail = "could not trust the certificate (run as admin)"
    if errors:
        bits = []
        if "user" in errors:
            bits.append("user Root: %s" % errors["user"])
        if "machine" in errors:
            bits.append("machine Root: %s" % errors["machine"])
        detail += " [" + "; ".join(bits) + "]"
    res["detail"] = detail
    return res


# --------------------------------------------------------------------------- server process


def pythonw_exe():
    cands = []
    exe = sys.executable or ""
    if exe:
        d, n = os.path.split(exe)
        if n.lower() == "pythonw.exe":
            cands.append(exe)
        else:
            cands.append(os.path.join(d, "pythonw.exe"))
    w = shutil.which("pythonw")
    if w:
        cands.append(w)
    if exe and not getattr(sys, "frozen", False):
        cands.append(exe)
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return "pythonw"


def read_pid_file(path=None):
    p = path or PID_FILE
    j = read_json(p, {})
    if isinstance(j, dict) and j.get("pid"):
        return j
    return None


def write_pid_file(pid, version=None, port=None, api_port=None, wss_port=None, path=None, script=None):
    p = path or PID_FILE
    data = {
        "pid": int(pid),
        "version": version or CRACK_VERSION,
        "port": int(port or SERVER_PORT),
        "api_port": int(api_port or API_PORT),
        "wss_port": int(wss_port or WSS_PORT),
        "script": script or SERVER_SCRIPT,
        "ts": time.time(),
    }
    if not write_json_atomic(p, data, indent=2):
        return None
    return data


def remove_pid_file(path=None):
    try:
        os.remove(path or PID_FILE)
    except Exception:
        pass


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


def pid_name(pid):
    if os.name != "nt":
        return ""
    try:
        snap = _snapshot_procs()
        if snap:
            got = snap.get(int(pid))
            if got:
                return got[0]
            return ""
    except Exception:
        pass
    try:
        r = subprocess.run(["tasklist", "/FI", "PID eq %d" % int(pid), "/FO", "CSV", "/NH"],
                           capture_output=True, text=True, creationflags=NO_WINDOW, timeout=20)
        lines = (r.stdout or "").strip().splitlines()
        if not lines:
            return ""
        first = lines[0].split(",")[0].strip('"')
        return "" if first.lower().startswith("info:") else first
    except Exception:
        return ""


def _is_our_process(name):
    n = (name or "").lower()
    return (not n) or ("python" in n) or ("authsrv" in n)


def port_listening(port=None, host=SERVER_HOST, timeout=0.3):
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            s.connect((host, int(port or SERVER_PORT)))
            return True
        finally:
            s.close()
    except Exception:
        return False


def server_status(port=None, pid_file=None):
    p = pid_file or PID_FILE
    info = read_pid_file(p)
    port = int(port or (info or {}).get("port") or SERVER_PORT)
    if not info:
        return {"running": False, "pid": None, "version": None, "port": port, "pid_alive": False,
                "pid_name": "", "listening": False, "pid_file": p, "ts": None}
    pid = info.get("pid")
    alive = pid_alive(pid)
    name = pid_name(pid) if alive else ""
    if alive and not _is_our_process(name):
        alive = False
    listening = port_listening(port) if alive else False
    return {"running": bool(alive and listening), "pid": pid, "version": info.get("version"), "port": port,
            "pid_alive": bool(alive), "pid_name": name, "listening": listening, "pid_file": p, "ts": info.get("ts")}


def server_start(pot_dir=None, port=None, api_port=None, wss_port=None, pid_file=None, script=None, wait=8.0):
    """Start authsrv.py hidden (pythonw) and wait until the port answers."""
    st = server_status(port=port, pid_file=pid_file)
    if st["running"]:
        return {"ok": True, "started": False, "detail": "server already running", "status": st}
    script = script or SERVER_SCRIPT
    if not os.path.isfile(script):
        return {"ok": False, "started": False, "detail": "authsrv.py not found", "status": st}
    for stale in ("direct_mode.flag", "direct_key.bin"):
        try:
            p = os.path.join(os.path.dirname(os.path.abspath(script)), stale)
            if os.path.isfile(p):
                os.remove(p)
        except Exception:
            pass
    py = pythonw_exe()
    pid_path = pid_file or PID_FILE
    cmd = [py, script,
           "--host", SERVER_HOST,
           "--port", str(int(port or SERVER_PORT)),
           "--api-port", str(int(api_port or API_PORT)),
           "--wss-port", str(int(wss_port or WSS_PORT)),
           "--pot-dir", pot_dir or POT_DIR,
           "--pid-file", pid_path]
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("_PYI_") or k.startswith("_MEI"):
            env.pop(k, None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    try:
        flags = NO_WINDOW | NEW_PROCESS_GROUP
        proc = subprocess.Popen(cmd, cwd=REPO_DIR, env=env, creationflags=flags, close_fds=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        return {"ok": False, "started": False, "detail": "start failed: %s" % e, "status": st}
    write_pid_file(proc.pid, version=CRACK_VERSION, port=port, api_port=api_port, wss_port=wss_port,
                   path=pid_path, script=script)
    deadline = time.time() + max(0.0, float(wait))
    while time.time() < deadline:
        time.sleep(0.3)
        st = server_status(port=port, pid_file=pid_path)
        if st["running"]:
            return {"ok": True, "started": True, "detail": "server started (pid %d)" % proc.pid, "status": st}
        if proc.poll() is not None:
            break
    st = server_status(port=port, pid_file=pid_path)
    return {"ok": bool(st["running"]), "started": proc.poll() is None, "pid": proc.pid,
            "detail": "server did not start (check authsrv.log)", "status": st}


def server_stop(pid_file=None):
    p = pid_file or PID_FILE
    info = read_pid_file(p)
    if not info:
        remove_pid_file(p)
        return {"ok": True, "stopped": False, "detail": "server not running", "pid": None}
    pid = int(info.get("pid") or 0)
    alive = pid_alive(pid)
    name = pid_name(pid) if alive else ""
    ours = _is_our_process(name)
    if alive and ours:
        if os.name == "nt":
            try:
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                               creationflags=NO_WINDOW, timeout=30)
            except Exception:
                pass
        else:
            try:
                os.kill(pid, 15)
            except Exception:
                pass
        deadline = time.time() + 5.0
        while time.time() < deadline and pid_alive(pid):
            time.sleep(0.2)
    remove_pid_file(p)
    still = pid_alive(pid) and _is_our_process(pid_name(pid))
    return {"ok": not still, "stopped": bool(alive and ours), "pid": pid,
            "detail": "server stopped" if not still else "could not stop pid %d" % pid}


def server_restart(pot_dir=None, port=None, api_port=None, wss_port=None, pid_file=None, wait=8.0):
    server_stop(pid_file=pid_file)
    return server_start(pot_dir=pot_dir, port=port, api_port=api_port, wss_port=wss_port, pid_file=pid_file, wait=wait)


# --------------------------------------------------------------------------- verify


def verify(pot_dir=None, hosts_path=None, cert_path=None, check_server=True, pid_file=None, live=False):
    """Full local check. Returns a report dict with checks, files, hosts, ca, server and problems."""
    base = pot_dir or POT_DIR
    expected = load_expected_hashes()
    live_ok = live_accept_map(live_hashes(max_age=0) if live else cached_live_hashes())
    self_updated = []
    files = {}
    missing = []
    hash_bad = []
    for rel in REQUIRED_FILES:
        p = rel_path(base, rel)
        info = {"path": p, "exists": os.path.isfile(p), "size": None, "sha256": None,
                "expected": None, "hash_ok": None, "version": None,
                "self_updated": False, "live_match": False}
        exp = expected.get(rel)
        if exp:
            info["expected"] = exp["sha256"]
        if info["exists"]:
            chk = _cached_file_check(p)
            if chk is None:
                info["error"] = "cannot read"
            else:
                info["size"], info["sha256"], info["version"] = chk
            if exp and info["sha256"]:
                accepted = set(exp.get("accepted") or ()) | {exp["sha256"]}
                info["live_match"] = info["sha256"] in live_ok.get(rel, set())
                info["hash_ok"] = info["sha256"] in accepted or info["live_match"]
                if not info["hash_ok"]:
                    hash_bad.append(rel)
                elif info["sha256"] != exp["sha256"]:
                    info["self_updated"] = True
                    self_updated.append(rel)
        else:
            missing.append(rel)
            if exp:
                info["hash_ok"] = False
        files[rel] = info
    hosts = hosts_check(hosts_path)
    ca = ca_trusted(cert_path)
    if check_server:
        server = server_status(pid_file=pid_file)
    else:
        server = {"running": False, "checked": False, "pid": None, "version": None, "port": SERVER_PORT}
    has_expected = bool(expected)
    checks = {
        "files": not missing,
        "hashes": (not hash_bad) if has_expected else True,
        "hosts": bool(hosts.get("ok")),
        "ca": bool(ca.get("ok")),
        "server": bool(server.get("running")),
    }
    problems = []
    if missing:
        problems.append("missing files: " + ", ".join(missing))
    if hash_bad:
        problems.append("file hash changed: " + ", ".join(hash_bad))
    if not checks["hosts"]:
        problems.append("hosts block is missing or wrong")
    if not checks["ca"]:
        hint = ca.get("hint") or ""
        problems.append("local certificate is not trusted" + (": " + hint if hint else ""))
    if check_server and not checks["server"]:
        problems.append("local auth server is not running")
    patched = all(checks.values())
    return {
        "ok": patched,
        "patched": patched,
        "ts": time.time(),
        "crack_version": CRACK_VERSION,
        "pot_dir": base,
        "gui_name": os.path.basename(os.path.normpath(base)),
        "app_version": (files.get("Potassium.exe") or {}).get("version") or "",
        "checks": checks,
        "files": files,
        "missing": missing,
        "hash_bad": hash_bad,
        "self_updated": self_updated,
        "live_hashes": {"ok": bool(any(live_ok.values())), "count": len(live_ok), "file": LIVE_HASHES_FILE},
        "has_expected_hashes": has_expected,
        "hosts": hosts,
        "ca": ca,
        "server": server,
        "problems": problems,
    }


# --------------------------------------------------------------------------- local session (user.bin)

FAKE_USERNAME = "local"
APP_DATA_DIR = os.environ.get("POTASSIUM_APP_DATA") or os.path.join(
    os.environ.get("APPDATA", r"C:\Users\Administrator\AppData\Roaming"), "com.pot.potassium-tauri")
USER_BIN = os.environ.get("POTASSIUM_USER_BIN") or os.path.join(APP_DATA_DIR, "user.bin")


def user_bin_path():
    return USER_BIN


def _b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def fake_jwt(username=None, days=3650):
    """Fake three-part JWT with a numeric exp far in the future. The local app
    only checks that exp is a number in the future, not the signature."""
    now = int(time.time())
    user = username or FAKE_USERNAME
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64url(json.dumps({"sub": user, "username": user, "iat": now, "exp": now + int(days) * 86400},
                                 separators=(",", ":")).encode())
    sig = _b64url(hashlib.sha256(("potassium-local-session-" + payload).encode()).digest())
    return header + "." + payload + "." + sig


def user_bin_status(path=None):
    """Check user.bin. ok=True when it holds a session with a future numeric exp."""
    p = path or USER_BIN
    j = read_json(p, {})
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


def write_user_bin(path=None, backup_dir=None, username=None, force=False):
    """Write a fake local session in user.bin so Potassium skips the login screen.
    The first real user.bin is kept in Backups\\user.bin.orig."""
    p = path or USER_BIN
    bdir = backup_dir or BACKUP_DIR
    st = user_bin_status(p)
    if st["ok"] and not force:
        return {"ok": True, "changed": False, "path": p, "detail": "user.bin already has a valid session", "state": st}
    if os.path.isfile(p):
        orig = os.path.join(bdir, "user.bin.orig")
        try:
            if not os.path.exists(orig):
                os.makedirs(bdir, exist_ok=True)
                shutil.copyfile(p, orig)
        except Exception:
            pass
    user = username or FAKE_USERNAME
    data = {"jwt": fake_jwt(user), "username": user}
    try:
        folder = os.path.dirname(p)
        if folder:
            os.makedirs(folder, exist_ok=True)
        tmp = p + ".new"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, p)
    except Exception as e:
        return {"ok": False, "changed": False, "path": p, "detail": "user.bin write failed: %s" % e,
                "state": user_bin_status(p)}
    st = user_bin_status(p)
    return {"ok": bool(st["ok"]), "changed": True, "path": p, "detail": "fake local session written", "state": st}


def restore_user_bin(path=None, backup_dir=None):
    """Put the original user.bin back from Backups\\user.bin.orig. With no backup,
    remove user.bin only when it is our fake local session."""
    p = path or USER_BIN
    bdir = backup_dir or BACKUP_DIR
    orig = os.path.join(bdir, "user.bin.orig")
    try:
        if os.path.isfile(orig):
            folder = os.path.dirname(p)
            if folder:
                os.makedirs(folder, exist_ok=True)
            shutil.copyfile(orig, p)
            return {"ok": True, "restored": True, "path": p, "detail": "user.bin restored from backup"}
        st = user_bin_status(p)
        if st["exists"] and (st.get("username") or "").lower() == FAKE_USERNAME:
            os.remove(p)
            return {"ok": True, "restored": False, "path": p, "detail": "fake user.bin removed"}
        return {"ok": True, "restored": False, "path": p, "detail": "no user.bin backup (nothing to restore)"}
    except Exception as e:
        return {"ok": False, "restored": False, "path": p, "detail": "user.bin restore failed: %s" % e}


# --------------------------------------------------------------------------- auth verified state

AUTH_VERIFIED_FILE = "potassium-auth-verified.json"
AUTH_ERROR_FILE = "potassium-auth-error.json"
AUTH_ERROR_TEXT = {
    0: "Expired token",
    1: "Unauthorized",
    2: "Invalid token",
    3: "Invalid user",
    4: "HWID Mismatch! Use the /reset_hwid command to reset your HWID",
    5: "Ratelimited",
    6: "SESSION_INVALIDATED",
    7: "Unknown error",
    8: "Timed out",
    9: "Internal Error 1",
    10: "Internal Error 3",
    11: "Internal Error 2",
    12: "Internal Error 4",
}


AUTH_VERIFIED_BY = ("live", "test", "installer")


def auth_verified_path(cfg_dir=None):
    return os.path.join(cfg_dir or CONFIG_DIR, AUTH_VERIFIED_FILE)


def auth_error_path(cfg_dir=None):
    return os.path.join(cfg_dir or CONFIG_DIR, AUTH_ERROR_FILE)


def auth_verified_state(pot_dir=None, cfg_dir=None):
    """ok=True only when the verified file says ok and its dll_sha matches bin\\Potassium.dll."""
    base = pot_dir or POT_DIR
    p = auth_verified_path(cfg_dir)
    if not os.path.isfile(p):
        return {"ok": False, "reason": "auth not verified yet (run the hidden test)"}
    data = read_json(p, None)
    if not isinstance(data, dict) or not data:
        return {"ok": False, "reason": "auth verified file is invalid"}
    if data.get("ok") is not True:
        return {"ok": False, "reason": str(data.get("reason") or "auth not verified")}
    dll_sha = sha256_file(rel_path(base, "bin/Potassium.dll"))
    if not dll_sha:
        return {"ok": False, "reason": "bin/Potassium.dll not found; auth not verified"}
    saved = str(data.get("dll_sha") or "").strip().lower()
    if saved != dll_sha:
        return {"ok": False, "reason": "bin/Potassium.dll changed since auth was verified"}
    by = str(data.get("by") or "").strip().lower()
    if by not in AUTH_VERIFIED_BY:
        return {"ok": False, "reason": "auth not verified yet (ignored %s marker)" % (by or "unknown")}
    return {"ok": True, "reason": "auth verified (%s)" % by,
            "by": by, "ts": data.get("ts"), "dll_sha": dll_sha}


def set_auth_verified(pot_dir=None, cfg_dir=None, by="live", reason="wss handshake ok", dll_sha=None):
    base = pot_dir or POT_DIR
    sha = (dll_sha if dll_sha is not None else sha256_file(rel_path(base, "bin/Potassium.dll")) or "").lower()
    ok = bool(sha)
    data = {"ok": ok, "ts": time.time(), "dll_sha": sha, "by": by,
            "reason": reason if ok else "bin/Potassium.dll not found"}
    write_json_atomic(auth_verified_path(cfg_dir), data, indent=2)
    return data


def clear_auth_verified(pot_dir=None, cfg_dir=None, reason="auth not verified", by="watcher", dll_sha=None):
    base = pot_dir or POT_DIR
    sha = (dll_sha if dll_sha is not None else sha256_file(rel_path(base, "bin/Potassium.dll")) or "").lower()
    data = {"ok": False, "ts": time.time(), "dll_sha": sha, "by": by, "reason": reason}
    write_json_atomic(auth_verified_path(cfg_dir), data, indent=2)
    return data


def auth_error(cfg_dir=None):
    data = read_json(auth_error_path(cfg_dir), None)
    return data if isinstance(data, dict) and data else None


def set_auth_error(cfg_dir=None, code=7, text=None):
    try:
        code = int(code)
    except Exception:
        code = 7
    txt = text or AUTH_ERROR_TEXT.get(code, "Unknown error")
    data = {"ts": time.time(), "code": code, "text": txt}
    write_json_atomic(auth_error_path(cfg_dir), data, indent=2)
    return data


def clear_auth_error(cfg_dir=None):
    p = auth_error_path(cfg_dir)
    try:
        if os.path.isfile(p):
            os.remove(p)
            return True
    except Exception:
        pass
    return False


# --------------------------------------------------------------------------- panel bridge helpers

WEBVIEW2_POLICY_KEY = r"SOFTWARE\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments"
WEBVIEW2_POLICY_APP = "Potassium.exe"
WEBVIEW2_POLICY_ARGS = "--remote-debugging-port=9333 --remote-allow-origins=*"
WEBVIEW2_POLICY_BACKUP = "potassium-webview2-policy.json"


def panel_token(path=None):
    """Random API token for panel_bridge, stored in Config\\potassium-panel-token."""
    p = path or os.path.join(CONFIG_DIR, "potassium-panel-token")
    try:
        with open(p, "r", encoding="utf-8") as f:
            tok = f.read().strip()
        if len(tok) >= 16:
            return tok
    except Exception:
        pass
    tok = secrets.token_urlsafe(24)
    try:
        folder = os.path.dirname(p)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(tok)
    except Exception:
        pass
    return tok


def stop_panel_bridge(pid_file=None, timeout=30):
    """Stop the hidden panel bridge from Config\\potassium-panel.pid and remove the pid file."""
    p = pid_file or os.path.join(CONFIG_DIR, "potassium-panel.pid")
    info = read_json(p, {})
    pid = info.get("pid") if isinstance(info, dict) else None
    stopped = False
    if pid and pid_alive(pid):
        name = pid_name(pid) or ""
        if "python" in name.lower():
            if os.name == "nt":
                _run_hidden(["taskkill", "/PID", str(pid), "/T", "/F"], timeout=timeout)
            else:
                try:
                    os.kill(int(pid), 15)
                except Exception:
                    pass
            stopped = True
    try:
        os.remove(p)
    except Exception:
        pass
    return {"ok": True, "stopped": stopped, "pid": pid if stopped else None,
            "detail": "panel bridge stopped" if stopped else "panel bridge not running"}


def set_webview2_policy(enable=True, backup_path=None, sandbox_file=None, reg=None):
    """Set or remove the HKLM WebView2 CDP policy for Potassium.exe. Admin only.

    sandbox_file: JSON file used instead of the registry (tests and --test mode).
    backup_path: where the previous value is saved (Config\\potassium-webview2-policy.json).
    """
    if sandbox_file:
        data = read_json(sandbox_file, {})
        data = data if isinstance(data, dict) else {}
        bak_path = backup_path or (sandbox_file + ".backup.json")
        if enable:
            prev = data.get(WEBVIEW2_POLICY_APP)
            bak = read_json(bak_path, {})
            bak = bak if isinstance(bak, dict) else {}
            if "previous" not in bak:
                bak["previous"] = prev
                write_json_atomic(bak_path, bak, indent=2)
            data[WEBVIEW2_POLICY_APP] = WEBVIEW2_POLICY_ARGS
            write_json_atomic(sandbox_file, data, indent=2)
            return {"ok": True, "detail": "WebView2 policy set (sandbox)"}
        bak = read_json(bak_path, {})
        prev = bak.get("previous") if isinstance(bak, dict) else None
        if isinstance(prev, str) and prev:
            data[WEBVIEW2_POLICY_APP] = prev
            write_json_atomic(sandbox_file, data, indent=2)
            return {"ok": True, "detail": "WebView2 policy restored (sandbox)"}
        data.pop(WEBVIEW2_POLICY_APP, None)
        write_json_atomic(sandbox_file, data, indent=2)
        return {"ok": True, "detail": "WebView2 policy removed (sandbox)"}
    if reg is None:
        try:
            import winreg as reg
        except Exception as e:
            return {"ok": False, "detail": "winreg not available: %s" % e}
    if enable:
        try:
            with reg.CreateKeyEx(reg.HKEY_LOCAL_MACHINE, WEBVIEW2_POLICY_KEY, 0,
                                 reg.KEY_QUERY_VALUE | reg.KEY_SET_VALUE | reg.KEY_WOW64_64KEY) as k:
                try:
                    prev, _t = reg.QueryValueEx(k, WEBVIEW2_POLICY_APP)
                except FileNotFoundError:
                    prev = None
                if backup_path:
                    bak = read_json(backup_path, {})
                    bak = bak if isinstance(bak, dict) else {}
                    if "previous" not in bak:
                        bak["previous"] = prev
                        write_json_atomic(backup_path, bak, indent=2)
                reg.SetValueEx(k, WEBVIEW2_POLICY_APP, 0, reg.REG_SZ, WEBVIEW2_POLICY_ARGS)
            return {"ok": True, "detail": "WebView2 policy set (CDP port 9333)"}
        except Exception as e:
            return {"ok": False, "detail": "webview2 policy failed: %s" % e}
    try:
        bak = read_json(backup_path, {}) if backup_path else {}
        prev = bak.get("previous") if isinstance(bak, dict) else None
        with reg.OpenKey(reg.HKEY_LOCAL_MACHINE, WEBVIEW2_POLICY_KEY, 0,
                         reg.KEY_SET_VALUE | reg.KEY_WOW64_64KEY) as k:
            if isinstance(prev, str) and prev:
                reg.SetValueEx(k, WEBVIEW2_POLICY_APP, 0, reg.REG_SZ, prev)
                return {"ok": True, "detail": "WebView2 policy restored to previous value"}
            try:
                reg.DeleteValue(k, WEBVIEW2_POLICY_APP)
                return {"ok": True, "detail": "WebView2 policy removed"}
            except FileNotFoundError:
                return {"ok": True, "detail": "WebView2 policy was not set"}
    except FileNotFoundError:
        return {"ok": True, "detail": "WebView2 policy was not set"}
    except Exception as e:
        return {"ok": False, "detail": "webview2 policy remove failed: %s" % e}


# --------------------------------------------------------------------------- task and watcher

TASK_NAME = "PotassiumAutoPatch"
WATCHER_EXE = "PotassiumAutoPatch.exe"
WATCHER_SCRIPT = "potassium_autopatch.py"


def crack_dir():
    """Folder with the installed crack runtime files (Crack)."""
    return os.environ.get("POTASSIUM_CRACK_DIR") or os.path.join(POT_LOCAL_DIR, "Crack")


def _run_hidden(cmd, timeout=60):
    try:
        r = subprocess.run(cmd, capture_output=True, creationflags=NO_WINDOW, timeout=timeout)
        return r.returncode, ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace").strip()
    except Exception as e:
        return -1, str(e)


def _child_env():
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("_PYI_") or k.startswith("_MEI"):
            env.pop(k, None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _xml_escape(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def task_xml(task_name, command, arguments, user):
    """Task Scheduler XML: at logon and every 2 minutes, no time limit."""
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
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


def pythonw_for_watcher():
    """pythonw.exe used to run authsrv.py or potassium_autopatch.py as a script."""
    exe = sys.executable or ""
    cands = []
    w = shutil.which("pythonw")
    if w:
        cands.append(w)
    if exe and not getattr(sys, "frozen", False):
        cands.append(os.path.join(os.path.dirname(exe), "pythonw.exe"))
    for c in (r"C:\Program Files\Python314\pythonw.exe", r"C:\Program Files\Python313\pythonw.exe",
              r"C:\Program Files\Python312\pythonw.exe"):
        cands.append(c)
    if exe and not getattr(sys, "frozen", False):
        cands.append(exe)
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return ""


def _watcher_command(pot_dir=None):
    """(command, arguments, kind) for the watcher, or (None, None, '')."""
    pot = pot_dir or POT_DIR
    exe_path = os.path.join(pot, "Potassium.exe")
    cdir = crack_dir()
    frozen = os.path.join(cdir, WATCHER_EXE)
    if os.path.isfile(frozen):
        return frozen, '--exe "%s"' % exe_path, "exe"
    script = os.path.join(cdir, WATCHER_SCRIPT)
    py = pythonw_for_watcher()
    if os.path.isfile(script) and py:
        return py, '"%s" --exe "%s"' % (script, exe_path), "pythonw"
    return None, None, ""


def task_create(pot_dir=None):
    """Register the hidden PotassiumAutoPatch task (XML, then logon task, then HKCU Run key)."""
    command, args, kind = _watcher_command(pot_dir)
    if not command:
        return {"ok": False, "detail": "watcher not found in %s" % crack_dir()}
    cdir = crack_dir()
    user = "%s\\%s" % (os.environ.get("USERDOMAIN", ""), os.environ.get("USERNAME", ""))
    xml_path = os.path.join(cdir, "potassium-autopatch-task.xml")
    rc, out = -1, ""
    try:
        os.makedirs(cdir, exist_ok=True)
        with open(xml_path, "w", encoding="utf-16") as f:
            f.write(task_xml(TASK_NAME, command, args, user))
        rc, out = _run_hidden(["schtasks", "/Create", "/TN", TASK_NAME, "/XML", xml_path, "/F"])
    except Exception as e:
        rc, out = -1, str(e)
    method = "task xml" if rc == 0 else ""
    if rc != 0:
        rc2, out2 = _run_hidden(["schtasks", "/Create", "/TN", TASK_NAME,
                                 "/TR", '"%s" %s' % (command, args),
                                 "/SC", "ONLOGON", "/RL", "HIGHEST", "/F"])
        if rc2 == 0:
            method = "logon task"
        else:
            try:
                import winreg
                with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,
                                        r"Software\Microsoft\Windows\CurrentVersion\Run",
                                        0, winreg.KEY_SET_VALUE) as k:
                    winreg.SetValueEx(k, TASK_NAME, 0, winreg.REG_SZ, '"%s" %s' % (command, args))
                method = "run key"
            except Exception as e:
                return {"ok": False, "detail": "task register failed: %s" % (out or out2 or e)[:200]}
    return {"ok": True, "task": TASK_NAME, "method": method, "exe": command, "args": args, "kind": kind,
            "xml": xml_path, "detail": "task %s registered (%s)" % (TASK_NAME, method)}


def task_status():
    rc, out = _run_hidden(["schtasks", "/Query", "/TN", TASK_NAME])
    return {"ok": rc == 0, "exists": rc == 0, "task": TASK_NAME,
            "detail": "task exists" if rc == 0 else "task not found"}


def task_delete():
    """Delete the PotassiumAutoPatch task and the HKCU Run key fallback."""
    rc, out = _run_hidden(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"])
    run_key = False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                            0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, TASK_NAME)
            run_key = True
    except Exception:
        pass
    if rc == 0:
        detail = "task deleted"
    elif run_key:
        detail = "run key removed"
    else:
        detail = "task not found"
    return {"ok": True, "deleted": rc == 0 or run_key, "detail": detail}


def watcher_start(pot_dir=None):
    """Start the watcher hidden (PotassiumAutoPatch.exe, or pythonw + script)."""
    command, args, kind = _watcher_command(pot_dir)
    if not command:
        return {"ok": False, "detail": "watcher not found in %s" % crack_dir()}
    cdir = crack_dir()
    if kind == "exe":
        cmd = [command, "--exe", os.path.join(pot_dir or POT_DIR, "Potassium.exe")]
    else:
        cmd = [command, os.path.join(cdir, WATCHER_SCRIPT), "--exe", os.path.join(pot_dir or POT_DIR, "Potassium.exe")]
    try:
        proc = subprocess.Popen(cmd, cwd=cdir, creationflags=NO_WINDOW | NEW_PROCESS_GROUP, close_fds=True,
                                env=_child_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
    except Exception as e:
        return {"ok": False, "detail": "watcher start failed: %s" % e}
    pid_file = os.path.join(CONFIG_DIR, "potassium-watcher.pid")
    write_json_atomic(pid_file, {"pid": proc.pid, "kind": kind, "ts": time.time()}, indent=2)
    return {"ok": True, "pid": proc.pid, "kind": kind, "detail": "watcher started (pid %d)" % proc.pid}


def watcher_stop(timeout=30):
    """Stop the watcher: PotassiumAutoPatch.exe, the saved pythonw pid, or any
    python process running potassium_autopatch.py."""
    stopped = []
    rc, out = _run_hidden(["taskkill", "/IM", WATCHER_EXE, "/T", "/F"], timeout=timeout)
    if rc == 0:
        stopped.append(WATCHER_EXE)
    pid_file = os.path.join(CONFIG_DIR, "potassium-watcher.pid")
    info = read_json(pid_file, {})
    pid = info.get("pid") if isinstance(info, dict) else None
    if pid and pid_alive(pid) and "python" in (pid_name(pid) or "").lower():
        _run_hidden(["taskkill", "/PID", str(pid), "/T", "/F"], timeout=timeout)
        stopped.append("pid %s" % pid)
    try:
        os.remove(pid_file)
    except Exception:
        pass
    if os.name == "nt":
        ps = ("Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' OR Name='python.exe'\" | "
              "Where-Object { $_.CommandLine -like '*potassium_autopatch.py*' } | "
              "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                               capture_output=True, creationflags=NO_WINDOW, timeout=20)
            if r.returncode == 0:
                stopped.append("python watcher")
        except Exception:
            pass
    return {"ok": True, "stopped": stopped,
            "detail": "watcher stopped" if stopped else "watcher not running"}


def setup_task_watcher(pot_dir=None, start=True):
    """Register the PotassiumAutoPatch task and start the watcher hidden."""
    t = task_create(pot_dir=pot_dir)
    out = {"ok": t.get("ok", False), "task": t, "watcher": None, "detail": t.get("detail") or ""}
    if not t.get("ok"):
        return out
    if start:
        w = watcher_start(pot_dir=pot_dir)
        out["watcher"] = w
        out["ok"] = bool(t.get("ok") and w.get("ok"))
        out["detail"] = "%s; %s" % (t.get("detail"), w.get("detail"))
    return out
