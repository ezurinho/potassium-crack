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
import subprocess
import sys
import time
import traceback

import potassium_core as core

WORK = os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(WORK, "autopatch.log")
STATE = os.path.join(WORK, "autopatch_state.json")
VERSION_FILE = os.path.join(WORK, "crack_version.json")
AGENT_MEMORY_FILE = os.path.join(WORK, "agent_memory.json")
CRACK_VERSION = core.CRACK_VERSION
UPDATE_MANIFEST = os.environ.get("POTASSIUM_UPDATE_URL", core.UPDATE_MANIFEST)
UPDATE_EVERY = 3600
UPDATE_FILES = ("potassium_core.py", "potassium_autopatch.py", "authsrv.py", "PotassiumAutoPatch.exe")
POLL_SECONDS = 5
AGENT_EVERY = 5
AGENT_CHECKS = 6
TASK_NAME = "PotassiumAutoPatch"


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
        log("self-update: manifest unavailable (%s)" % e)
        return state
    latest = str(manifest.get("version", ""))
    state["latest"] = latest
    state["latest_ts"] = now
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
        "server_ok": report["checks"]["server"],
        "server_pid": srv.get("pid"),
        "server_version": srv.get("version"),
        "app_version": report.get("app_version") or "",
        "gui_name": report.get("gui_name") or "",
        "missing": report.get("missing") or [],
        "hash_bad": report.get("hash_bad") or [],
        "ts": time.time(),
    })
    save_state(state)
    return state


def _write_heartbeat(pot_dir, state):
    """Write Config\\potassium-crack-watch.json so the Crack panel sees the watcher is alive."""
    try:
        srv = core.server_status()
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
            "files": bool(state.get("files_ok")),
            "hashes": bool(state.get("hashes_ok")),
            "app_version": state.get("app_version") or "",
            "gui_name": state.get("gui_name") or "",
            "latest": state.get("latest"),
            "latest_ts": state.get("latest_ts"),
            "agent_status": state.get("agent_status"),
            "agent_summary": state.get("agent_summary"),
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
            if not r.get("ok"):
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
    return out


def handle_requests(pot_dir):
    """Process Restore original / Uninstall requests written by the Crack panel. True = exit."""
    st = core.load_settings()
    if st.get("crack.uninstall_requested"):
        res = restore_original(pot_dir)
        _schtasks(["/Delete", "/TN", TASK_NAME, "/F"])
        core.update_settings(**{"crack.uninstall_requested": 0, "crack.restore_requested": 0,
                                "crack.diagnose_requested": 0, "crack.restored": True})
        log("UNINSTALLED: " + "; ".join(res["steps"]))
        return True
    if st.get("crack.restore_requested"):
        res = restore_original(pot_dir)
        _schtasks(["/Change", "/TN", TASK_NAME, "/DISABLE"])
        core.update_settings(**{"crack.restore_requested": 0, "crack.restored": True})
        log("RESTORE done: " + "; ".join(res["steps"]))
        return True
    return False


# ---------------------------------------------------------------------------
# Crack Agent: observes, decides, acts, verifies, rolls back when a fix makes
# things worse, and learns which fix works per problem.
# ---------------------------------------------------------------------------

AGENT_STEPS = {
    "hosts_missing": [
        "Right-click Arreglar-Potassium.exe and pick Run as administrator.",
        "Or open C:\\Windows\\System32\\drivers\\etc\\hosts as administrator and add the 5 127.0.0.1 lines for api, files, auth-3430394859384, chat and telemetry.potassium.pro.",
    ],
    "hosts_stale": [
        "Open C:\\Windows\\System32\\drivers\\etc\\hosts as administrator.",
        "Delete any line that points a potassium.pro name to an address other than 127.0.0.1.",
        "Then click Run agent now again or open Arreglar-Potassium.exe.",
    ],
    "ca_missing": [
        "Open a terminal as administrator in the crack folder.",
        "Run: certutil -addstore -f Root ca.crt",
        "Then run: certutil -user -addstore -f Root ca.crt",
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
    "server_version_mismatch": [
        "Click Run agent now to restart the local server with the current version.",
        "If it comes back, close Potassium, run Arreglar-Potassium.exe and open Potassium again.",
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
    return {"ok": False, "detail": r.get("detail") or "could not trust the certificate"}


def _agent_fix_ca_trust_user(obs):
    r = core.ca_trust(True, stores="user")
    if r.get("ok"):
        return {"ok": True, "detail": "certificate trusted (user store)"}
    return {"ok": False, "detail": r.get("detail") or "could not trust the certificate"}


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


AGENT_FIXES = {
    "files_missing": {"restore_backup": _agent_fix_files_restore},
    "hosts_missing": {"add_hosts": _agent_fix_hosts_add, "rewrite_hosts": _agent_fix_hosts_rewrite},
    "hosts_stale": {"rewrite_hosts": _agent_fix_hosts_rewrite, "add_hosts": _agent_fix_hosts_add},
    "ca_missing": {"trust_ca": _agent_fix_ca_trust, "trust_ca_user": _agent_fix_ca_trust_user},
    "server_down": {"start_server": _agent_fix_server_start, "restart_server": _agent_fix_server_restart},
    "server_version_mismatch": {"restart_server": _agent_fix_server_restart},
}


def agent_tick(state, force=False, report=None):
    now = time.time()
    if not force and now - state.get("agent_check", 0) < AGENT_EVERY:
        return state
    state["agent_check"] = now
    mem = _agent_mem_load()
    pot_dir = state.get("pot_dir") or core.POT_DIR
    report = report or core.verify(pot_dir=pot_dir)
    auto_repair = core.load_settings().get("crack.auto_repair") is not False
    allow_fix = auto_repair or force
    obs = {"now": now, "pot_dir": pot_dir, "report": report, "hosts": report["hosts"], "ca": report["ca"],
           "server": report["server"], "missing": report["missing"], "hash_bad": report["hash_bad"]}
    cases = []
    fixed = []

    def add_case(cid, title, detail="", fix="", state_="warn"):
        cases.append({"id": cid, "title": title, "state": state_, "detail": detail, "fix": fix,
                      "steps": AGENT_STEPS.get(cid, []) if state_ != "fixed" else []})

    def run_case(cid, title, detected, fn_map, why_default=""):
        if not detected:
            return False
        if not allow_fix:
            add_case(cid, title, (why_default or "problem found") + " (auto-repair is off)", "", "warn")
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
        run_case("files_missing", "Potassium files", True, AGENT_FIXES["files_missing"],
                 "files are missing: " + ", ".join(obs["missing"]))
    elif obs["hash_bad"]:
        add_case("files_changed", "Potassium files",
                 "files changed since hashes.json: " + ", ".join(obs["hash_bad"]) + " (update hashes.json if Potassium updated)",
                 "", "warn")

    if obs["hosts"].get("stale"):
        run_case("hosts_stale", "Hosts file", True, AGENT_FIXES["hosts_stale"],
                 "the POTASSIUM-CRACK block points to the wrong address")
    elif not obs["hosts"].get("ok"):
        run_case("hosts_missing", "Hosts file", True, AGENT_FIXES["hosts_missing"],
                 "the POTASSIUM-CRACK block is missing")

    if not obs["ca"].get("ok"):
        run_case("ca_missing", "Local certificate", True, AGENT_FIXES["ca_missing"],
                 "the local certificate is not trusted")

    srv = obs["server"]
    if not srv.get("running"):
        run_case("server_down", "Local auth server", True, AGENT_FIXES["server_down"],
                 "the local auth server is not running")
    elif srv.get("version") != CRACK_VERSION:
        run_case("server_version_mismatch", "Local auth server", True, AGENT_FIXES["server_version_mismatch"],
                 "the server is running an older version")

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
    state["server_ok"] = final["checks"]["server"]
    state["server_pid"] = fsrv.get("pid")
    state["server_version"] = fsrv.get("version")
    state["agent_status"] = status
    state["agent_summary"] = summary
    state["agent_ts"] = now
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
        state = self_update(state)
        state = agent_tick(state, force=True)
        _write_heartbeat(pot_dir, state)
        return
    log("autopatch watcher started (pot_dir=%s)" % pot_dir)
    while True:
        try:
            if handle_requests(pot_dir):
                return
            st = core.load_settings()
            requested = bool(st.get("crack.update_requested"))
            if requested:
                core.update_settings(**{"crack.update_requested": 0})
                state["update_check"] = 0
                log("update requested from the Crack panel")
            check_req = bool(st.get("crack.update_check_requested"))
            if check_req:
                core.update_settings(**{"crack.update_check_requested": 0})
                state["update_check"] = 0
                log("update check requested from the Crack panel")
            agent_req = bool(st.get("crack.agent_run_requested")) or bool(st.get("crack.diagnose_requested"))
            if agent_req:
                core.update_settings(**{"crack.agent_run_requested": 0, "crack.diagnose_requested": 0})
                state["agent_check"] = 0
            report = core.verify(pot_dir=pot_dir)
            state = process_once(pot_dir, state, report=report)
            if requested or core.load_settings().get("crack.auto_update") is not False:
                state = self_update(state)
            elif check_req:
                state = self_update(state, check_only=True)
            state = agent_tick(state, force=agent_req, report=report)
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
