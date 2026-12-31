#!/usr/bin/env python3
"""Tests for the Potassium installer and the Arreglar-Potassium fix app.

Every test runs in a temp sandbox folder. While a sandbox run is active,
subprocess and the real certificate/server/hosts helpers are replaced by
guards that fail the test if they are called, so nothing real is touched.
Run: python tests_installer.py  ->  ends with INSTALLER OK
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALLER_DIR = os.path.join(HERE, "installer")
FIX_DIR = os.path.join(HERE, "fix")
for d in (HERE, INSTALLER_DIR):
    if d not in sys.path:
        sys.path.insert(0, d)

import potassium_core as core
import PotassiumSetup as setup


def _load_fix():
    path = os.path.join(FIX_DIR, "Arreglar-Potassium.py")
    spec = importlib.util.spec_from_file_location("arreglar_potassium", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["arreglar_potassium"] = mod
    spec.loader.exec_module(mod)
    return mod


fixmod = _load_fix()
CHECKS = 0


def check(cond, msg):
    global CHECKS
    if not cond:
        raise AssertionError(msg)
    CHECKS += 1


def okline(name):
    return "OK    %-9s " % name


def badline(name):
    return "BAD   %-9s " % name


class NoSystemCalls:
    """Fail the test if sandbox code calls subprocess or real hosts/cert/server helpers."""

    CORE_NAMES = ("cert_in_store", "pid_alive", "pid_name", "port_listening", "flush_dns", "file_version")

    def __enter__(self):
        self.saved_run = subprocess.run
        self.saved_popen = subprocess.Popen
        self.saved_core = {n: getattr(core, n) for n in self.CORE_NAMES}

        def boom(*a, **k):
            raise AssertionError("real system call in sandbox mode: %r" % (a[:1],))

        subprocess.run = boom
        subprocess.Popen = boom
        for n in self.CORE_NAMES:
            setattr(core, n, boom)
        return self

    def __exit__(self, *exc):
        subprocess.run = self.saved_run
        subprocess.Popen = self.saved_popen
        for n, v in self.saved_core.items():
            setattr(core, n, v)
        return False


class Sandbox:
    def __init__(self):
        self.td = tempfile.TemporaryDirectory(prefix="pot_inst_test_")
        self.root = self.td.name
        self.pot = os.path.join(self.root, "PotassiumDir")
        os.makedirs(os.path.join(self.pot, "bin"))
        for rel in core.REQUIRED_FILES:
            with open(core.rel_path(self.pot, rel), "wb") as f:
                f.write(b"MZ original potassium " + rel.encode("utf-8"))
        self.userdir = os.path.join(self.root, "AppData", "Roaming", "com.pot.potassium-tauri")
        os.makedirs(self.userdir)
        self.real_user = json.dumps({"jwt": "real.jwt.token", "username": "realuser"}).encode("utf-8")
        with open(os.path.join(self.userdir, "user.bin"), "wb") as f:
            f.write(self.real_user)
        with open(os.path.join(self.userdir, "user.bin.bak"), "wb") as f:
            f.write(self.real_user)
        self.hosts = os.path.join(self.root, "hosts")
        self.orig_hosts = (
            "127.0.0.1 localhost\n::1 localhost\n# old crack block\n"
            "# POTASSIUM-CRACK start\n"
            "127.0.0.1 api.potassium.pro\n"
            "127.0.0.1 files.potassium.pro\n"
            "127.0.0.1 auth-3430394859384.potassium.pro\n"
            "127.0.0.1 chat.potassium.pro\n"
            "127.0.0.1 telemetry.potassium.pro\n"
            "# POTASSIUM-CRACK end\n"
        )
        with open(self.hosts, "w", encoding="utf-8", newline="\n") as f:
            f.write(self.orig_hosts)
        self.paths = setup.Paths(sandbox=self.root)

    def crack(self, *parts):
        return os.path.join(self.paths.crack, *parts)

    def config(self, *parts):
        return os.path.join(self.paths.config, *parts)

    def read(self, path):
        with open(path, "rb") as f:
            return f.read()

    def write(self, path, data):
        mode = "wb" if isinstance(data, bytes) else "w"
        kwargs = {} if isinstance(data, bytes) else {"encoding": "utf-8", "newline": "\n"}
        with open(path, mode, **kwargs) as f:
            f.write(data)

    def close(self):
        self.td.cleanup()


def _run_cli(script, args):
    return subprocess.run([sys.executable, script] + list(args), capture_output=True, text=True,
                          timeout=180, creationflags=core.NO_WINDOW, close_fds=True, cwd=HERE)


def test_hosts_text_single():
    base = "127.0.0.1 localhost\n"
    old = (base + "# POTASSIUM-CRACK start\n127.0.0.1 api.potassium.pro\n127.0.0.1 files.potassium.pro\n"
           "127.0.0.1 auth-3430394859384.potassium.pro\n127.0.0.1 chat.potassium.pro\n"
           "127.0.0.1 telemetry.potassium.pro\n# POTASSIUM-CRACK end\n")
    check(not setup.hosts_check_text(old)["ok"], "old 5-host block is not ok")
    out, ch = setup.hosts_apply_text(old, True)
    check(ch and setup.hosts_check_text(out)["ok"], "single host block ok")
    check("127.0.0.1 auth-3430394859384.potassium.pro" in out, "auth line present")
    for h in ("api.potassium.pro", "files.potassium.pro", "chat.potassium.pro", "telemetry.potassium.pro"):
        check(h not in out, "other host removed: " + h)
    out2, ch2 = setup.hosts_apply_text(out, True)
    check(not ch2 and out2 == out, "hosts idempotent")
    legacy = base + "# POTASSIUM-CRACK\n127.0.0.1 auth-3430394859384.potassium.pro\n127.0.0.1 api.potassium.pro\n"
    out3, ch3 = setup.hosts_apply_text(legacy, True)
    check(ch3 and setup.hosts_check_text(out3)["ok"] and "api.potassium.pro" not in out3, "legacy block cleaned")
    stale = base + "# POTASSIUM-CRACK start\n127.0.0.2 auth-3430394859384.potassium.pro\n# POTASSIUM-CRACK end\n"
    check(not setup.hosts_check_text(stale)["ok"], "wrong ip not ok")
    out4, ch4 = setup.hosts_apply_text(stale, True)
    check(ch4 and setup.hosts_check_text(out4)["ok"], "wrong ip fixed")
    off, ch5 = setup.hosts_apply_text(out4, False)
    check(ch5 and "auth-3430394859384.potassium.pro" not in off and not setup.hosts_check_text(off)["present"],
          "block removed")
    tok, exp = setup.make_fake_jwt(now=1700000000)
    check(setup.jwt_exp(tok) == exp and exp == 1700000000 + 10 * 365 * 24 * 3600, "jwt exp helper")
    check(len(tok.split(".")) == 3 and len(tok.split(".")[2]) == 43, "jwt shape")
    check(setup.jwt_exp("bad") is None and setup.jwt_exp("a.b.c") is None, "jwt bad tokens safe")
    check(setup.jwt_exp("eyJhbGciOiJIUzI1NiJ9.eyJleHAiOiIxIn0.AAAA") is None, "string exp rejected")


def test_fresh_install():
    sb = Sandbox()
    try:
        lines = []
        with NoSystemCalls():
            res = setup.run_install(sandbox=sb.root, pot_dir=sb.pot, logf=lines.append)
        text = "\n".join(lines)
        check(res["ok"], "fresh install ok: " + text)
        for name in ("find", "files", "backup", "runtime", "webview2", "user.bin", "hosts", "ca", "server",
                     "task", "watcher", "panel"):
            check(okline(name) in text, "step OK line: " + name)
        check("Result: OK (12/12 steps)" in text, "result line: " + text.splitlines()[-1])
        for name in setup.REQUIRED_RUNTIME:
            check(os.path.isfile(sb.crack(name)), "runtime copied: " + name)
        check(os.path.isfile(sb.crack("hashes.json")), "sandbox hashes.json")
        for rel in core.REQUIRED_FILES:
            check(os.path.isfile(core.backup_path(rel, sb.paths.backups)), "backup: " + rel)
        check(sb.read(os.path.join(sb.paths.backups, "user.bin.orig")) == sb.real_user, "real user.bin backed up")
        check(sb.read(os.path.join(sb.paths.backups, "hosts.orig")).decode("utf-8") == sb.orig_hosts,
              "hosts.orig kept")
        ub = json.loads(sb.read(sb.paths.userbin).decode("utf-8"))
        check(ub.get("username") == "local", "user.bin username local")
        check(len(ub["jwt"].split(".")) == 3, "jwt has 3 parts")
        exp = setup.jwt_exp(ub["jwt"])
        check(isinstance(exp, (int, float)) and exp > time.time() + 9 * 365 * 24 * 3600,
              "jwt exp is numeric now+10y")
        check(sb.read(sb.paths.userbin_bak) == sb.read(sb.paths.userbin), "user.bin.bak copy")
        ht = sb.read(sb.hosts).decode("utf-8")
        check("# POTASSIUM-CRACK start" in ht and "# POTASSIUM-CRACK end" in ht, "hosts markers")
        check("127.0.0.1 auth-3430394859384.potassium.pro" in ht, "hosts auth line")
        for h in ("api.potassium.pro", "files.potassium.pro", "chat.potassium.pro", "telemetry.potassium.pro"):
            check(h not in ht, "hosts does not redirect " + h)
        check("127.0.0.1 localhost" in ht, "hosts keeps localhost")
        check(setup.hosts_check(sb.hosts)["ok"], "hosts check ok")
        tp = core.cert_thumbprint(sb.crack("ca.crt"))
        store = json.loads(sb.read(sb.paths.certstore).decode("utf-8"))
        check(store["user"]["thumbprints"].get(tp) is True, "CA thumbprint in fake CurrentUser store")
        check(store["machine"]["thumbprints"].get(tp) is True, "CA thumbprint in fake LocalMachine store")
        check(setup.cert_trusted(sb.paths, sb.crack("ca.crt"))[0], "cert_trusted true")
        cst = setup.cert_store_state(sb.paths, sb.crack("ca.crt"))
        check(cst["ok"] and cst["user"] and cst["machine"], "cert store state both stores")
        check(okline("ca") + "trusted in CurrentUser + LocalMachine Root" in text, "install ca step both stores")
        st = setup.server_status(sb.paths)
        check(st["running"] and st["pid"], "server running in sandbox")
        pidj = json.loads(sb.read(sb.paths.pid_file).decode("utf-8"))
        check(pidj["pid"] == st["pid"] and pidj["port"] == 443, "pid file written")
        tasks = json.loads(sb.read(sb.paths.tasks).decode("utf-8"))
        check("PotassiumAutoPatch" in tasks, "task registered in sandbox")
        check(os.path.isfile(sb.paths.watcher_state), "watcher state written")
        check(setup.heartbeat_state(sb.paths)["ok"], "heartbeat fresh")
        check(os.path.isfile(sb.paths.watch_file) and os.path.isfile(sb.paths.agent_file),
              "heartbeat + agent report files")
        diag = setup.diagnose(sb.paths, sb.pot)
        check(diag["ok"], "diagnose ok after install")
        check(all(c["ok"] for c in diag["items"]),
              "all diagnose lines ok: " + json.dumps([c for c in diag["items"] if not c["ok"]]))
        dca = diag["by_name"]["ca"]
        check(dca["ok"] and "CurrentUser" in dca["detail"] and "LocalMachine" in dca["detail"],
              "diagnose ca shows both stores: " + dca["detail"])
    finally:
        sb.close()


def test_rerun_idempotent():
    sb = Sandbox()
    try:
        with NoSystemCalls():
            r1 = setup.run_install(sandbox=sb.root, pot_dir=sb.pot, logf=lambda m: None)
            check(r1["ok"], "first install ok")
            snap_user = sb.read(sb.paths.userbin)
            snap_hosts = sb.read(sb.hosts)
            snap_orig_user = sb.read(os.path.join(sb.paths.backups, "user.bin.orig"))
            snap_orig_hosts = sb.read(os.path.join(sb.paths.backups, "hosts.orig"))
            snap_pid = setup.server_status(sb.paths)["pid"]
            snap_files = {n: core.sha256_file(sb.crack(n)) for n in setup.REQUIRED_RUNTIME}
            lines = []
            r2 = setup.run_install(sandbox=sb.root, pot_dir=sb.pot, logf=lines.append)
        text = "\n".join(lines)
        check(r2["ok"], "second install ok: " + text)
        check(okline("hosts") + "hosts block already set" in text, "hosts already set")
        check(okline("ca") + "already trusted in CurrentUser + LocalMachine Root" in text, "ca already trusted")
        check(okline("user.bin") + "fake session already set" in text, "user.bin already set")
        check(okline("server") + "server already running" in text, "server already running")
        check(okline("backup") + "already backed up" in text, "backup already done")
        check(okline("task") + "PotassiumAutoPatch task already registered" in text, "task already registered")
        check(okline("watcher") + "watcher already running" in text, "watcher already running")
        check(okline("webview2") + "WebView2 policy set (sandbox)" in text, "webview2 policy step")
        check(okline("panel") + "panel bridge started (sandbox)" in text, "panel bridge step")
        check(okline("runtime") + "all 14 files already up to date" in text, "runtime up to date")
        check(sb.read(sb.paths.userbin) == snap_user, "user.bin unchanged")
        check(sb.read(sb.hosts) == snap_hosts, "hosts unchanged")
        check(sb.read(os.path.join(sb.paths.backups, "user.bin.orig")) == snap_orig_user,
              "user.bin.orig not overwritten")
        check(sb.read(os.path.join(sb.paths.backups, "hosts.orig")) == snap_orig_hosts,
              "hosts.orig not overwritten")
        check(setup.server_status(sb.paths)["pid"] == snap_pid, "server pid unchanged")
        for n in setup.REQUIRED_RUNTIME:
            check(core.sha256_file(sb.crack(n)) == snap_files[n], "runtime unchanged: " + n)
        flines = []
        with NoSystemCalls():
            rf = fixmod.run_fix(sandbox=sb.root, pot_dir=sb.pot, logf=flines.append)
        ftext = "\n".join(flines)
        check(rf["ok"], "fix on healthy sandbox ok: " + ftext)
        check("Result: OK" in ftext, "fix result OK")
        check(okline("hosts") + "hosts block already set" in ftext, "fix hosts already set")
        check(okline("watcher") + "already running" in ftext, "fix watcher already running")
    finally:
        sb.close()


def test_fix_repairs_broken_sandbox():
    sb = Sandbox()
    try:
        with NoSystemCalls():
            r1 = setup.run_install(sandbox=sb.root, pot_dir=sb.pot, logf=lambda m: None)
        check(r1["ok"], "install ok")
        sb.write(sb.hosts, "127.0.0.1 localhost\n")
        sb.write(sb.paths.certstore, json.dumps({"user": {"thumbprints": {}}, "machine": {"thumbprints": {}}}))
        os.remove(sb.paths.userbin)
        os.remove(sb.paths.userbin_bak)
        os.remove(sb.crack("wss_auth.py"))
        os.remove(sb.paths.watch_file)
        os.remove(sb.paths.agent_file)
        os.remove(sb.paths.watcher_state)
        sb.write(sb.paths.pid_file, json.dumps({"pid": 999999, "version": core.CRACK_VERSION, "port": 443}))
        check(not setup.hosts_check(sb.hosts)["ok"], "broken hosts detected")
        check(not setup.hosts_check(sb.hosts)["present"], "hosts block missing")
        check(not setup.cert_trusted(sb.paths, sb.crack("ca.crt"))[0], "CA flag missing")
        check(not setup.user_bin_info(sb.paths.userbin)["ok"], "missing user.bin detected")
        check(not setup.server_status(sb.paths)["running"], "dead server detected")
        flines = []
        with NoSystemCalls():
            res = fixmod.run_fix(sandbox=sb.root, pot_dir=sb.pot, logf=flines.append)
        text = "\n".join(flines)
        check(res["ok"], "fix ok: " + text)
        check(okline("runtime") + "copied 1 file to Crack" in text, "re-copied missing runtime files")
        check(okline("hosts") + "added 127.0.0.1 auth-3430394859384.potassium.pro" in text, "hosts re-added")
        check(okline("ca") + "trusted in CurrentUser + LocalMachine Root" in text, "ca re-trusted")
        check(okline("user.bin") + "wrote fake session" in text, "user.bin re-written")
        check(okline("server") + "server started" in text, "server restarted")
        check(okline("watcher") + "heartbeat ok" in text, "watcher restarted")
        check(okline("files") + "4/4 Potassium files found" in text, "diag files OK")
        check(okline("hashes") + "4/4 hashes match hashes.json" in text, "diag hashes OK")
        check(okline("runtime") + "14/14 crack files in Crack" in text, "diag runtime OK")
        check(okline("hosts") + "127.0.0.1 auth-3430394859384.potassium.pro" in text, "diag hosts OK")
        check(okline("ca") + "trusted in CurrentUser + LocalMachine Root" in text, "diag ca OK")
        check(okline("server") + "running (pid" in text, "diag server OK")
        check(okline("user.bin") + "username local, expires" in text, "diag user.bin OK")
        check(okline("heartbeat") + "fresh" in text, "diag heartbeat OK")
        check(okline("agent") + "ok: all good" in text, "diag agent OK")
        check("Result: OK" in text, "fix result line OK")
        check(os.path.isfile(sb.crack("wss_auth.py")) and os.path.isfile(sb.crack("ca.crt")), "files restored")
        check(setup.cert_trusted(sb.paths, sb.crack("ca.crt"))[0], "CA trusted after fix")
        store = json.loads(sb.read(sb.paths.certstore).decode("utf-8"))
        check(store["user"]["thumbprints"] and store["machine"]["thumbprints"], "fix trusts both stores")
        ht = sb.read(sb.hosts).decode("utf-8")
        check(setup.hosts_check_text(ht)["ok"] and "api.potassium.pro" not in ht, "hosts single line after fix")
        check(setup.server_status(sb.paths)["running"], "server running after fix")
        check(setup.heartbeat_state(sb.paths)["ok"], "heartbeat fresh after fix")
        check(setup.user_bin_info(sb.paths.userbin)["ok"], "user.bin ok after fix")
        check(sb.read(os.path.join(sb.paths.backups, "user.bin.orig")) == sb.real_user,
              "user.bin.orig still the real one")
        exp_token, _ = setup.make_fake_jwt(now=time.time() - 400 * 24 * 3600, years=1)
        check(setup.jwt_exp(exp_token) < time.time(), "expired token built")
        expired = json.dumps({"jwt": exp_token, "username": "local"})
        sb.write(sb.paths.userbin, expired)
        sb.write(sb.paths.userbin_bak, expired)
        info = setup.user_bin_info(sb.paths.userbin)
        check(not info["ok"] and "expired" in info["detail"], "expired user.bin detected: " + info["detail"])
        elines = []
        with NoSystemCalls():
            res2 = fixmod.run_fix(sandbox=sb.root, pot_dir=sb.pot, logf=elines.append)
        etext = "\n".join(elines)
        check(res2["ok"], "fix expired user.bin ok: " + etext)
        check(okline("user.bin") + "wrote fake session" in etext, "expired user.bin rewritten")
        ub = json.loads(sb.read(sb.paths.userbin).decode("utf-8"))
        check(setup.jwt_exp(ub["jwt"]) > time.time() + 9 * 365 * 24 * 3600, "new exp is now+10y")
        check(sb.read(sb.paths.userbin_bak) == sb.read(sb.paths.userbin), "bak updated")
        check(sb.read(os.path.join(sb.paths.backups, "user.bin.orig")) == sb.real_user,
              "user.bin.orig not clobbered by expired fake")
        clines = []
        with NoSystemCalls():
            res3 = fixmod.run_fix(sandbox=sb.root, pot_dir=sb.pot, logf=clines.append, close=True)
        check(res3["ok"], "fix --close sandbox ok")
        check(any("would close Potassium.exe (sandbox)" in l for l in clines), "close option sandbox line")
    finally:
        sb.close()


def test_installer_repair_broken_sandbox():
    sb = Sandbox()
    try:
        with NoSystemCalls():
            r1 = setup.run_install(sandbox=sb.root, pot_dir=sb.pot, logf=lambda m: None)
        check(r1["ok"], "install ok")
        sb.write(sb.hosts, "127.0.0.1 localhost\n")
        sb.write(sb.paths.certstore, json.dumps({"user": {"thumbprints": {}}, "machine": {"thumbprints": {}}}))
        os.remove(sb.paths.userbin)
        os.remove(sb.paths.userbin_bak)
        os.remove(sb.crack("wss_auth.py"))
        os.remove(sb.paths.watch_file)
        os.remove(sb.paths.agent_file)
        os.remove(sb.paths.watcher_state)
        sb.write(sb.paths.pid_file, json.dumps({"pid": 999999, "version": core.CRACK_VERSION, "port": 443}))
        check(not setup.hosts_check(sb.hosts)["ok"], "broken hosts detected")
        check(not setup.hosts_check(sb.hosts)["present"], "hosts block missing")
        check(not setup.cert_trusted(sb.paths, sb.crack("ca.crt"))[0], "CA flag missing")
        check(not setup.user_bin_info(sb.paths.userbin)["ok"], "missing user.bin detected")
        check(not setup.server_status(sb.paths)["running"], "dead server detected")
        check(not os.path.isfile(sb.crack("wss_auth.py")), "runtime file missing")
        lines = []
        with NoSystemCalls():
            res = setup.run_repair(sandbox=sb.root, pot_dir=sb.pot, logf=lines.append)
        text = "\n".join(lines)
        check(res["ok"], "repair ok: " + text)
        check("=== PotassiumSetup" in text and "repair" in text, "repair header")
        check(okline("runtime") + "copied 1 file to Crack" in text, "repair re-copied missing runtime file")
        check(okline("hosts") + "added 127.0.0.1 auth-3430394859384.potassium.pro" in text, "repair hosts re-added")
        check(okline("ca") + "trusted in CurrentUser + LocalMachine Root" in text, "repair ca re-trusted")
        check(okline("user.bin") + "wrote fake session" in text, "repair user.bin rewritten")
        check(okline("server") + "server started" in text, "repair server restarted")
        check(okline("watcher") + "heartbeat ok" in text, "repair watcher restarted")
        check(okline("files") + "4/4 Potassium files found" in text, "repair diag files OK")
        check(okline("hashes") + "4/4 hashes match hashes.json" in text, "repair diag hashes OK")
        check(okline("runtime") + "14/14 crack files in Crack" in text, "repair diag runtime OK")
        check(okline("hosts") + "127.0.0.1 auth-3430394859384.potassium.pro" in text, "repair diag hosts OK")
        check(okline("ca") + "trusted in CurrentUser + LocalMachine Root" in text, "repair diag ca OK")
        check(okline("server") + "running (pid" in text, "repair diag server OK")
        check(okline("user.bin") + "username local, expires" in text, "repair diag user.bin OK")
        check(okline("heartbeat") + "fresh" in text, "repair diag heartbeat OK")
        check(okline("agent") + "ok: all good" in text, "repair diag agent OK")
        check("Result: OK" in text, "repair result line OK")
        check(os.path.isfile(sb.crack("wss_auth.py")) and os.path.isfile(sb.crack("ca.crt")), "runtime restored")
        check(setup.cert_trusted(sb.paths, sb.crack("ca.crt"))[0], "CA trusted after repair")
        store = json.loads(sb.read(sb.paths.certstore).decode("utf-8"))
        tp = core.cert_thumbprint(sb.crack("ca.crt"))
        check(store["user"]["thumbprints"].get(tp) is True and store["machine"]["thumbprints"].get(tp) is True,
              "repair re-trusts both stores")
        ht = sb.read(sb.hosts).decode("utf-8")
        check(setup.hosts_check_text(ht)["ok"] and "api.potassium.pro" not in ht, "hosts single line after repair")
        check(ht.count("auth-3430394859384.potassium.pro") == 1, "one auth line after repair")
        check(setup.server_status(sb.paths)["running"], "server running after repair")
        check(setup.heartbeat_state(sb.paths)["ok"], "heartbeat fresh after repair")
        check(setup.user_bin_info(sb.paths.userbin)["ok"], "user.bin ok after repair")
        check(sb.read(os.path.join(sb.paths.backups, "user.bin.orig")) == sb.real_user,
              "user.bin.orig still the real one")
        legacy = (
            "127.0.0.1 localhost\n"
            "# POTASSIUM-CRACK start\n"
            "127.0.0.1 api.potassium.pro\n"
            "127.0.0.1 files.potassium.pro\n"
            "127.0.0.1 auth-3430394859384.potassium.pro\n"
            "127.0.0.1 chat.potassium.pro\n"
            "127.0.0.1 telemetry.potassium.pro\n"
            "# POTASSIUM-CRACK end\n"
        )
        sb.write(sb.hosts, legacy)
        check(not setup.hosts_check(sb.hosts)["ok"], "old 5-line block detected")
        llines = []
        with NoSystemCalls():
            res2 = setup.run_repair(sandbox=sb.root, pot_dir=sb.pot, logf=llines.append)
        ltext = "\n".join(llines)
        check(res2["ok"], "repair old hosts block ok: " + ltext)
        check(okline("hosts") + "added 127.0.0.1 auth-3430394859384.potassium.pro" in ltext, "old hosts block rewritten")
        ht2 = sb.read(sb.hosts).decode("utf-8")
        check(setup.hosts_check_text(ht2)["ok"], "hosts single line after legacy repair")
        for h in ("api.potassium.pro", "files.potassium.pro", "chat.potassium.pro", "telemetry.potassium.pro"):
            check(h not in ht2, "legacy host removed after repair: " + h)
    finally:
        sb.close()


def test_installer_repair_version_guard():
    sb = Sandbox()
    try:
        with NoSystemCalls():
            r1 = setup.run_install(sandbox=sb.root, pot_dir=sb.pot, logf=lambda m: None)
        check(r1["ok"], "install ok")
        marker = b"# newer crack core - must stay\n"
        sb.write(sb.crack("potassium_core.py"), marker)
        sb.write(sb.crack("crack_version.json"), json.dumps({"version": "9.9.9", "ts": time.time()}))
        os.remove(sb.paths.userbin)
        os.remove(sb.paths.userbin_bak)
        sb.write(sb.hosts, "127.0.0.1 localhost\n")
        check(setup.newer_installed(sb.paths.crack) == "9.9.9", "newer_installed finds 9.9.9")
        lines = []
        with NoSystemCalls():
            res = setup.run_repair(sandbox=sb.root, pot_dir=sb.pot, logf=lines.append)
        text = "\n".join(lines)
        check(res["ok"], "repair with newer installed ok: " + text)
        check(sb.read(sb.crack("potassium_core.py")) == marker, "repair keeps newer potassium_core.py")
        check("kept newer installed crack v9.9.9" in text, "repair log mentions newer crack")
        check("newer" in text and "9.9.9" in text, "repair log names newer version")
        check(okline("runtime") + "kept newer installed crack v9.9.9" in text, "runtime step kept newer")
        check(setup.hosts_check(sb.hosts)["ok"], "hosts fixed while keeping newer runtime")
        check(setup.user_bin_info(sb.paths.userbin)["ok"], "user.bin fixed while keeping newer runtime")
    finally:
        sb.close()


def test_repair_cli():
    sb = Sandbox()
    try:
        installer = os.path.join(INSTALLER_DIR, "PotassiumSetup.py")
        r0 = _run_cli(installer, ["--silent", "--test", sb.root])
        check(r0.returncode == 0, "install before repair cli ok: " + (r0.stderr or "")[:300])
        sb.write(sb.hosts, "127.0.0.1 localhost\n")
        os.remove(sb.paths.userbin)
        os.remove(sb.paths.userbin_bak)
        os.remove(sb.crack("wss_auth.py"))
        os.remove(sb.paths.watch_file)
        os.remove(sb.paths.agent_file)
        os.remove(sb.paths.watcher_state)
        sb.write(sb.paths.pid_file, json.dumps({"pid": 999999, "version": core.CRACK_VERSION, "port": 443}))
        r = _run_cli(installer, ["--silent", "--repair", "--test", sb.root])
        check(r.returncode == 0, "installer --silent --repair rc 0: " + (r.stderr or "")[:400])
        check(okline("hosts") in r.stdout and okline("user.bin") in r.stdout and "Result: OK" in r.stdout,
              "repair stdout: " + r.stdout[-500:])
        log = sb.read(sb.paths.setup_log).decode("utf-8")
        check("=== PotassiumSetup" in log and "repair" in log, "repair logged to setup.log")
        check(okline("runtime") + "copied 1 file to Crack" in log, "repair log runtime copied")
        check(okline("watcher") + "heartbeat ok" in log, "repair log watcher ok")
        check("Result: OK" in log, "repair log result OK")
        check(setup.hosts_check(sb.hosts)["ok"], "hosts ok after cli repair")
        check(setup.user_bin_info(sb.paths.userbin)["ok"], "user.bin ok after cli repair")
        check(setup.server_status(sb.paths)["running"], "server ok after cli repair")
        r2 = _run_cli(installer, ["--repair", "--test", sb.root])
        check(r2.returncode == 0 and "Result: OK" in r2.stdout, "installer --repair --test headless")
        check(setup.parse_args(["--repair"])["repair"] is True, "parse --repair")
        check(setup.parse_args(["--silent", "--repair"])["repair"] is True, "parse --silent --repair")
        check(setup.parse_args([])["repair"] is False, "parse default no repair")
        with open(installer, encoding="utf-8") as f:
            src = f.read()
        check('text="Install"' in src and 'text="Repair"' in src, "GUI has Install and Repair buttons")
        check("--repair" in src, "usage mentions --repair")
    finally:
        sb.close()


def test_version_guard():
    sb = Sandbox()
    try:
        with NoSystemCalls():
            r1 = setup.run_install(sandbox=sb.root, pot_dir=sb.pot, logf=lambda m: None)
        check(r1["ok"], "install ok")
        check(fixmod.newer_installed(sb.paths.crack) == "", "not newer on fresh install")
        marker = b"# newer crack core - must stay\n"
        sb.write(sb.crack("potassium_core.py"), marker)
        sb.write(sb.crack("crack_version.json"), json.dumps({"version": "9.9.9", "ts": time.time()}))
        check(fixmod.newer_installed(sb.paths.crack) == "9.9.9", "newer_installed finds 9.9.9")
        flines = []
        with NoSystemCalls():
            res = fixmod.run_fix(sandbox=sb.root, pot_dir=sb.pot, logf=flines.append)
        text = "\n".join(flines)
        check(res["ok"], "fix with newer installed ok: " + text)
        check(sb.read(sb.crack("potassium_core.py")) == marker, "fix keeps newer potassium_core.py")
        check("kept newer installed crack v9.9.9" in text, "fix log mentions newer crack")
        check("newer" in text and "9.9.9" in text, "fix log names the newer version")
        ilines = []
        with NoSystemCalls():
            res2 = setup.run_install(sandbox=sb.root, pot_dir=sb.pot, logf=ilines.append)
        itext = "\n".join(ilines)
        check(res2["ok"], "installer with newer installed ok: " + itext)
        check(sb.read(sb.crack("potassium_core.py")) == marker, "installer keeps newer potassium_core.py")
        check("kept newer installed crack v9.9.9" in itext, "installer log mentions newer crack")
        sb.write(sb.crack("crack_version.json"), json.dumps({"version": core.CRACK_VERSION}))
        check(fixmod.newer_installed(sb.paths.crack) == "", "same version is not newer")
    finally:
        sb.close()


def test_cli_silent_logs():
    sb = Sandbox()
    try:
        installer = os.path.join(INSTALLER_DIR, "PotassiumSetup.py")
        fixer = os.path.join(FIX_DIR, "Arreglar-Potassium.py")
        r = _run_cli(installer, ["--silent", "--test", sb.root])
        check(r.returncode == 0, "installer --silent rc 0: " + (r.stderr or "")[:400])
        check(okline("hosts") in r.stdout and "Result: OK" in r.stdout, "installer --silent stdout: " + r.stdout[-500:])
        logp = sb.paths.setup_log
        check(os.path.isfile(logp), "setup.log written")
        log = sb.read(logp).decode("utf-8")
        for name in ("find", "files", "backup", "runtime", "webview2", "user.bin", "hosts", "ca", "server",
                     "task", "watcher", "panel"):
            check(okline(name) in log, "setup.log has OK line: " + name)
        check("Result: OK (12/12 steps)" in log, "setup.log has result line")
        r2 = _run_cli(installer, ["--test", sb.root])
        check(r2.returncode == 0 and "Result: OK" in r2.stdout, "installer --test headless: " + (r2.stderr or "")[:300])
        r3 = _run_cli(fixer, ["--silent", "--test", sb.root])
        check(r3.returncode == 0, "fix --silent rc 0: " + (r3.stderr or "")[:400])
        flogp = sb.paths.fix_log
        check(os.path.isfile(flogp), "fix.log written")
        flog = sb.read(flogp).decode("utf-8")
        for name in ("runtime", "hosts", "ca", "user.bin", "server", "watcher", "files", "hashes", "heartbeat", "agent"):
            check(okline(name) in flog, "fix.log has OK line: " + name)
        check("Result: OK" in flog, "fix.log has result line")
        check(okline("hosts") in r3.stdout and "Result: OK" in r3.stdout, "fix stdout lines")
        r4 = _run_cli(fixer, ["--silent", "--test", sb.root, "--close"])
        check(r4.returncode == 0 and "would close Potassium.exe (sandbox)" in r4.stdout, "fix --close sandbox")
    finally:
        sb.close()


def test_authsrv_flat_layout():
    with tempfile.TemporaryDirectory(prefix="pot_flat_") as td:
        for name in ("authsrv.py", "potassium_core.py", "api_server.py", "wss_auth.py", "static_key.json",
                     "ca.crt", "server.crt", "server.key", "certs.py"):
            src = setup._find_file(name)
            check(src is not None, "source found: " + name)
            shutil.copyfile(src, os.path.join(td, name))
        r = subprocess.run([sys.executable, os.path.join(td, "authsrv.py"), "--check"],
                           capture_output=True, text=True, timeout=120, creationflags=core.NO_WINDOW, close_fds=True)
        check(r.returncode == 0, "authsrv --check flat rc 0: " + (r.stderr or "")[:300])
        j = json.loads(r.stdout)
        flat = os.path.normcase(os.path.abspath(td))
        for key in ("api", "wss"):
            check(j.get(key) and os.path.normcase(os.path.dirname(j[key])) == flat,
                  "flat %s: %s" % (key, j.get(key)))
        for key in ("static_key", "cert", "key"):
            check(j.get(key) and os.path.normcase(os.path.dirname(j[key])) == flat,
                  "flat %s: %s" % (key, j.get(key)))
            check(os.path.isfile(j[key]), "flat %s exists" % key)


def test_fix_from_empty_sandbox():
    td = tempfile.TemporaryDirectory(prefix="pot_inst_empty_")
    try:
        lines = []
        with NoSystemCalls():
            res = fixmod.run_fix(sandbox=td.name, logf=lines.append)
        text = "\n".join(lines)
        check(res["ok"], "fix from empty sandbox ok: " + text)
        paths = setup.Paths(sandbox=td.name)
        check(os.path.isfile(paths.userbin), "user.bin written in empty sandbox")
        check(setup.hosts_check(paths.hosts)["ok"], "hosts written in empty sandbox")
        check(setup.server_status(paths)["running"], "server started in empty sandbox")
        check(setup.heartbeat_state(paths)["ok"], "heartbeat written in empty sandbox")
        check(okline("agent") + "ok: all good" in text, "diagnose agent OK in empty sandbox")
        check("Result: OK" in text, "result OK in empty sandbox")
    finally:
        td.cleanup()


def test_panel_policy_sandbox():
    sb = Sandbox()
    try:
        plines = []
        with NoSystemCalls():
            res = setup.run_install(sandbox=sb.root, pot_dir=sb.pot, logf=plines.append)
        check(res["ok"], "install ok")
        pol_file = os.path.join(sb.root, "webview2-policy.json")
        pol = json.loads(sb.read(pol_file).decode("utf-8"))
        check(pol.get("Potassium.exe") == "--remote-debugging-port=9333 --remote-allow-origins=*",
              "sandbox webview2 policy set")
        check("UserDataFolder" not in json.dumps(pol), "no UserDataFolder policy")
        bak = json.loads(sb.read(os.path.join(sb.paths.config, "potassium-webview2-policy.json")).decode("utf-8"))
        check("previous" in bak and bak["previous"] is None, "policy previous saved")
        tok_file = os.path.join(sb.paths.config, "potassium-panel-token")
        check(os.path.isfile(tok_file), "panel token stored")
        tok = sb.read(tok_file).decode("utf-8").strip()
        check(len(tok) >= 16, "panel token length")
        pb = json.loads(sb.read(os.path.join(sb.root, "panel-bridge.json")).decode("utf-8"))
        check(pb.get("started") and pb.get("token") and "potassium-panel-token" in pb.get("token_file", ""),
              "panel bridge sandbox start recorded")
        check(pb.get("script", "").endswith("panel_bridge.py") and pb.get("config_dir") == sb.paths.config,
              "panel bridge args recorded")
        logtxt = "\n".join(plines)
        check(tok not in logtxt, "token not in install log")
        with NoSystemCalls():
            r = setup.set_webview2_policy(sb.paths, False)
        check(r["ok"], "policy remove ok")
        pol2 = json.loads(sb.read(pol_file).decode("utf-8"))
        check("Potassium.exe" not in pol2, "sandbox policy removed")
        sb2 = Sandbox()
        try:
            sb2.write(os.path.join(sb2.root, "webview2-policy.json"),
                      json.dumps({"Potassium.exe": "old-args"}))
            with NoSystemCalls():
                r2 = setup.run_install(sandbox=sb2.root, pot_dir=sb2.pot, logf=lambda m: None)
            check(r2["ok"], "second install ok")
            bak2 = json.loads(sb2.read(os.path.join(sb2.paths.config, "potassium-webview2-policy.json")).decode("utf-8"))
            check(bak2.get("previous") == "old-args", "previous policy value saved")
            pol3 = json.loads(sb2.read(os.path.join(sb2.root, "webview2-policy.json")).decode("utf-8"))
            check(pol3.get("Potassium.exe") == "--remote-debugging-port=9333 --remote-allow-origins=*",
                  "policy set over old value")
            with NoSystemCalls():
                r3 = setup.set_webview2_policy(sb2.paths, False)
            check(r3["ok"], "policy restore ok")
            pol4 = json.loads(sb2.read(os.path.join(sb2.root, "webview2-policy.json")).decode("utf-8"))
            check(pol4.get("Potassium.exe") == "old-args", "previous policy value restored")
        finally:
            sb2.close()
        os.remove(sb.crack("panel_bridge.py"))
        with NoSystemCalls():
            r4 = setup.start_panel_bridge(sb.paths)
        check(not r4["ok"] and "not found" in r4["detail"], "missing panel bridge reported")
        xml = setup._task_xml("PotassiumAutoPatch", "cmd", "args", "DOMAIN\\user")
        check("<RunLevel>HighestAvailable</RunLevel>" in xml, "installer task xml elevated")
        check("<RunLevel>HighestAvailable</RunLevel>" in core.task_xml("PotassiumAutoPatch", "cmd", "args", "DOMAIN\\user"),
              "core task xml elevated")
    finally:
        sb.close()


def test_installer_auth_state():
    sb = Sandbox()
    try:
        vpath = core.auth_verified_path(sb.paths.config)
        with NoSystemCalls():
            r1 = setup.run_install(sandbox=sb.root, pot_dir=sb.pot, logf=lambda m: None)
        check(r1["ok"], "fresh install ok")
        check(not os.path.exists(vpath), "fresh install leaves auth_verified missing")
        check(not core.auth_verified_state(sb.pot, sb.paths.config)["ok"], "fresh install not verified")
        core.set_auth_verified(sb.pot, sb.paths.config, by="test")
        check(core.auth_verified_state(sb.pot, sb.paths.config)["ok"], "verified before repair")
        lines = []
        with NoSystemCalls():
            r2 = setup.run_repair(sandbox=sb.root, pot_dir=sb.pot, logf=lines.append)
        check(r2["ok"], "repair ok: " + "\n".join(lines))
        st = core.auth_verified_state(sb.pot, sb.paths.config)
        check(st["ok"] and st.get("by") == "test", "repair keeps verified when dll sha matches: " + str(st))
        check("auth verified kept" in "\n".join(lines), "repair logs auth kept")
        sb.write(core.rel_path(sb.pot, "bin/Potassium.dll"), b"new dll after update")
        lines2 = []
        with NoSystemCalls():
            r3 = setup.run_repair(sandbox=sb.root, pot_dir=sb.pot, logf=lines2.append)
        check(r3["ok"], "repair after dll change ok: " + "\n".join(lines2))
        st2 = core.auth_verified_state(sb.pot, sb.paths.config)
        check(not st2["ok"] and "changed" in st2["reason"], "repair clears verified after dll change: " + str(st2))
        check("auth verified cleared" in "\n".join(lines2), "repair logs auth cleared")
        core.set_auth_verified(sb.pot, sb.paths.config, by="test")
        check(core.auth_verified_state(sb.pot, sb.paths.config)["ok"], "re-verified")
        lines3 = []
        with NoSystemCalls():
            r4 = setup.run_install(sandbox=sb.root, pot_dir=sb.pot, logf=lines3.append)
        check(r4["ok"], "reinstall ok: " + "\n".join(lines3))
        st3 = core.auth_verified_state(sb.pot, sb.paths.config)
        check(not st3["ok"] and "hidden test" in st3["reason"], "fresh install does not keep verified: " + str(st3))
        with open(vpath, encoding="utf-8") as f:
            raw = json.load(f)
        check(raw["ok"] is False and raw["by"] == "installer", "installer wrote ok=false")
        os.remove(vpath)
        r5 = setup.keep_auth_state(sb.paths, sb.pot, repair=False)
        check(r5["ok"] and not os.path.exists(vpath), "keep_auth_state fresh leaves missing")
    finally:
        sb.close()


def test_certstore_both_stores():
    sb = Sandbox()
    try:
        with NoSystemCalls():
            r1 = setup.run_install(sandbox=sb.root, pot_dir=sb.pot, logf=lambda m: None)
        check(r1["ok"], "install ok")
        cert = sb.crack("ca.crt")
        tp = core.cert_thumbprint(cert)
        store = json.loads(sb.read(sb.paths.certstore).decode("utf-8"))
        store["machine"]["thumbprints"].pop(tp, None)
        sb.write(sb.paths.certstore, json.dumps(store))
        st = setup.cert_store_state(sb.paths, cert)
        check(st["user"] and not st["machine"] and not st["ok"], "machine missing -> not trusted")
        check(not setup.cert_trusted(sb.paths, cert)[0], "cert_trusted false when machine missing")
        diag = setup.diagnose(sb.paths, sb.pot)
        dca = diag["by_name"]["ca"]
        check(not dca["ok"] and "CurrentUser Root only" in dca["detail"]
              and "CA not trusted in LocalMachine Root (run Repair as admin)" in dca["detail"],
              "diagnose shows machine missing hint: " + dca["detail"])
        lines = []
        with NoSystemCalls():
            res = setup.run_repair(sandbox=sb.root, pot_dir=sb.pot, logf=lines.append)
        text = "\n".join(lines)
        check(res["ok"], "repair ok: " + text)
        check(okline("ca") + "trusted in CurrentUser + LocalMachine Root" in text, "repair re-trusts both")
        store2 = json.loads(sb.read(sb.paths.certstore).decode("utf-8"))
        check(store2["user"]["thumbprints"].get(tp) is True and store2["machine"]["thumbprints"].get(tp) is True,
              "both stores trusted after repair")
        diag2 = setup.diagnose(sb.paths, sb.pot)
        check(diag2["by_name"]["ca"]["ok"], "diagnose ca ok after repair")
        rlines = []
        with NoSystemCalls():
            rm = setup.remove_ca(sb.paths, rlines.append)
        check(rm["ok"] and not rm["user"] and not rm["machine"], "remove_ca removes both")
        store3 = json.loads(sb.read(sb.paths.certstore).decode("utf-8"))
        check(tp not in store3["user"]["thumbprints"] and tp not in store3["machine"]["thumbprints"],
              "both stores cleared")
        check(not setup.cert_trusted(sb.paths, cert)[0], "cert_trusted false after remove")
    finally:
        sb.close()


def test_cert_non_admin_machine():
    sb = Sandbox()
    try:
        with NoSystemCalls():
            r1 = setup.run_install(sandbox=sb.root, pot_dir=sb.pot, logf=lambda m: None)
        check(r1["ok"], "install ok")
        cert = sb.crack("ca.crt")
        tp = core.cert_thumbprint(cert)
        sb.write(sb.paths.certstore, json.dumps({"user": {"thumbprints": {}},
                                                  "machine": {"thumbprints": {}},
                                                  "deny": ["machine"]}))
        lines = []
        with NoSystemCalls():
            res = setup.run_repair(sandbox=sb.root, pot_dir=sb.pot, logf=lines.append)
        text = "\n".join(lines)
        check("machine Root: not admin" in text, "repair logs machine Root: not admin")
        check(not res["ok"], "repair marks failure when machine Root missing")
        check(any(s["name"] == "ca" and not s["ok"] and "machine Root: not admin" in s["detail"]
                  for s in res["steps"]), "ca step marked failed with not-admin detail")
        store = json.loads(sb.read(sb.paths.certstore).decode("utf-8"))
        check(store["user"]["thumbprints"].get(tp) is True, "user Root still trusted without admin")
        check(tp not in store["machine"]["thumbprints"], "machine Root not trusted without admin")
        dca = res["diagnose"]["by_name"]["ca"]
        check(not dca["ok"] and "CA not trusted in LocalMachine Root (run Repair as admin)" in dca["detail"],
              "diagnose hint for missing machine Root: " + dca["detail"])
        sb.write(sb.paths.certstore, json.dumps({"user": {"thumbprints": {}},
                                                  "machine": {"thumbprints": {}},
                                                  "fail": {"machine": "boom"}}))
        glines = []
        with NoSystemCalls():
            r = setup.trust_ca(sb.paths, glines.append)
        check(not r["ok"] and r["user"] and not r["machine"], "generic machine failure handled")
        check(any(l == "machine Root: failed (boom)" for l in glines), "machine Root: failed log: " + str(glines))
        check("machine Root: failed (boom)" in r["detail"], "detail names machine failure: " + r["detail"])
        store = json.loads(sb.read(sb.paths.certstore).decode("utf-8"))
        store["user"]["thumbprints"][tp] = True
        store["machine"]["thumbprints"][tp] = True
        store.pop("fail", None)
        store["deny"] = ["machine"]
        sb.write(sb.paths.certstore, json.dumps(store))
        rlines = []
        with NoSystemCalls():
            rm = setup.remove_ca(sb.paths, rlines.append)
        check(rm["ok"] and not rm["user"] and rm["machine"], "remove_ca graceful when machine not admin")
        check("still in LocalMachine Root (run as admin)" in rm["detail"],
              "remove detail reports machine left: " + rm["detail"])
        check(any(l == "machine Root: not admin" for l in rlines), "remove logs machine Root: not admin")
    finally:
        sb.close()


TESTS = [
    ("hosts_text_single", test_hosts_text_single),
    ("fresh_install", test_fresh_install),
    ("rerun_idempotent", test_rerun_idempotent),
    ("panel_policy_sandbox", test_panel_policy_sandbox),
    ("installer_auth_state", test_installer_auth_state),
    ("fix_repairs_sandbox", test_fix_repairs_broken_sandbox),
    ("repair_broken_sandbox", test_installer_repair_broken_sandbox),
    ("repair_version_guard", test_installer_repair_version_guard),
    ("repair_cli", test_repair_cli),
    ("version_guard", test_version_guard),
    ("fix_empty_sandbox", test_fix_from_empty_sandbox),
    ("cli_silent_logs", test_cli_silent_logs),
    ("authsrv_flat_layout", test_authsrv_flat_layout),
    ("certstore_both_stores", test_certstore_both_stores),
    ("cert_non_admin_machine", test_cert_non_admin_machine),
]


def _real_state():
    paths = []
    real_hosts = setup.REAL_HOSTS_FILE
    if os.path.isfile(real_hosts):
        paths.append(real_hosts)
    appdata = os.environ.get("APPDATA") or ""
    for name in ("user.bin", "user.bin.bak"):
        p = os.path.join(appdata, "com.pot.potassium-tauri", name)
        if os.path.isfile(p):
            paths.append(p)
    return {p: core.sha256_file(p) for p in paths}


def main():
    before = _real_state()
    failed = 0
    for name, fn in TESTS:
        t0 = time.time()
        try:
            fn()
            print("ok   %-20s %.2fs" % (name, time.time() - t0), flush=True)
        except Exception:
            failed += 1
            print("FAIL %s" % name, flush=True)
            traceback.print_exc()
    after = _real_state()
    try:
        check(before == after, "real hosts file and real user.bin were not changed")
    except Exception:
        failed += 1
        print("FAIL real_state_untouched", flush=True)
        traceback.print_exc()
    if failed:
        print("FAILED: %d test(s), %d checks passed" % (failed, CHECKS))
        return 1
    print("INSTALLER OK (%d checks)" % CHECKS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
