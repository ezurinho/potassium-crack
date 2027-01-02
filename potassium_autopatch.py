#!/usr/bin/env python3
"""Potassium autopatch: keeps the local auth crack alive and up to date.

Runs hidden (pythonw). Checks the Potassium install, the POTASSIUM-CRACK hosts
block, the local root certificate and the local auth server. A small Crack Agent
observes, decides, acts, verifies and learns which fix works per problem. The
watcher also self-updates from GitHub version.json and writes a heartbeat and an
agent report for the Crack panel.
"""
import ctypes
import json
import os
import re
import subprocess
import sys
import time
import traceback

import potassium_core as core
try:
    import fflags_presets as fflags
except Exception:  # pragma: no cover - fflags is optional at import time
    fflags = None

WORK = os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(WORK, "autopatch.log")
STATE = os.path.join(WORK, "autopatch_state.json")
VERSION_FILE = os.path.join(WORK, "crack_version.json")
AGENT_MEMORY_FILE = os.path.join(WORK, "agent_memory.json")
CRACK_VERSION = core.CRACK_VERSION
UPDATE_MANIFEST = os.environ.get("POTASSIUM_UPDATE_URL", core.UPDATE_MANIFEST)
UPDATE_EVERY = 25
UPDATE_RETRY = 15
FFLAGS_EVERY = 20
UPDATE_FILES = ("potassium_core.py", "potassium_autopatch.py", "authsrv.py", "PotassiumAutoPatch.exe",
                "panel_bridge.py", "panel.js", "crack_ui.js", "fflags_presets.py")
POLL_SECONDS = 10
AGENT_EVERY = 30
AGENT_CHECKS = 6
TASK_NAME = "PotassiumAutoPatch"
LIVE_HASHES_EVERY = 1800
PANEL_EVERY = 30
WINREG = None


def _config_file(name):
    return os.path.join(core.CONFIG_DIR, name)


def _panel_script():
    return os.path.join(WORK, "panel_bridge.py")


def _panel_pid_file():
    return _config_file("potassium-panel.pid")


def _diagnose_path():
    return _config_file("potassium-diagnose.json")


def _repair_path():
    return _config_file("potassium-crack-repair.json")


def _update_check_path():
    return _config_file("potassium-update-check.json")


def _wss_log_path():
    env = os.environ.get("POTASSIUM_WSS_LOG")
    if env:
        return env
    base = os.path.dirname(os.path.abspath(core.CONFIG_DIR))
    cands = [
        os.path.join(base, "Crack", "wss.log"),
        os.path.join(base, "wss", "wss.log"),
    ]
    try:
        cd = core.crack_dir()
        if cd:
            cands.append(os.path.join(cd, "wss.log"))
    except Exception:
        pass
    for c in cands:
        if os.path.isfile(c):
            return c
    return cands[0]


WSS_ERROR_RE = re.compile(r"error_code=(\d+)")


def _apply_wss_line(line, pot_dir, state, now):
    if "auth ok" in line:
        data = core.set_auth_verified(pot_dir, core.CONFIG_DIR, by="live", reason="wss handshake ok")
        core.clear_auth_error(core.CONFIG_DIR)
        state["auth_verified"] = bool(data.get("ok"))
        state["wss_last_err"] = None
        log("wss auth ok: attach verified (dll sha %s)" % (str(data.get("dll_sha") or "")[:12] or "missing"))
        return "ok"
    m = WSS_ERROR_RE.search(line)
    if m:
        try:
            code = int(m.group(1))
        except Exception:
            code = 7
        prev = state.get("wss_last_err") or {}
        if isinstance(prev, dict) and prev.get("code") == code and now - float(prev.get("ts") or 0) < 5:
            return "error"
        text = core.AUTH_ERROR_TEXT.get(code, "Unknown error")
        core.set_auth_error(core.CONFIG_DIR, code, text)
        core.clear_auth_verified(pot_dir, core.CONFIG_DIR, reason="auth error code %d" % code, by="watcher")
        state["auth_verified"] = False
        state["wss_last_err"] = {"code": code, "ts": now}
        log("AUTH ERROR code=%d: attach disabled" % code)
        return "error"
    return ""


def watch_wss_log(state, pot_dir=None):
    """Read new wss.log lines and update the auth verified / auth error files."""
    pot_dir = pot_dir or state.get("pot_dir") or core.POT_DIR
    path = _wss_log_path()
    try:
        st = os.stat(path)
    except OSError:
        state["wss_log_path"] = path
        state["wss_log_offset"] = 0
        state["auth_verified"] = bool(core.auth_verified_state(pot_dir, core.CONFIG_DIR).get("ok"))
        return state
    offset = int(state.get("wss_log_offset") or 0)
    if state.get("wss_log_path") != path or st.st_size < offset:
        offset = 0
        if st.st_size > 262144:
            offset = st.st_size - 65536
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            chunk = f.read()
    except Exception:
        return state
    changed = False
    if chunk:
        raw_lines = chunk.split(b"\n")
        partial = raw_lines.pop()
        consumed = len(chunk) - len(partial)
        now = time.time()
        for raw in raw_lines:
            if _apply_wss_line(raw.decode("utf-8", "replace"), pot_dir, state, now):
                changed = True
        offset += consumed
        state["wss_log_path"] = path
        state["wss_log_offset"] = offset
    state["auth_verified"] = bool(core.auth_verified_state(pot_dir, core.CONFIG_DIR).get("ok"))
    if changed:
        save_state(state)
    return state


def log(msg):
    try:
        line = time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg + "\n"
        folder = os.path.dirname(LOG)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line)
        if os.path.getsize(LOG) > 400_000:
            with open(LOG, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()[-1500:]
            with open(LOG, "w", encoding="utf-8") as f:
                f.writelines(lines)
    except Exception:
        pass


def load_state():
    try:
        with open(STATE, "r", encoding="utf-8") as f:
            j = json.load(f)
        return j if isinstance(j, dict) else {}
    except Exception:
        return {}


def save_state(state):
    try:
        core.write_json_atomic(STATE, state, indent=2)
    except Exception:
        pass


def load_version():
    try:
        with open(VERSION_FILE, "r", encoding="utf-8") as f:
            return json.load(f).get("version", CRACK_VERSION)
    except Exception:
        return CRACK_VERSION


def _ver_tuple(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except Exception:
        return (0,)


def save_version(version):
    core.write_json_atomic(VERSION_FILE, {"version": version, "ts": time.time()}, indent=2)


def _download(url, timeout=60):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "PotassiumAutoPatch"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _replace_file(dst, data):
    tmp = dst + ".new"
    folder = os.path.dirname(dst)
    if folder:
        os.makedirs(folder, exist_ok=True)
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
        os.replace(tmp, dst)


def self_update(state, check_only=False):
    """Check the public releases repo for a newer crack and update the watcher files."""
    now = time.time()
    if state.get("update_check") and now - state["update_check"] < UPDATE_EVERY:
        return state
    state["update_check"] = now
    save_state(state)
    try:
        manifest = json.loads(_download(UPDATE_MANIFEST, 20).decode("utf-8"))
    except Exception as e:
        state["update_ok"] = False
        state["update_error"] = str(e)[:160]
        state["update_check"] = now - UPDATE_EVERY + UPDATE_RETRY
        save_state(state)
        log("self-update: manifest unavailable (%s)" % e)
        return state
    latest = str(manifest.get("version", ""))
    state["latest"] = latest
    state["latest_ts"] = now
    state["update_ok"] = True
    state.pop("update_error", None)
    save_state(state)
    if check_only:
        return state
    local = load_version()
    if not latest or _ver_tuple(latest) <= _ver_tuple(local):
        return state
    files = manifest.get("files") or {}
    changed = []
    for name in UPDATE_FILES:
        info = files.get(name)
        if not isinstance(info, dict):
            continue
        sha = str(info.get("sha256") or "").strip().lower()
        url = str(info.get("url") or "")
        if not sha or not url:
            continue
        dst = os.path.join(WORK, name)
        try:
            if os.path.isfile(dst) and core.sha256_file(dst) == sha:
                continue
            data = _download(url, 120)
            if core.sha256(data) != sha:
                log("self-update: sha mismatch for %s" % name)
                continue
            _replace_file(dst, data)
            changed.append(name)
        except Exception as e:
            log("self-update: %s failed: %s" % (name, e))
    if changed:
        save_version(latest)
        log("SELF-UPDATED to %s (%s)" % (latest, ", ".join(changed)))
        if "potassium_core.py" in changed or "authsrv.py" in changed:
            state["restart_server"] = True
        if "potassium_autopatch.py" in changed or "PotassiumAutoPatch.exe" in changed:
            state["restart"] = True
        if "panel_bridge.py" in changed or "panel.js" in changed or "crack_ui.js" in changed:
            state["restart_panel"] = True
        if "fflags_presets.py" in changed:
            state["restart_panel"] = True
            state["restart"] = True
        save_state(state)
    return state


def process_once(pot_dir, state, report=None):
    """Observe the install and refresh the state. Backs up the original files once."""
    report = report or core.verify(pot_dir=pot_dir)
    try:
        core.backup_files(pot_dir=pot_dir)
    except Exception as e:
        log("backup failed: %s" % e)
    srv = report.get("server") or {}
    state.update({
        "pot_dir": pot_dir,
        "exe": os.path.join(pot_dir, "Potassium.exe"),
        "patched": core.is_patched(report),
        "checks": report["checks"],
        "files_ok": report["checks"]["files"],
        "hashes_ok": report["checks"]["hashes"],
        "hosts_ok": report["checks"]["hosts"],
        "ca_ok": report["checks"]["ca"],
        "ca_user": bool((report.get("ca") or {}).get("user")),
        "ca_machine": bool((report.get("ca") or {}).get("machine")),
        "server_ok": report["checks"]["server"],
        "server_pid": srv.get("pid"),
        "server_version": srv.get("version"),
        "app_version": report.get("app_version") or "",
        "gui_name": report.get("gui_name") or "",
        "missing": report.get("missing") or [],
        "hash_bad": report.get("hash_bad") or [],
        "self_updated": report.get("self_updated") or [],
        "live_match": [r for r, i in (report.get("files") or {}).items()
                       if isinstance(i, dict) and i.get("live_match")],
        "auth_verified": bool(core.auth_verified_state(pot_dir, core.CONFIG_DIR).get("ok")),
        "ts": time.time(),
    })
    save_state(state)
    return state


def _write_heartbeat(pot_dir, state):
    """Write Config\\potassium-crack-watch.json so the Crack panel sees the watcher is alive."""
    try:
        srv = core.server_status()
        paused_until = int(core.load_settings().get("crack.pause_until") or 0)
        if paused_until and paused_until <= time.time():
            paused_until = 0
        latest = state.get("latest")
        data = {
            "version": CRACK_VERSION,
            "ts": time.time(),
            "pot_dir": pot_dir,
            "patched": bool(state.get("patched")),
            "server": bool(srv.get("running")),
            "server_pid": srv.get("pid"),
            "server_version": srv.get("version"),
            "port": srv.get("port") or core.SERVER_PORT,
            "hosts": bool(state.get("hosts_ok")),
            "ca": bool(state.get("ca_ok")),
            "ca_user": bool(state.get("ca_user")),
            "ca_machine": bool(state.get("ca_machine")),
            "files": bool(state.get("files_ok")),
            "hashes": bool(state.get("hashes_ok")),
            "self_updated": state.get("self_updated") or [],
            "app_version": state.get("app_version") or "",
            "gui_name": state.get("gui_name") or "",
            "latest": state.get("latest"),
            "latest_ts": state.get("latest_ts"),
            "update_ok": bool(state.get("update_ok")) if state.get("update_check") else None,
            "update_error": state.get("update_error") or "",
            "update_ts": state.get("update_check"),
            "update_available": bool(latest and _ver_tuple(latest) > _ver_tuple(CRACK_VERSION)),
            "paused_until": paused_until,
            "agent_status": state.get("agent_status"),
            "agent_summary": state.get("agent_summary"),
            "auth_verified": bool(state.get("auth_verified")),
        }
        core.write_json_atomic(core.WATCH_FILE, data, indent=2)
    except Exception:
        pass


def _schtasks(args):
    try:
        subprocess.run(["schtasks"] + list(args), capture_output=True, creationflags=core.NO_WINDOW, timeout=60)
    except Exception:
        pass


def _child_env():
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("_PYI_") or k.startswith("_MEI"):
            env.pop(k, None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def restart_watcher(pot_dir):
    try:
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--exe", os.path.join(pot_dir, "Potassium.exe")]
        else:
            cmd = [sys.executable, os.path.abspath(__file__), "--exe", os.path.join(pot_dir, "Potassium.exe")]
        subprocess.Popen(cmd, creationflags=core.NO_WINDOW, close_fds=True, env=_child_env())
    except Exception as e:
        log("restart failed: %s" % e)


def restart_server(state, pot_dir=None):
    """Restart the local auth server when a self-update changed authsrv.py or core."""
    if not state.get("restart_server"):
        return state
    state.pop("restart_server", None)
    save_state(state)
    try:
        core.server_stop()
        res = core.server_start(pot_dir=pot_dir)
        log("server restart: %s" % res.get("detail"))
    except Exception as e:
        log("server restart failed: %s" % e)
    return state


def reapply_fflags(state, pot_dir=None, force=False):
    """Re-apply the saved Roblox FFlags preset on start and when a new Roblox version shows up."""
    if fflags is None:
        return state
    now = time.time()
    if not force and now - state.get("fflags_check", 0) < FFLAGS_EVERY:
        return state
    state["fflags_check"] = now
    try:
        saved = fflags.load_state(fflags.default_state_path(core.CONFIG_DIR))
        preset = saved.get("preset") or ""
        if not preset or preset == "default":
            save_state(state)
            return state
        dirs = fflags.detect_dirs()
        try:
            gbs_bad = fflags.gbs_needs_apply(preset)
        except Exception:
            gbs_bad = False
        if state.get("fflags_sig") == dirs and not gbs_bad and not force:
            save_state(state)
            return state
        res = fflags.apply_preset(preset, config_dir=core.CONFIG_DIR)
        state["fflags_sig"] = dirs
        state["fflags_ts"] = now
        state["fflags_ok"] = bool(res.get("ok"))
        save_state(state)
        log("fflags preset re-applied: %s (%s/%s dirs, gbs=%s)" % (
            preset, res.get("count"), res.get("total"),
            [g.get("ok") for g in (res.get("gbs") or [])]))
    except Exception as e:
        log("fflags re-apply failed: %s" % e)
    return state


def single_instance():
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    h = k32.CreateMutexW(None, False, "Local\\PotassiumAutoPatch")
    if not h:
        return None
    if k32.GetLastError() == 183:
        return None
    return h


def restore_original(pot_dir):
    """Turn the crack off: stop the server, remove hosts block and certificate, restore files."""
    out = {"ok": True, "steps": []}
    try:
        r = core.server_stop()
        out["steps"].append("server: " + (r.get("detail") or ""))
    except Exception as e:
        out["ok"] = False
        out["steps"].append("server: %s" % e)
    try:
        r = core.hosts_block(False)
        out["steps"].append("hosts: " + (r.get("detail") or ""))
        if not r.get("ok"):
            out["ok"] = False
    except Exception as e:
        out["ok"] = False
        out["steps"].append("hosts: %s" % e)
    try:
        cert = core.ca_cert_path()
        if cert and os.path.isfile(cert):
            r = core.ca_trust(False, cert_path=cert)
            out["steps"].append("certificate: " + (r.get("detail") or ""))
            if not r.get("ok") and r.get("user"):
                out["ok"] = False
        else:
            out["steps"].append("certificate: ca.crt not found (skipped)")
    except Exception as e:
        out["ok"] = False
        out["steps"].append("certificate: %s" % e)
    try:
        restored = core.restore_files(pot_dir=pot_dir, only_missing=False)
        if restored:
            out["steps"].append("files restored: " + ", ".join(restored))
    except Exception as e:
        out["ok"] = False
        out["steps"].append("files: %s" % e)
    try:
        core.clear_auth_verified(pot_dir, core.CONFIG_DIR, reason="crack restored", by="watcher")
        core.clear_auth_error(core.CONFIG_DIR)
        out["steps"].append("auth: attach blocked (crack restored)")
    except Exception as e:
        out["ok"] = False
        out["steps"].append("auth: %s" % e)
    return out


def panel_running():
    info = core.read_json(_panel_pid_file(), {})
    if not isinstance(info, dict):
        return False
    pid = info.get("pid")
    if not pid or not core.pid_alive(pid):
        return False
    if not core.pid_same_as(pid, info.get("ts") or 0):
        return False
    return "python" in (core.pid_name(pid) or "").lower()


def _spawn_hidden(cmd, cwd=None):
    return subprocess.Popen(cmd, cwd=cwd, env=_child_env(),
                            creationflags=core.NO_WINDOW | core.NEW_PROCESS_GROUP, close_fds=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def ensure_panel_bridge(pot_dir=None):
    """Start panel_bridge.py hidden (pythonw) when it is not running."""
    if panel_running():
        return {"ok": True, "started": False, "detail": "panel bridge already running"}
    try:
        if os.path.isfile(_panel_pid_file()):
            os.remove(_panel_pid_file())
    except OSError:
        pass
    script = _panel_script()
    if not os.path.isfile(script):
        return {"ok": False, "started": False, "detail": "panel_bridge.py not found in %s" % WORK}
    py = core.pythonw_exe()
    if not py:
        return {"ok": False, "started": False, "detail": "pythonw not found"}
    token = core.panel_token()
    cmd = [py, script, "--config-dir", core.CONFIG_DIR, "--pot-dir", pot_dir or core.POT_DIR, "--token", token]
    try:
        proc = _spawn_hidden(cmd, cwd=WORK)
    except Exception as e:
        log("panel bridge start failed: %s" % e)
        return {"ok": False, "started": False, "detail": str(e)}
    log("panel bridge started (pid %d)" % proc.pid)
    return {"ok": True, "started": True, "pid": proc.pid, "detail": "panel bridge started (pid %d)" % proc.pid}


def stop_panel_bridge():
    res = core.stop_panel_bridge(_panel_pid_file())
    log("panel bridge: " + (res.get("detail") or ""))
    return res


def remove_webview2_policy():
    res = core.set_webview2_policy(False, backup_path=_config_file(core.WEBVIEW2_POLICY_BACKUP), reg=WINREG)
    log("webview2 policy: " + (res.get("detail") or ""))
    return res


def _clear_settings(*keys):
    core.update_settings(**{k: 0 for k in keys})


REQUEST_KEYS = ("crack.uninstall_requested", "crack.restore_requested", "crack.diagnose_requested",
                "crack.agent_run_requested", "crack.repair_requested", "crack.start_watcher_requested",
                "crack.update_check_requested", "crack.update_requested")


def full_repair(pot_dir):
    """Full repair like Arreglar-Potassium: hosts, certificate, user.bin, server, task."""
    steps = []

    def add(name, ok, detail):
        steps.append({"name": name, "ok": bool(ok), "detail": detail or ""})
        log("repair %s: %s (%s)" % (name, "OK" if ok else "FAIL", detail or ""))

    try:
        core.backup_files(pot_dir=pot_dir)
        add("files", True, "originals backed up in Backups")
    except Exception as e:
        add("files", False, str(e))
    try:
        r = core.hosts_block(True)
        add("hosts", bool(r.get("ok")), r.get("detail"))
    except Exception as e:
        add("hosts", False, str(e))
    try:
        r = core.ca_trust(True)
        add("ca", bool(r.get("ok")), r.get("detail"))
    except Exception as e:
        add("ca", False, str(e))
    try:
        r = core.write_user_bin()
        add("user.bin", bool(r.get("ok")), r.get("detail"))
    except Exception as e:
        add("user.bin", False, str(e))
    try:
        st = core.server_status()
        if st.get("running"):
            add("server", True, "already running (pid %s)" % st.get("pid"))
        else:
            r = core.server_start(pot_dir=pot_dir)
            add("server", bool(r.get("ok")), r.get("detail"))
    except Exception as e:
        add("server", False, str(e))
    try:
        t = core.setup_task_watcher(pot_dir=pot_dir, start=False)
        add("task", bool(t.get("ok")), t.get("detail"))
    except Exception as e:
        add("task", False, str(e))
    return {"ok": all(s["ok"] for s in steps), "steps": steps}


def _write_repair(state, steps=None, ok=None):
    data = {"ts": time.time(), "state": state, "steps": list(steps or []),
            "ok": bool(ok) if ok is not None else False}
    core.write_json_atomic(_repair_path(), data, indent=2)
    return data


def _write_update_check(state):
    latest = str(state.get("latest") or "")
    local = load_version()
    data = {
        "ts": time.time(),
        "ok": bool(state.get("update_ok")),
        "local": local,
        "latest": latest,
        "update_available": bool(latest and _ver_tuple(latest) > _ver_tuple(local)),
        "error": state.get("update_error") or "",
    }
    core.write_json_atomic(_update_check_path(), data, indent=2)
    return data


def _hosts_block_text():
    try:
        with open(core.HOSTS_FILE, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except Exception:
        return ""
    out, inside = [], False
    for line in lines:
        s = line.strip()
        if s.startswith("#") and core.HOSTS_MARK in s and "start" in s.lower():
            inside = True
        if inside:
            out.append(line)
        if inside and s.startswith("#") and core.HOSTS_MARK in s and "end" in s.lower():
            break
    if not out:
        out = [l for l in lines if any(h in l for h in core.HOSTNAMES)]
    return "\n".join(out)


def _log_tail(n=20):
    try:
        with open(LOG, "r", encoding="utf-8", errors="replace") as f:
            return [l.rstrip("\r\n") for l in f.readlines()[-n:]]
    except Exception:
        return []


def _write_diagnose(pot_dir, report=None, ok=None, steps=None):
    """Write Config\\potassium-diagnose.json for the in-app panel."""
    now = time.time()
    rep = report or core.verify(pot_dir=pot_dir)
    checks = rep.get("checks") or {}
    ub = core.user_bin_status()
    hb = core.read_json(core.WATCH_FILE, {})
    hb = hb if isinstance(hb, dict) else {}
    hb_age = max(0.0, now - float(hb.get("ts") or 0)) if hb.get("ts") else None
    agent = core.read_json(core.AGENT_FILE, {})
    agent = agent if isinstance(agent, dict) else {}
    srv = rep.get("server") or {}
    ca = rep.get("ca") if isinstance(rep.get("ca"), dict) else {}
    ca_detail = ca.get("detail") or ("trusted" if checks.get("ca") else "not trusted")
    if checks.get("hashes"):
        if rep.get("self_updated"):
            hdetail = "self-updated (matches live /hashes): " + ", ".join(rep["self_updated"])
        else:
            hdetail = "all hashes match hashes.json"
    else:
        hdetail = "changed: " + ", ".join(rep.get("hash_bad") or []) or "hashes.json missing"
    items = [
        {"id": "files", "title": "Potassium files", "ok": bool(checks.get("files")),
         "detail": ("%d/%d files found" % (len(core.REQUIRED_FILES) - len(rep.get("missing") or []), len(core.REQUIRED_FILES)))
         if checks.get("files") else ("missing: " + ", ".join(rep.get("missing") or [])), "critical": True},
        {"id": "hashes", "title": "File hashes", "ok": bool(checks.get("hashes")),
         "detail": hdetail, "critical": False},
        {"id": "hosts", "title": "Hosts block", "ok": bool(checks.get("hosts")),
         "detail": ("on (127.0.0.1 auth-3430394859384.potassium.pro)" if checks.get("hosts")
                    else "block missing or wrong"), "critical": True},
        {"id": "ca", "title": "Local certificate", "ok": bool(checks.get("ca")),
         "detail": ca_detail, "critical": True},
        {"id": "server", "title": "Local server", "ok": bool(checks.get("server")),
         "detail": ("running (pid %s, port %s)" % (srv.get("pid"), srv.get("port") or core.SERVER_PORT))
         if checks.get("server") else "not running", "critical": True},
        {"id": "user_bin", "title": "Local session (user.bin)", "ok": bool(ub.get("ok")),
         "detail": ub.get("detail") or ("local session ok" if ub.get("ok") else "not valid"), "critical": True},
        {"id": "heartbeat", "title": "Watcher heartbeat", "ok": bool(hb_age is not None and hb_age < 45),
         "detail": ("fresh (%ds ago)" % int(hb_age or 0)) if hb_age is not None else "missing", "critical": False},
    ]
    if steps:
        items.extend({"id": s.get("name"), "title": "Repair: " + str(s.get("name")), "ok": bool(s.get("ok")),
                      "detail": s.get("detail") or "", "critical": True} for s in steps)
    critical_ok = all(i["ok"] for i in items if i.get("critical"))
    data = {
        "ts": now, "version": CRACK_VERSION, "ok": bool(critical_ok if ok is None else (ok and critical_ok)),
        "checks": {"files": checks.get("files"), "hashes": checks.get("hashes"), "hosts": checks.get("hosts"),
                   "ca": checks.get("ca"), "server": checks.get("server"), "user_bin": ub.get("ok")},
        "items": items,
        "problems": rep.get("problems") or [],
        "steps": [s.get("detail") for s in steps or [] if not s.get("ok")],
        "heartbeat": {"age": round(hb_age, 2) if hb_age is not None else None, "ts": hb.get("ts"),
                      "alive": bool(hb_age is not None and hb_age < 45)},
        "agent": {"status": agent.get("status"), "summary": agent.get("summary"), "ts": agent.get("ts")},
        "hosts_block": _hosts_block_text(),
        "ca": {"ok": bool(checks.get("ca")), "user": bool(ca.get("user")), "machine": bool(ca.get("machine")),
               "detail": ca_detail, "hint": ca.get("hint") or ""},
        "server": {"pid": srv.get("pid"), "port": srv.get("port") or core.SERVER_PORT,
                   "running": bool(srv.get("running"))},
        "log_tail": _log_tail(20),
    }
    core.write_json_atomic(_diagnose_path(), data, indent=2)
    return data


def _agent_mem_clear():
    _agent_mem_save({"seq": 0, "fixes": 0, "cases": {}, "history": []})


def handle_requests(pot_dir, state=None):
    """Process panel requests from Config\\potassium-crack-settings.json. True = exit."""
    st = core.load_settings()
    own = state is None
    if state is None:
        state = load_state()
    state["pot_dir"] = pot_dir
    if st.get("crack.uninstall_requested"):
        res = restore_original(pot_dir)
        _schtasks(["/Delete", "/TN", TASK_NAME, "/F"])
        stop_panel_bridge()
        remove_webview2_policy()
        _clear_settings(*REQUEST_KEYS)
        core.update_settings(**{"crack.restored": True})
        log("UNINSTALLED: " + "; ".join(res["steps"]))
        if own:
            save_state(state)
        return True
    if st.get("crack.restore_requested"):
        res = restore_original(pot_dir)
        _schtasks(["/Change", "/TN", TASK_NAME, "/DISABLE"])
        stop_panel_bridge()
        remove_webview2_policy()
        _clear_settings("crack.restore_requested", "crack.repair_requested", "crack.start_watcher_requested",
                        "crack.diagnose_requested", "crack.agent_run_requested", "crack.update_check_requested")
        core.update_settings(**{"crack.restored": True})
        log("RESTORE done: " + "; ".join(res["steps"]))
        if own:
            save_state(state)
        return True
    if st.get("crack.repair_requested"):
        _clear_settings("crack.repair_requested")
        log("repair requested from the Crack panel")
        _write_repair("running")
        res = full_repair(pot_dir)
        _agent_mem_clear()
        state["agent_check"] = 0
        state.pop("missing_since", None)
        try:
            report = core.verify(pot_dir=pot_dir)
        except Exception:
            report = None
        state = agent_tick(state, force=True, report=report)
        _write_heartbeat(pot_dir, state)
        _write_repair("done", res["steps"], res["ok"])
        try:
            fresh = core.verify(pot_dir=pot_dir)
        except Exception:
            fresh = report
        _write_diagnose(pot_dir, report=fresh, ok=res["ok"], steps=res["steps"])
        log("repair done: %s" % ("ok" if res["ok"] else "some steps failed"))
    if st.get("crack.diagnose_requested"):
        _clear_settings("crack.diagnose_requested")
        log("diagnose requested from the Crack panel")
        report = core.verify(pot_dir=pot_dir)
        state["agent_check"] = 0
        state = agent_tick(state, force=True, report=report)
        _write_heartbeat(pot_dir, state)
        try:
            fresh = core.verify(pot_dir=pot_dir)
        except Exception:
            fresh = report
        _write_diagnose(pot_dir, report=fresh)
    if st.get("crack.agent_run_requested"):
        _clear_settings("crack.agent_run_requested")
        log("agent run requested from the Crack panel")
        state["agent_check"] = 0
        state = agent_tick(state, force=True)
        _write_heartbeat(pot_dir, state)
    if st.get("crack.update_check_requested"):
        _clear_settings("crack.update_check_requested")
        log("update check requested from the Crack panel")
        state["update_check"] = 0
        state = self_update(state, check_only=True)
        _write_update_check(state)
    if st.get("crack.start_watcher_requested"):
        _clear_settings("crack.start_watcher_requested")
        log("start watcher requested from the Crack panel (watcher is already running)")
    if own:
        save_state(state)
    return False


# ---------------------------------------------------------------------------
# Crack Agent: observes, decides, acts, verifies, rolls back when a fix makes
# things worse, and learns which fix works per problem.
# ---------------------------------------------------------------------------

AGENT_STEPS = {
    "hosts_missing": [
        "Right-click Arreglar-Potassium.exe and pick Run as administrator.",
        "Or open C:\\Windows\\System32\\drivers\\etc\\hosts as administrator and add this line: 127.0.0.1 auth-3430394859384.potassium.pro",
    ],
    "hosts_stale": [
        "Open C:\\Windows\\System32\\drivers\\etc\\hosts as administrator.",
        "Delete any line that points a potassium.pro name to an address other than 127.0.0.1.",
        "Then click Run agent now again or open Arreglar-Potassium.exe.",
    ],
    "ca_missing": [
        "CA not trusted in LocalMachine Root (run Repair as admin).",
        "Run Installer Repair (or Arreglar-Potassium.exe) as administrator so ca.crt is trusted in CurrentUser Root and LocalMachine Root.",
        "Or open a terminal as administrator in the crack folder and run: certutil -addstore -f Root ca.crt",
        "If ca.crt is missing, start the watcher once so authsrv.py generates it.",
    ],
    "server_down": [
        "Open the Crack panel and click Start watcher.",
        "Check AutoPatch\\autopatch.log and potassium-authsrv.log for the reason.",
        "Make sure no other program is using port 443.",
    ],
    "files_missing": [
        "Open Arreglar-Potassium.exe as administrator to restore the missing files from Backups.",
        "If Backups has no copy, reinstall Potassium 2.7.x or copy the files back from your Potassium zip.",
    ],
    "app_updated": [
        "Potassium updated its own files.",
        "The crack recorded the new hashes and did not change any Potassium file.",
    ],
    "files_changed": [
        "The Potassium files changed and do not match the live /hashes list.",
        "They were not overwritten. Reinstall Potassium 2.7.x or update the crack.",
    ],
    "server_version_mismatch": [
        "Click Run agent now to restart the local server with the current version.",
        "If it comes back, close Potassium, run Arreglar-Potassium.exe and open Potassium again.",
    ],
    "auth_error": [
        "Attach is disabled until the WSS handshake is verified again.",
        "Close Potassium, run the hidden Roblox test, then open Potassium.",
    ],
}


def _agent_mem_load():
    try:
        with open(AGENT_MEMORY_FILE, "r", encoding="utf-8") as f:
            m = json.load(f)
        if isinstance(m, dict):
            m.setdefault("cases", {})
            m.setdefault("history", [])
            m.setdefault("seq", 0)
            m.setdefault("fixes", 0)
            for c in m["cases"].values():
                for s in (c.get("fixes") or {}).values():
                    if "streak" not in s:
                        s["streak"] = min(int(s.get("fail", 0)), 2)
                    for cs in (s.get("ctx") or {}).values():
                        if "streak" not in cs:
                            cs["streak"] = min(int(cs.get("fail", 0)), 2)
            return m
    except Exception:
        pass
    return {"seq": 0, "fixes": 0, "cases": {}, "history": []}


def _agent_mem_save(mem):
    try:
        mem["history"] = mem.get("history", [])[-40:]
        folder = os.path.dirname(AGENT_MEMORY_FILE)
        if folder:
            os.makedirs(folder, exist_ok=True)
        tmp = AGENT_MEMORY_FILE + ".new"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(mem, f, indent=1)
        os.replace(tmp, AGENT_MEMORY_FILE)
    except Exception:
        pass


def _agent_pick(mem, cid, candidates, ctx=None):
    """Fixes for a problem, best historical success first; a fix that failed twice in a row is dropped."""
    c = mem["cases"].get(cid, {})
    fx = c.get("fixes", {})
    ranked = []
    for i, name in enumerate(candidates):
        s = fx.get(name, {})
        cdict = s.get("ctx") or {}
        cs = cdict.get(ctx) if ctx else None
        if ctx and cdict:
            ok = int((cs or {}).get("ok", 0))
            fail = int((cs or {}).get("fail", 0))
            streak = int((cs or {}).get("streak", 0))
        else:
            ok, fail, streak = int(s.get("ok", 0)), int(s.get("fail", 0)), int(s.get("streak", 0))
        if streak >= 2:
            continue
        rate = (ok + 1.0) / (ok + fail + 2.0) - 0.12 * streak
        ranked.append((-rate, -ok, i, name))
    ranked.sort()
    return [r[3] for r in ranked]


def _agent_can(mem, cid, now):
    c = mem["cases"].get(cid, {})
    if c.get("manual"):
        if float(c.get("skip_until", 0)) > now:
            return False
        c["manual"] = False
        for v in c.get("fixes", {}).values():
            v["streak"] = 0
            for cv in (v.get("ctx") or {}).values():
                cv["streak"] = 0
        c["cooldown_until"] = 0
    return float(c.get("cooldown_until", 0)) <= now


def _agent_state(mem, cid, now):
    c = mem["cases"].get(cid, {})
    return "manual" if c.get("manual") and float(c.get("skip_until", 0)) > now else "warn"


def _agent_record(mem, cid, fix, ok, detail, candidates, now, ctx=None):
    c = mem["cases"].setdefault(cid, {})
    c.setdefault("fixes", {})
    s = c["fixes"].setdefault(fix, {})
    s.setdefault("ok", 0)
    s.setdefault("fail", 0)
    s.setdefault("streak", 0)
    c["last_ts"] = now
    c["last"] = "ok" if ok else "fail"
    s["last_ts"] = now
    cs = None
    if ctx:
        cs = s.setdefault("ctx", {}).setdefault(ctx, {"ok": 0, "fail": 0, "streak": 0})
        cs["last_ts"] = now
    if ok:
        s["ok"] = int(s["ok"]) + 1
        s["streak"] = 0
        if cs is not None:
            cs["ok"] = int(cs.get("ok", 0)) + 1
            cs["streak"] = 0
        c["cooldown_until"] = now + 45
        c["manual"] = False
        mem["seq"] = int(mem.get("seq", 0)) + 1
        mem["fixes"] = int(mem.get("fixes", 0)) + 1
        mem["last_case"] = {"n": mem["seq"], "id": cid, "fix": fix, "ts": now, "ok": True, "detail": detail[:160]}
        log("AGENT FIXED %s (case #%d, fix=%s): %s" % (cid, mem["seq"], fix, detail[:200]))
    else:
        s["fail"] = int(s["fail"]) + 1
        s["streak"] = int(s["streak"]) + 1
        if cs is not None:
            cs["fail"] = int(cs.get("fail", 0)) + 1
            cs["streak"] = int(cs.get("streak", 0)) + 1
        c["cooldown_until"] = now + 90
        left = _agent_pick(mem, cid, candidates, ctx)
        if not left:
            c["manual"] = True
            c["skip_until"] = now + 6 * 3600
            log("AGENT GAVE UP %s: every fix failed twice (%s)" % (cid, detail[:160]))
        else:
            log("AGENT fix failed %s (fix=%s, %d more to try): %s" % (cid, fix, len(left), detail[:200]))
    mem["history"].append({"ts": now, "n": mem.get("seq", 0) if ok else 0, "id": cid, "fix": fix,
                           "ok": bool(ok), "detail": detail[:160]})
    return c


def _agent_learned(mem):
    """Compact view of what the agent knows: best fix and record per problem."""
    out = {}
    for cid, c in (mem.get("cases") or {}).items():
        fx = c.get("fixes") or {}
        if not fx:
            continue
        best, best_rate = "", -1.0
        fixes = {}
        for name, s in fx.items():
            ok, fail = int(s.get("ok", 0)), int(s.get("fail", 0))
            rate = (ok + 1.0) / (ok + fail + 2.0)
            fixes[name] = {"ok": ok, "fail": fail, "streak": int(s.get("streak", 0))}
            if rate > best_rate:
                best, best_rate = name, rate
        out[cid] = {"best": best, "fixes": fixes}
    return out


def _agent_apply(mem, cid, fixname, res, candidates, now, ctx=None):
    ok = bool(res.get("ok"))
    detail = str(res.get("detail") or "")
    if not ok and res.get("rollback"):
        try:
            res["rollback"]()
            detail += " (rolled back)"
        except Exception:
            pass
    _agent_record(mem, cid, fixname, ok, detail, candidates, now, ctx)
    return ok, detail


def _agent_fix_hosts_add(obs):
    r = core.hosts_block(True)
    if r.get("ok"):
        return {"ok": True, "detail": "hosts block added"}
    return {"ok": False, "detail": r.get("detail") or "hosts write failed (needs admin)"}


def _agent_fix_hosts_rewrite(obs):
    core.hosts_block(False)
    r = core.hosts_block(True)
    if r.get("ok"):
        return {"ok": True, "detail": "hosts block rewritten"}
    return {"ok": False, "detail": r.get("detail") or "hosts write failed (needs admin)"}


def _agent_fix_ca_trust(obs):
    r = core.ca_trust(True)
    if r.get("ok"):
        return {"ok": True, "detail": "certificate " + (r.get("detail") or "trusted")}
    return {"ok": False, "detail": r.get("detail") or core.MACHINE_ROOT_HINT}


def _agent_fix_server_start(obs):
    r = core.server_start(pot_dir=obs.get("pot_dir"))
    if r.get("ok"):
        return {"ok": True, "detail": r.get("detail") or "server started"}
    return {"ok": False, "detail": r.get("detail") or "server did not start"}


def _agent_fix_server_restart(obs):
    core.server_stop()
    r = core.server_start(pot_dir=obs.get("pot_dir"))
    if r.get("ok"):
        return {"ok": True, "detail": "server restarted"}
    return {"ok": False, "detail": r.get("detail") or "server did not start"}


def _agent_fix_files_restore(obs):
    restored = core.restore_files(pot_dir=obs.get("pot_dir"))
    still = [rel for rel in (obs.get("missing") or []) if not os.path.isfile(core.rel_path(obs["pot_dir"], rel))]
    if still:
        return {"ok": False, "detail": "no backup for: " + ", ".join(still)}
    if restored:
        return {"ok": True, "detail": "restored from Backups: " + ", ".join(restored)}
    return {"ok": False, "detail": "files are still missing"}


def _agent_fix_refresh_hashes(obs):
    res = core.refresh_hashes(pot_dir=obs.get("pot_dir"))
    if res.get("ok"):
        return {"ok": True,
                "detail": "hashes.json updated: " + (", ".join(sorted(res.get("changed") or {})) or "already current")}
    return {"ok": False, "detail": "could not write hashes.json"}


def _agent_fix_disable_attach(obs):
    err = obs.get("auth_error") or core.auth_error(core.CONFIG_DIR) or {}
    code = err.get("code") if isinstance(err, dict) else None
    reason = "auth error code %s" % code if code is not None else "auth not verified"
    core.clear_auth_verified(obs.get("pot_dir"), core.CONFIG_DIR, reason=reason, by="agent")
    st = core.auth_verified_state(obs.get("pot_dir"), core.CONFIG_DIR)
    if st.get("ok"):
        return {"ok": False, "detail": "could not disable attach"}
    return {"ok": True, "detail": "attach disabled (%s)" % reason}


AGENT_FIXES = {
    "app_updated": {"refresh_hashes": _agent_fix_refresh_hashes},
    "files_missing": {"restore_backup": _agent_fix_files_restore},
    "hosts_missing": {"add_hosts": _agent_fix_hosts_add, "rewrite_hosts": _agent_fix_hosts_rewrite},
    "hosts_stale": {"rewrite_hosts": _agent_fix_hosts_rewrite, "add_hosts": _agent_fix_hosts_add},
    "ca_missing": {"trust_ca": _agent_fix_ca_trust},
    "server_down": {"start_server": _agent_fix_server_start, "restart_server": _agent_fix_server_restart},
    "server_version_mismatch": {"restart_server": _agent_fix_server_restart},
    "auth_error": {"disable_attach": _agent_fix_disable_attach},
}


def agent_tick(state, force=False, report=None):
    now = time.time()
    if not force and now - state.get("agent_check", 0) < AGENT_EVERY:
        return state
    state["agent_check"] = now
    mem = _agent_mem_load()
    pot_dir = state.get("pot_dir") or core.POT_DIR
    report = report or core.verify(pot_dir=pot_dir)
    settings = core.load_settings()
    auto_repair = settings.get("crack.auto_repair") is not False
    pause_until = int(settings.get("crack.pause_until") or 0)
    paused = bool(pause_until > now and not force)
    allow_fix = (auto_repair and not paused) or force
    auth_err = core.auth_error(core.CONFIG_DIR)
    auth_state = core.auth_verified_state(pot_dir, core.CONFIG_DIR)
    obs = {"now": now, "pot_dir": pot_dir, "report": report, "hosts": report["hosts"], "ca": report["ca"],
           "server": report["server"], "missing": report["missing"], "hash_bad": report["hash_bad"],
           "self_updated": report.get("self_updated") or [],
           "auth_error": auth_err, "auth_verified": bool(auth_state.get("ok"))}
    cases = []
    fixed = []

    def add_case(cid, title, detail="", fix="", state_="warn"):
        cases.append({"id": cid, "title": title, "state": state_, "detail": detail, "fix": fix,
                      "steps": AGENT_STEPS.get(cid, []) if state_ != "fixed" else []})

    def run_case(cid, title, detected, fn_map, why_default=""):
        if not detected:
            return False
        if not allow_fix:
            add_case(cid, title, (why_default or "problem found")
                     + (" (auto-repair is paused)" if paused else " (auto-repair is off)"), "", "warn")
            return False
        cands = list(fn_map.keys())
        if force:
            c0 = mem["cases"].get(cid, {})
            if not c0.get("manual") and float(c0.get("cooldown_until", 0)) > now:
                c0["cooldown_until"] = 0
        if not _agent_can(mem, cid, now):
            add_case(cid, title, "needs a manual fix" if _agent_state(mem, cid, now) == "manual" else "waiting to retry",
                     "", _agent_state(mem, cid, now))
            return False
        ranked = _agent_pick(mem, cid, cands)
        if not ranked:
            c = mem["cases"].setdefault(cid, {})
            c["manual"] = True
            c["skip_until"] = now + 6 * 3600
            add_case(cid, title, "no fix left to try", "", "manual")
            return False
        name = ranked[0]
        try:
            res = fn_map[name](obs)
        except Exception as e:
            res = {"ok": False, "detail": str(e)[:160]}
        ok, detail = _agent_apply(mem, cid, name, res, cands, now)
        if ok:
            fixed.append((cid, name, detail))
            add_case(cid, title, detail, name, "fixed")
        else:
            add_case(cid, title, detail or why_default or "the fix did not work", name, _agent_state(mem, cid, now))
        return ok

    if obs["missing"]:
        state.setdefault("missing_since", now)
        if obs["self_updated"] or now - float(state.get("missing_since") or now) < 30:
            add_case("files_missing", "Potassium files",
                     "files missing (waiting for update): " + ", ".join(obs["missing"]), "", "warn")
        else:
            run_case("files_missing", "Potassium files", True, AGENT_FIXES["files_missing"],
                     "files are missing: " + ", ".join(obs["missing"]))
    else:
        state.pop("missing_since", None)
        if obs["hash_bad"] and not obs["self_updated"]:
            core.live_hashes(max_age=300, timeout=3)
            report = core.verify(pot_dir=pot_dir)
            obs.update({"report": report, "hash_bad": report["hash_bad"],
                        "self_updated": report.get("self_updated") or []})
        if obs["self_updated"]:
            run_case("app_updated", "Potassium files", True, AGENT_FIXES["app_updated"],
                     "Potassium updated its own files: " + ", ".join(obs["self_updated"]))
        elif obs["hash_bad"]:
            add_case("files_changed", "Potassium files",
                     "files changed and do not match live /hashes: " + ", ".join(obs["hash_bad"]) + " (not overwritten)",
                     "", "warn")

    if obs["hosts"].get("stale"):
        run_case("hosts_stale", "Hosts file", True, AGENT_FIXES["hosts_stale"],
                 "the POTASSIUM-CRACK block points to the wrong address")
    elif not obs["hosts"].get("ok"):
        run_case("hosts_missing", "Hosts file", True, AGENT_FIXES["hosts_missing"],
                 "the POTASSIUM-CRACK block is missing")

    if not obs["ca"].get("ok"):
        run_case("ca_missing", "Local certificate", True, AGENT_FIXES["ca_missing"],
                 obs["ca"].get("detail") or "the local certificate is not trusted")

    srv = obs["server"]
    if not srv.get("running"):
        run_case("server_down", "Local auth server", True, AGENT_FIXES["server_down"],
                 "the local auth server is not running")
    elif srv.get("version") != CRACK_VERSION:
        run_case("server_version_mismatch", "Local auth server", True, AGENT_FIXES["server_version_mismatch"],
                 "the server is running an older version")

    if auth_err:
        code = auth_err.get("code")
        text = auth_err.get("text") or (core.AUTH_ERROR_TEXT.get(code, "Unknown error")
                                        if isinstance(code, int) else "Unknown error")
        if obs["auth_verified"]:
            res = _agent_fix_disable_attach(obs)
            ok, detail = _agent_apply(mem, "auth_error", "disable_attach", res, ["disable_attach"], now)
            obs["auth_verified"] = False
            if ok:
                fixed.append(("auth_error", "disable_attach", detail))
                add_case("auth_error", "Auth handshake", detail, "disable_attach", "fixed")
            else:
                add_case("auth_error", "Auth handshake", detail, "disable_attach", "warn")
        else:
            add_case("auth_error", "Auth handshake",
                     "attach disabled (auth error code %s: %s)" % (code, text), "disable_attach", "warn")

    final = core.verify(pot_dir=pot_dir) if fixed else report
    manuals = [c for c in cases if c["state"] == "manual"]
    warns = [c for c in cases if c["state"] == "warn"]
    if manuals:
        status, summary = "manual", manuals[0]["detail"] or manuals[0]["title"]
    elif fixed:
        status = "fixed"
        summary = fixed[0][2] + (" (+%d more)" % (len(fixed) - 1) if len(fixed) > 1 else "")
    elif warns:
        status, summary = "warn", warns[0]["detail"] or warns[0]["title"]
    elif paused:
        status, summary = "ok", "paused for %d min" % max(1, int((pause_until - now + 59) // 60))
    else:
        status, summary = "ok", "all good"
    lc = mem.get("last_case") or {}
    fsrv = final.get("server") or {}
    out = {
        "ts": now,
        "version": CRACK_VERSION,
        "status": status,
        "summary": summary,
        "case_no": lc.get("n") if lc.get("ok") else 0,
        "case": lc.get("id") if lc.get("ok") else None,
        "case_ts": lc.get("ts") if lc.get("ok") else None,
        "fixed": [{"id": c[0], "fix": c[1], "detail": c[2]} for c in fixed],
        "cases": cases,
        "history": mem.get("history", [])[-8:],
        "checks": AGENT_CHECKS,
        "fixes": int(mem.get("fixes", 0)),
        "state": final["checks"],
        "learned": _agent_learned(mem),
        "memory": {k: {"ok": int(v.get("ok", 0)), "fail": int(v.get("fail", 0)),
                       "fixes": {fn: {"ok": int(s.get("ok", 0)), "fail": int(s.get("fail", 0)),
                                      "streak": int(s.get("streak", 0))}
                                 for fn, s in (v.get("fixes") or {}).items()}}
                   for k, v in mem.get("cases", {}).items()},
    }
    core.write_json_atomic(core.AGENT_FILE, out, indent=1)
    _agent_mem_save(mem)
    state["patched"] = core.is_patched(final)
    state["checks"] = final["checks"]
    state["files_ok"] = final["checks"]["files"]
    state["hashes_ok"] = final["checks"]["hashes"]
    state["hosts_ok"] = final["checks"]["hosts"]
    state["ca_ok"] = final["checks"]["ca"]
    fca = final.get("ca") if isinstance(final.get("ca"), dict) else {}
    state["ca_user"] = bool(fca.get("user"))
    state["ca_machine"] = bool(fca.get("machine"))
    state["server_ok"] = final["checks"]["server"]
    state["server_pid"] = fsrv.get("pid")
    state["server_version"] = fsrv.get("version")
    state["agent_status"] = status
    state["agent_summary"] = summary
    state["agent_ts"] = now
    state["auth_verified"] = bool(core.auth_verified_state(pot_dir, core.CONFIG_DIR).get("ok"))
    save_state(state)
    return state


def main():
    pot_dir = None
    exe_arg = None
    once = False
    force_update = False
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        if args[i] == "--exe" and i + 1 < len(args):
            exe_arg = args[i + 1]
            i += 2
        elif args[i] == "--dir" and i + 1 < len(args):
            pot_dir = args[i + 1]
            i += 2
        elif args[i] == "--once":
            once = True
            i += 1
        elif args[i] == "--update":
            force_update = True
            i += 1
        else:
            i += 1
    if exe_arg:
        if os.path.isdir(exe_arg):
            pot_dir = exe_arg
        else:
            d = os.path.dirname(os.path.abspath(exe_arg))
            pot_dir = os.path.dirname(d) if os.path.basename(d).lower() == "bin" else d
    pot_dir = pot_dir or core.POT_DIR
    if not once:
        mutex = single_instance()
        if mutex is None:
            return
    state = load_state()
    state["pot_dir"] = pot_dir
    if force_update:
        state["update_check"] = 0
    if once:
        state = process_once(pot_dir, state)
        state = watch_wss_log(state, pot_dir)
        state = reapply_fflags(state, pot_dir, force=True)
        state = self_update(state)
        state = agent_tick(state, force=True)
        _write_heartbeat(pot_dir, state)
        return
    log("autopatch watcher started (pot_dir=%s)" % pot_dir)
    ensure_panel_bridge(pot_dir)
    while True:
        try:
            if handle_requests(pot_dir, state):
                return
            if time.time() - state.get("panel_check", 0) >= PANEL_EVERY:
                state["panel_check"] = time.time()
                ensure_panel_bridge(pot_dir)
            st = core.load_settings()
            requested = bool(st.get("crack.update_requested"))
            if requested:
                core.update_settings(**{"crack.update_requested": 0})
                state["update_check"] = 0
                log("update requested from the Crack panel")
            if time.time() - state.get("live_hashes_check", 0) >= LIVE_HASHES_EVERY:
                try:
                    core.live_hashes(refresh=True, timeout=3)
                except Exception:
                    pass
                state["live_hashes_check"] = time.time()
            report = core.verify(pot_dir=pot_dir)
            state = process_once(pot_dir, state, report=report)
            state = watch_wss_log(state, pot_dir)
            state = reapply_fflags(state, pot_dir)
            if requested or core.load_settings().get("crack.auto_update") is not False:
                state = self_update(state)
            state = agent_tick(state, force=False, report=report)
            if state.pop("restart_panel", False):
                save_state(state)
                stop_panel_bridge()
                ensure_panel_bridge(pot_dir)
            state = restart_server(state, pot_dir)
            _write_heartbeat(pot_dir, state)
            if state.pop("restart", False):
                save_state(state)
                try:
                    ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(mutex))
                except Exception:
                    pass
                restart_watcher(pot_dir)
                return
        except Exception:
            log("loop error: " + traceback.format_exc().replace("\n", " | "))
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
