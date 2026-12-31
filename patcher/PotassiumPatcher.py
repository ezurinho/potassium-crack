#!/usr/bin/env python3
"""Potassium Patcher: apply the local auth crack to an existing Potassium install.

No GUI installer needed. It copies the crack runtime files, backs up the
Potassium files, adds the POTASSIUM-CRACK hosts block, trusts the local CA,
writes a local session (user.bin), starts the local auth server and sets up
the hidden PotassiumAutoPatch task + watcher.

CLI: PotassiumPatcherCLI.exe --dir <potassium dir> [--silent] [--status] [--uninstall]
"""
import argparse
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FROZEN = bool(getattr(sys, "frozen", False))
MEI = getattr(sys, "_MEIPASS", "") or ""
SRC_ROOT = MEI if FROZEN else os.path.dirname(HERE)
SRC_POT = MEI if FROZEN else os.path.dirname(SRC_ROOT)
for _p in ([SRC_ROOT, HERE] if not FROZEN else [HERE]):
    if _p and _p not in sys.path:
        sys.path.insert(0, _p)

import potassium_core as core

VERSION = core.CRACK_VERSION
REPO_FILES = ["potassium_core.py", "potassium_autopatch.py", "authsrv.py", "hashes.json", "crack_ui.js",
              "panel_bridge.py", "panel.js", "certstore.py"]
WINREG = None
HTTPS_FILES = ["api_server.py", "certs.py", "ca.crt", "ca.key", "server.crt", "server.key"]
WSS_FILES = ["wss_auth.py", "static_key.json"]
REQUIRED = {"potassium_core.py", "potassium_autopatch.py", "authsrv.py", "hashes.json",
            "api_server.py", "certs.py", "certstore.py", "ca.crt", "server.crt", "server.key",
            "wss_auth.py", "static_key.json"}


def resolve_pot_dir(path):
    """Accept the Potassium folder, Potassium.exe or the bin folder."""
    p = os.path.abspath(path) if path else core.POT_DIR
    if os.path.isfile(p) or p.lower().endswith(".exe"):
        p = os.path.dirname(p)
    if os.path.basename(os.path.normpath(p)).lower() == "bin":
        parent = os.path.dirname(os.path.normpath(p))
        if os.path.isfile(os.path.join(parent, "Potassium.exe")) or not os.path.isfile(os.path.join(p, "Potassium.exe")):
            p = parent
    return p


# --------------------------------------------------------------------------- runtime files


def _bases(group):
    out = []

    def add(p):
        if p and p not in out:
            out.append(p)

    if FROZEN:
        if group != "root":
            add(os.path.join(MEI, group))
        add(MEI)
        if group == "root":
            add(os.path.join(SRC_ROOT, "dist"))
            add(SRC_ROOT)
        return out
    if group == "root":
        add(os.path.join(SRC_ROOT, "dist"))
        add(SRC_ROOT)
        add(os.path.join(SRC_POT, "dist"))
        add(SRC_POT)
    else:
        add(os.path.join(SRC_ROOT, group))
        add(SRC_ROOT)
        if group in ("https", "wss"):
            add(os.path.join(SRC_POT, group))
    return out


def find_runtime(group, name):
    for base in _bases(group):
        p = os.path.join(base, name)
        if os.path.isfile(p):
            return p
    return None


def find_watcher_exe():
    for base in _bases("root"):
        p = os.path.join(base, core.WATCHER_EXE)
        if os.path.isfile(p):
            return p
    return None


def bind_core(cdir=None):
    """Point potassium_core at the installed crack folder (Crack)."""
    cdir = os.path.abspath(cdir or core.crack_dir())
    core.REPO_DIR = cdir
    core.SERVER_SCRIPT = os.path.join(cdir, "authsrv.py")
    core.HASHES_FILE = os.path.join(cdir, "hashes.json")
    core.LIVE_HASHES_FILE = os.path.join(core.CONFIG_DIR, "potassium-live-hashes.json")
    core.BACKUP_DIR = os.environ.get("POTASSIUM_BACKUP_DIR") or os.path.join(cdir, "Backups")
    return cdir


def deploy_runtime(cdir=None):
    """Copy the crack runtime files (flat) to the Crack folder."""
    cdir = os.path.abspath(cdir or core.crack_dir())
    copied, missing = [], []
    for group, names in (("repo", REPO_FILES), ("https", HTTPS_FILES), ("wss", WSS_FILES)):
        for name in names:
            src = find_runtime(group, name)
            if not src:
                if name in REQUIRED:
                    missing.append(name)
                continue
            dst = os.path.join(cdir, name)
            try:
                if os.path.abspath(src) != os.path.abspath(dst):
                    os.makedirs(cdir, exist_ok=True)
                    shutil.copyfile(src, dst)
                copied.append(name)
            except Exception as e:
                missing.append("%s (%s)" % (name, e))
    src = find_watcher_exe()
    if src:
        dst = os.path.join(cdir, core.WATCHER_EXE)
        try:
            if os.path.abspath(src) != os.path.abspath(dst):
                os.makedirs(cdir, exist_ok=True)
                shutil.copyfile(src, dst)
            copied.append(core.WATCHER_EXE)
        except Exception as e:
            missing.append("%s (%s)" % (core.WATCHER_EXE, e))
    ok = not missing
    detail = ("%d files in %s" % (len(copied), cdir)) if ok else ("missing: " + ", ".join(missing))
    return {"ok": ok, "copied": copied, "missing": missing, "crack_dir": cdir, "detail": detail}


# --------------------------------------------------------------------------- status


def _row(name, ok, detail):
    return "  %-10s: %-4s  %s" % (name, "ok" if ok else "fail", detail)


def status_lines(pot_dir):
    """Return (patched, lines) for --status: verify() plus user.bin and heartbeat."""
    cdir = bind_core()
    rep = core.verify(pot_dir=pot_dir)
    ub = core.user_bin_status()
    hb = core.read_json(core.WATCH_FILE, {})
    hb_age = None
    if isinstance(hb, dict) and hb.get("ts"):
        try:
            hb_age = max(0, int(time.time() - float(hb["ts"])))
        except Exception:
            hb_age = None
    hb_ok = hb_age is not None and hb_age <= 30
    ch = rep["checks"]
    lines = ["Potassium Patcher status (crack v%s)" % VERSION,
             "  Potassium : %s" % pot_dir,
             "  Crack dir : %s" % cdir]
    total = len(core.REQUIRED_FILES)
    if ch["files"]:
        fdetail = "%d of %d files" % (total, total)
    else:
        fdetail = "missing: " + ", ".join(rep.get("missing") or [])
    lines.append(_row("files", ch["files"], fdetail))
    if ch["hashes"]:
        if rep.get("self_updated"):
            hdetail = "ok (self-updated): " + ", ".join(rep["self_updated"])
        else:
            hdetail = "match hashes.json" if rep.get("has_expected_hashes") else "no hashes.json (skipped)"
    else:
        hdetail = "changed: " + ", ".join(rep.get("hash_bad") or [])
    lines.append(_row("hashes", ch["hashes"], hdetail))
    hosts = rep.get("hosts") or {}
    if ch["hosts"]:
        hdetail = "%s -> %s" % (", ".join(core.HOSTNAMES), core.HOSTS_IP)
    elif hosts.get("error"):
        hdetail = "error: %s" % hosts.get("error")
    else:
        hdetail = "missing %d, stale %d" % (len(hosts.get("missing") or []), len(hosts.get("stale") or []))
    lines.append(_row("hosts", ch["hosts"], hdetail))
    ca = rep.get("ca") or {}
    lines.append(_row("ca", ch["ca"], ca.get("detail") or "not trusted"))
    srv = rep.get("server") or {}
    if ch["server"]:
        sdetail = "pid %s, port %s, v%s" % (srv.get("pid"), srv.get("port"), srv.get("version") or "?")
    elif srv.get("pid"):
        sdetail = "pid %s not listening on port %s" % (srv.get("pid"), srv.get("port"))
    else:
        sdetail = "not running"
    lines.append(_row("server", ch["server"], sdetail))
    if ub["ok"]:
        udetail = "local session (%s)" % (ub.get("username") or "?")
    elif ub["exists"]:
        udetail = ub["detail"]
    else:
        udetail = "missing: %s" % ub["path"]
    lines.append(_row("user.bin", ub["ok"], udetail))
    if hb_ok:
        hdetail = "%ds ago, v%s%s" % (hb_age, hb.get("version") or "?", ", patched" if hb.get("patched") else "")
    elif hb_age is not None:
        hdetail = "old (%ds ago), v%s" % (hb_age, hb.get("version") or "?")
    else:
        hdetail = "no heartbeat (%s)" % core.WATCH_FILE
    lines.append(_row("heartbeat", hb_ok, hdetail))
    patched = bool(ch["files"] and ch["hashes"] and ch["hosts"] and ch["ca"] and ch["server"] and ub["ok"])
    lines.append("  OVERALL   : %s" % ("PATCHED" if patched else "NOT PATCHED"))
    problems = list(rep.get("problems") or [])
    if not ub["ok"]:
        problems.append("user.bin has no local session")
    if not hb_ok:
        problems.append("watcher heartbeat is missing or old")
    if problems:
        lines.append("  problems  : " + "; ".join(problems))
    return patched, lines


# --------------------------------------------------------------------------- apply


def apply_crack(pot_dir, log=print, silent=False):
    steps = []
    total = 9

    def add(idx, name, res):
        ok = bool(res.get("ok"))
        detail = res.get("detail") or ""
        steps.append({"name": name, "ok": ok, "detail": detail})
        if not silent:
            log("[%d/%d] %-30s %s  %s" % (idx, total, name, "ok  " if ok else "FAIL", detail))
        return ok

    rep = core.verify(pot_dir=pot_dir, check_server=False)
    files_ok = bool(rep["checks"]["files"])
    missing = rep.get("missing") or []
    detail = ("%d files found" % len(core.REQUIRED_FILES)) if files_ok else ("missing: " + ", ".join(missing))
    add(1, "Check Potassium install", {"ok": files_ok, "detail": detail})
    if not files_ok:
        return _finish_apply(steps, pot_dir, silent, log)

    res = deploy_runtime()
    add(2, "Copy crack files", res)
    if not res.get("ok"):
        return _finish_apply(steps, pot_dir, silent, log)
    bind_core()

    def do_backup():
        b = core.backup_files(pot_dir=pot_dir)
        ok = len(b) >= len(core.REQUIRED_FILES)
        d = ("%d files in %s" % (len(b), core.BACKUP_DIR)) if ok else ("backed up %d of %d files" % (len(b), len(core.REQUIRED_FILES)))
        return {"ok": ok, "detail": d}

    add(3, "Backup original files", do_backup())
    add(4, "Add hosts block", core.hosts_block(True))
    add(5, "Trust local certificate", core.ca_trust(True))
    add(6, "Write local session (user.bin)", core.write_user_bin())
    add(7, "Start local auth server", core.server_start(pot_dir=pot_dir))
    add(8, "Set up task + watcher", core.setup_task_watcher(pot_dir=pot_dir))

    final = core.verify(pot_dir=pot_dir)
    ub = core.user_bin_status()
    ch = final["checks"]
    bits = []
    if not ch["files"]:
        bits.append("files")
    if not ch["hashes"]:
        bits.append("hashes changed: " + ", ".join(final.get("hash_bad") or []))
    if not ch["hosts"]:
        bits.append("hosts")
    if not ch["ca"]:
        bits.append("certificate")
    if not ch["server"]:
        bits.append("server")
    if not ub["ok"]:
        bits.append("user.bin")
    ok_final = not bits
    detail = "all checks ok" if ok_final else "failed: " + "; ".join(bits)
    if ok_final and final.get("self_updated"):
        detail += " (self-updated: " + ", ".join(final["self_updated"]) + ")"
    add(9, "Verify", {"ok": ok_final, "detail": detail})
    return _finish_apply(steps, pot_dir, silent, log)


def _finish_apply(steps, pot_dir, silent, log):
    failed = [s for s in steps if not s["ok"]]
    done = any(s["name"] == "Verify" for s in steps)
    ok = bool(done and not failed)
    if not silent:
        if ok:
            log("Result: PATCHED (%s)" % pot_dir)
        else:
            why = "; ".join("%s: %s" % (s["name"], s["detail"]) for s in failed) or "stopped early"
            log("Result: FAILED (%s)" % why)
    return {"ok": ok, "pot_dir": pot_dir, "steps": steps, "failed": [s["name"] for s in failed]}


# --------------------------------------------------------------------------- uninstall


def remove_ca():
    """Remove the local CA from CurrentUser Root and LocalMachine Root (silent, best effort)."""
    cert = core.ca_cert_path()
    if not cert or not os.path.isfile(cert):
        return {"ok": True, "detail": "no local certificate found"}
    tp = core.cert_thumbprint(cert)
    if not tp:
        return {"ok": True, "detail": "no local certificate thumbprint"}
    res = core.ca_trust(False, cert_path=cert)
    ok = not res.get("user")
    detail = res.get("detail") or ""
    if not ok:
        detail = "certificate is still trusted in CurrentUser Root" + (
            " + LocalMachine Root" if res.get("machine") else "")
    elif not detail:
        detail = "certificate removed from CurrentUser Root" if not res.get("machine") else (
            "removed from CurrentUser Root; still in LocalMachine Root (run as admin)")
    return {"ok": ok, "detail": detail, "user": bool(res.get("user")), "machine": bool(res.get("machine"))}


def remove_crack_folder():
    """Remove the crack runtime files. Keep Backups. Never delete the repo."""
    local = os.path.abspath(core.POT_LOCAL_DIR)
    cdir = os.path.abspath(core.crack_dir())
    protected = set()
    if not FROZEN:
        protected.add(os.path.abspath(SRC_ROOT))
        protected.add(os.path.abspath(SRC_POT))
        protected.add(os.path.abspath(os.path.join(SRC_POT, "https")))
        protected.add(os.path.abspath(os.path.join(SRC_POT, "wss")))

    def safe(p):
        ap = os.path.abspath(p)
        if not (ap == local or ap.startswith(local + os.sep)):
            return False
        return ap not in protected

    removed = []
    backups = os.path.join(cdir, "Backups")
    if safe(cdir) and os.path.isdir(cdir):
        for name in os.listdir(cdir):
            if name == "Backups":
                continue
            p = os.path.join(cdir, name)
            try:
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    os.remove(p)
                removed.append(name)
            except Exception:
                pass
        try:
            if not os.listdir(cdir):
                os.rmdir(cdir)
        except Exception:
            pass
    for sub in ("https", "wss", "AutoPatch"):
        p = os.path.join(local, sub)
        if safe(p) and os.path.isdir(p) and os.path.abspath(p) != cdir:
            shutil.rmtree(p, ignore_errors=True)
            removed.append(sub)
    cfg = os.path.abspath(core.CONFIG_DIR)
    if safe(cfg) and os.path.isdir(cfg):
        for name in os.listdir(cfg):
            if (name.startswith("potassium-crack-") or name.startswith("potassium-authsrv.")
                    or name.startswith("potassium-panel") or name.startswith("potassium-webview2")
                    or name.startswith("potassium-diagnose") or name.startswith("potassium-update-check")
                    or name.startswith("potassium-live-hashes") or name.startswith("potassium-auth-")):
                try:
                    os.remove(os.path.join(cfg, name))
                    removed.append("Config/" + name)
                except Exception:
                    pass
    keep = backups if os.path.isdir(backups) else ""
    detail = "removed %d item(s)" % len(removed)
    if keep:
        detail += "; Backups kept at " + keep
    return {"ok": True, "removed": removed, "backups": keep, "detail": detail}


def remove_webview2_policy():
    return core.set_webview2_policy(False, backup_path=os.path.join(core.CONFIG_DIR, core.WEBVIEW2_POLICY_BACKUP),
                                    reg=WINREG)


def uninstall_crack(pot_dir, log=print, silent=False):
    bind_core()
    steps = []
    total = 10

    def add(idx, name, fn):
        try:
            res = fn()
        except Exception as e:
            res = {"ok": False, "detail": str(e)}
        ok = bool(res.get("ok"))
        detail = res.get("detail") or ""
        steps.append({"name": name, "ok": ok, "detail": detail})
        if not silent:
            log("[%d/%d] %-34s %s  %s" % (idx, total, name, "ok  " if ok else "FAIL", detail))
        return ok

    add(1, "Stop watcher", core.watcher_stop)
    add(2, "Remove PotassiumAutoPatch task", core.task_delete)
    add(3, "Stop local auth server", core.server_stop)
    add(4, "Remove hosts block", lambda: core.hosts_block(False))
    add(5, "Remove local certificate", remove_ca)
    add(6, "Restore user.bin", core.restore_user_bin)
    add(7, "Stop panel bridge", core.stop_panel_bridge)
    add(8, "Remove WebView2 policy", remove_webview2_policy)
    add(9, "Remove Crack folder (keep Backups)", remove_crack_folder)

    def do_verify():
        rep = core.verify(pot_dir=pot_dir, check_server=False)
        hosts = rep.get("hosts") or {}
        ca = rep.get("ca") or {}
        ub = core.user_bin_status()
        bits = []
        notes = []
        if hosts.get("present") or hosts.get("mapped") or hosts.get("stale"):
            bits.append("hosts block still there")
        if ca.get("user"):
            bits.append("certificate still trusted in CurrentUser Root")
        if ca.get("machine"):
            notes.append("certificate still in LocalMachine Root (run as admin)")
        if ub["exists"] and (ub.get("username") or "").lower() == core.FAKE_USERNAME:
            bits.append("fake user.bin still there")
        ok = not bits
        if ok:
            detail = "crack off, Potassium files untouched"
            if notes:
                detail += "; " + "; ".join(notes)
        else:
            detail = "; ".join(bits)
        return {"ok": ok, "detail": detail}

    add(10, "Verify", do_verify)
    failed = [s for s in steps if not s["ok"]]
    ok = not failed
    if not silent:
        if ok:
            log("Result: UNINSTALLED (Backups kept)")
        else:
            log("Result: FAILED (%s)" % "; ".join("%s: %s" % (s["name"], s["detail"]) for s in failed))
    return {"ok": ok, "pot_dir": pot_dir, "steps": steps, "failed": [s["name"] for s in failed]}


# --------------------------------------------------------------------------- CLI


def build_parser():
    p = argparse.ArgumentParser(
        prog="PotassiumPatcherCLI",
        description="Potassium Patcher: apply the local auth crack to an existing Potassium install.")
    p.add_argument("--dir", default=None, help="Potassium install folder (default: %s)" % core.POT_DIR)
    p.add_argument("--silent", action="store_true", help="print nothing on success; errors go to stderr")
    p.add_argument("--status", action="store_true",
                   help="print a verify report (files, hashes, hosts, ca, server, user.bin, heartbeat)")
    p.add_argument("--uninstall", action="store_true",
                   help="remove hosts block, CA, task, server, watcher, user.bin session and crack files (keeps Backups)")
    p.add_argument("--version", action="version", version="Potassium crack " + VERSION)
    return p


def run_cli(argv=None, out=None):
    out = out or (lambda s: print(s, flush=True))
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.status and args.uninstall:
        parser.error("pick --status or --uninstall, not both")
    pot_dir = resolve_pot_dir(args.dir)
    if args.status:
        patched, lines = status_lines(pot_dir)
        for line in lines:
            out(line)
        return 0 if patched else 1
    if args.uninstall:
        res = uninstall_crack(pot_dir, log=out, silent=args.silent)
        return 0 if res["ok"] else 1
    if not args.silent:
        out("Potassium Patcher v%s" % VERSION)
        out("Target: %s" % pot_dir)
        out("Plan: copy crack files, backup, hosts, certificate, user.bin, server, task + watcher, verify")
    res = apply_crack(pot_dir, log=out, silent=args.silent)
    if not res["ok"] and args.silent:
        for s in res["steps"]:
            if not s["ok"]:
                print("FAIL %s: %s" % (s["name"], s["detail"]), file=sys.stderr)
    return 0 if res["ok"] else 1


def main(argv=None):
    return run_cli(argv)


if __name__ == "__main__":
    raise SystemExit(main())
