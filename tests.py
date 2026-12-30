#!/usr/bin/env python3
"""Potassium crack tests.

Uses temp folders and fake certificate/server stores. Never touches the real
hosts file, the real certificate store, a running Potassium or port 443.
Run: python tests.py  ->  ends with REPO OK
"""
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import potassium_core as core
import potassium_autopatch as ap

CHECKS = 0


def check(cond, msg):
    global CHECKS
    if not cond:
        raise AssertionError(msg)
    CHECKS += 1


def test_hosts_text():
    base = "# hosts file\n127.0.0.1 localhost\n::1 localhost\n10.0.0.5 other.local\n"
    out, changed = core.hosts_apply_text(base, True)
    check(changed, "hosts add changed")
    st = core.hosts_check_text(out)
    check(st["ok"], "hosts block ok after add")
    check(st["present"], "hosts block present")
    check(all(h in out for h in core.HOSTNAMES), "all hostnames in hosts text")
    check(out.count(core.HOSTS_START) == 1 and out.count(core.HOSTS_END) == 1, "one start/end marker")
    for h in core.HOSTNAMES:
        check(("127.0.0.1 %s" % h) in out, "mapped " + h)
    check("127.0.0.1 localhost" in out and "10.0.0.5 other.local" in out, "other lines kept")
    out2, changed2 = core.hosts_apply_text(out, True)
    check(not changed2 and out2 == out, "add is idempotent")
    off, changed3 = core.hosts_apply_text(out, False)
    check(changed3, "hosts remove changed")
    check(core.HOSTS_MARK not in off and core.HOSTS_START not in off and core.HOSTS_END not in off, "block removed")
    check("127.0.0.1 localhost" in off and "10.0.0.5 other.local" in off, "other lines kept after remove")
    off2, changed4 = core.hosts_apply_text(off, False)
    check(not changed4 and off2 == off, "remove is idempotent")
    stale = base + "127.0.0.9 auth-3430394859384.potassium.pro\n"
    st2 = core.hosts_check_text(stale)
    check(not st2["ok"] and any(s["host"] == "auth-3430394859384.potassium.pro" for s in st2["stale"]), "stale detected")
    fixed, ch = core.hosts_apply_text(stale, True)
    check(ch, "stale fixed changed")
    check(core.hosts_check_text(fixed)["ok"], "stale fixed ok")
    check("127.0.0.9" not in fixed, "stale line removed")
    legacy = base + "# POTASSIUM-CRACK\n127.0.0.1 api.potassium.pro\n127.0.0.1 files.potassium.pro\n"
    clean, ch = core.hosts_apply_text(legacy, False)
    check(ch and "POTASSIUM-CRACK" not in clean and "api.potassium.pro" not in clean, "legacy block removed")
    wrong = base + core.HOSTS_START + "\n127.0.0.2 auth-3430394859384.potassium.pro\n" + core.HOSTS_END + "\n"
    check(not core.hosts_check_text(wrong)["ok"], "wrong ip in block not ok")
    check(core.hosts_check_text(core.hosts_apply_text(wrong, True)[0])["ok"], "wrong ip rewritten ok")
    mixed = base + "127.0.0.1 auth-3430394859384.potassium.pro\n10.1.2.3 auth-3430394859384.potassium.pro\n"
    check(bool(core.hosts_check_text(mixed)["stale"]), "mixed mapping is stale")
    check(core.hosts_check_text(core.hosts_apply_text(mixed, True)[0])["ok"], "mixed mapping fixed")


def test_hosts_file():
    with tempfile.TemporaryDirectory(prefix="pot_test_hosts_") as td:
        hp = os.path.join(td, "hosts")
        bdir = os.path.join(td, "Backups")
        original = "127.0.0.1 localhost\n# my line\n"
        with open(hp, "w", encoding="utf-8") as f:
            f.write(original)
        r = core.hosts_block(True, path=hp, backup_dir=bdir, flush=False)
        check(r["ok"] and r["changed"], "hosts_block add ok")
        check(core.hosts_check(hp)["ok"], "hosts_check ok")
        with open(os.path.join(bdir, "hosts.orig"), encoding="utf-8") as f:
            check(f.read() == original, "hosts.orig backed up")
        r2 = core.hosts_block(True, path=hp, backup_dir=bdir, flush=False)
        check(r2["ok"] and not r2["changed"], "hosts_block add idempotent")
        with open(hp, encoding="utf-8") as f:
            check(f.read().count(core.HOSTS_START) == 1, "one block in file")
        r3 = core.hosts_block(False, path=hp, backup_dir=bdir, flush=False)
        check(r3["ok"] and r3["changed"], "hosts_block remove ok")
        with open(hp, encoding="utf-8") as f:
            txt = f.read()
        check("127.0.0.1 localhost" in txt and "# my line" in txt, "original lines kept")
        check("potassium.pro" not in txt, "no potassium names left")
        with open(os.path.join(bdir, "hosts.orig"), encoding="utf-8") as f:
            check(f.read() == original, "hosts.orig not overwritten")
        r4 = core.hosts_block(False, path=hp, backup_dir=bdir, flush=False)
        check(r4["ok"] and not r4["changed"], "hosts_block remove idempotent")
        missing = core.hosts_check(os.path.join(td, "nope"))
        check(not missing["ok"] and missing["error"], "missing hosts file reports error")


def test_hashes_verify():
    check(core.sha256(b"abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", "sha256 abc")
    with tempfile.TemporaryDirectory(prefix="pot_test_verify_") as td:
        pot = os.path.join(td, "PotassiumDir")
        os.makedirs(os.path.join(pot, "bin"))
        contents = {}
        for rel in core.REQUIRED_FILES:
            data = ("fake " + rel).encode()
            with open(core.rel_path(pot, rel), "wb") as f:
                f.write(data)
            contents[rel] = core.sha256(data)
        hpath = os.path.join(td, "hashes.json")
        with open(hpath, "w", encoding="utf-8") as f:
            json.dump({"files": {rel: {"sha256": h, "size": 0} for rel, h in contents.items()},
                       "Potassium.dll": contents["bin/Potassium.dll"]}, f)
        exp = core.load_expected_hashes(hpath)
        check(set(exp.keys()) == set(core.REQUIRED_FILES), "expected hashes loaded")
        check(exp["Potassium.exe"]["sha256"] == contents["Potassium.exe"], "root exe hash")
        check(exp["bin/Potassium.dll"]["sha256"] == contents["bin/Potassium.dll"], "bin dll hash")
        check(core.load_expected_hashes(os.path.join(td, "missing.json")) == {}, "missing hashes file -> empty")
        h2 = os.path.join(td, "h2.json")
        with open(h2, "w", encoding="utf-8") as f:
            json.dump({"Potassium.dll": contents["bin/Potassium.dll"], "Potassium.exe": contents["bin/Potassium.exe"]}, f)
        exp2 = core.load_expected_hashes(h2)
        check("bin/Potassium.dll" in exp2 and "bin/Potassium.exe" in exp2 and "Potassium.exe" not in exp2,
              "top-level fallback only maps bin files")
        der = b"\x30\x82" + bytes(range(32))
        pem = "-----BEGIN CERTIFICATE-----\n" + base64.b64encode(der).decode() + "\n-----END CERTIFICATE-----\n"
        certp = os.path.join(td, "ca.crt")
        with open(certp, "w", encoding="utf-8") as f:
            f.write(pem)
        check(core.cert_thumbprint(certp) == hashlib.sha1(der).hexdigest().upper(), "cert thumbprint")
        hp = os.path.join(td, "hosts")
        with open(hp, "w", encoding="utf-8") as f:
            f.write("127.0.0.1 localhost\n" + core.hosts_apply_text("", True)[0])
        saved = (core.HASHES_FILE, core.POT_DIR, core.HOSTS_FILE, core.BACKUP_DIR,
                 core.ca_trusted, core.server_status, core.file_version)
        try:
            core.HASHES_FILE = hpath
            core.POT_DIR = pot
            core.HOSTS_FILE = hp
            core.BACKUP_DIR = os.path.join(td, "Backups")
            core.ca_trusted = lambda cert_path=None: {"ok": True, "machine": True, "user": True,
                                                      "thumbprint": "T" * 40, "cert": certp, "detail": "trusted"}
            core.server_status = lambda **kw: {"running": True, "pid": 4321, "version": core.CRACK_VERSION, "port": 443,
                                               "pid_alive": True, "listening": True,
                                               "pid_file": kw.get("pid_file") or core.PID_FILE, "ts": time.time()}
            core.file_version = lambda path: "1.8.1.0" if path.endswith("Potassium.exe") and os.path.basename(os.path.dirname(path)) != "bin" else None
            rep = core.verify()
            check(rep["ok"] and rep["patched"], "verify all ok")
            check(rep["checks"] == {"files": True, "hashes": True, "hosts": True, "ca": True, "server": True}, "all checks true")
            check(rep["app_version"] == "1.8.1.0" and rep["gui_name"] == "PotassiumDir", "version info in report")
            check(core.is_patched(rep), "is_patched(report) true")
            check(core.is_patched({"checks": rep["checks"]}), "is_patched(state) true")
            check(not core.is_patched({"checks": dict(rep["checks"], server=False)}), "is_patched false when server down")
            check(not core.is_patched(None) and not core.is_patched({}), "is_patched false for junk")
            backups = core.backup_files(pot_dir=pot, backup_dir=core.BACKUP_DIR)
            check("bin/Potassium.dll" in backups and "bin/Decompiler.exe" in backups, "backup_files copied")
            check(os.path.isfile(core.backup_path("bin/Decompiler.exe", core.BACKUP_DIR)), "backup file exists")
            with open(core.rel_path(pot, "bin/Decompiler.exe"), "wb") as f:
                f.write(b"changed")
            rep2 = core.verify()
            check(not rep2["checks"]["hashes"] and rep2["hash_bad"] == ["bin/Decompiler.exe"], "hash mismatch found")
            check(not rep2["patched"] and not core.is_patched(rep2), "not patched on hash mismatch")
            os.remove(core.rel_path(pot, "bin/Potassium.dll"))
            rep3 = core.verify()
            check(not rep3["checks"]["files"] and rep3["missing"] == ["bin/Potassium.dll"], "missing file found")
            check(not rep3["checks"]["hashes"], "missing file fails hashes too")
            restored = core.restore_files(pot_dir=pot, backup_dir=core.BACKUP_DIR)
            check(restored == ["bin/Potassium.dll"], "restore_files restored missing file only")
            rep4 = core.verify()
            check(rep4["checks"]["files"] and not rep4["checks"]["hashes"], "files ok, decompiler still changed")
            restored2 = core.restore_files(pot_dir=pot, backup_dir=core.BACKUP_DIR, only_missing=False)
            check(restored2 == ["bin/Decompiler.exe"], "restore_files only_missing=False fixed changed file")
            rep5 = core.verify()
            check(rep5["patched"], "patched again after restore")
            with open(core.backup_path("Potassium.exe", core.BACKUP_DIR), "rb") as f:
                before = f.read()
            with open(core.rel_path(pot, "Potassium.exe"), "wb") as f:
                f.write(b"newer")
            core.backup_files(pot_dir=pot, backup_dir=core.BACKUP_DIR)
            with open(core.backup_path("Potassium.exe", core.BACKUP_DIR), "rb") as f:
                after = f.read()
            check(before == after, "backup_files keeps the first copy")
            check(os.path.isfile(os.path.join(core.BACKUP_DIR, "manifest.json")), "backup manifest written")
        finally:
            (core.HASHES_FILE, core.POT_DIR, core.HOSTS_FILE, core.BACKUP_DIR,
             core.ca_trusted, core.server_status, core.file_version) = saved


def test_agent_memory():
    with tempfile.TemporaryDirectory(prefix="pot_test_mem_") as td:
        saved = (ap.AGENT_MEMORY_FILE, ap.LOG)
        try:
            ap.AGENT_MEMORY_FILE = os.path.join(td, "agent_memory.json")
            ap.LOG = os.path.join(td, "autopatch.log")
            mem = ap._agent_mem_load()
            check(mem["cases"] == {} and mem["history"] == [], "fresh memory")
            cands = ["add_hosts", "rewrite_hosts"]
            check(ap._agent_pick(mem, "hosts_missing", cands) == cands, "fresh pick keeps order")
            now = 1000.0
            ap._agent_record(mem, "hosts_missing", "rewrite_hosts", True, "fixed it", cands, now)
            check(mem["cases"]["hosts_missing"]["fixes"]["rewrite_hosts"]["ok"] == 1, "ok recorded")
            check(mem["cases"]["hosts_missing"]["fixes"]["rewrite_hosts"]["streak"] == 0, "ok streak 0")
            check(mem["fixes"] == 1 and mem["seq"] == 1, "fix counter")
            check(ap._agent_pick(mem, "hosts_missing", cands)[0] == "rewrite_hosts", "best fix picked first")
            check(not ap._agent_can(mem, "hosts_missing", now + 10), "cooldown after ok")
            check(ap._agent_can(mem, "hosts_missing", now + 46), "cooldown over")
            now = 2000.0
            ap._agent_record(mem, "hosts_missing", "add_hosts", False, "nope", cands, now)
            check(mem["cases"]["hosts_missing"]["fixes"]["add_hosts"]["fail"] == 1, "fail recorded")
            check(mem["cases"]["hosts_missing"]["fixes"]["add_hosts"]["streak"] == 1, "fail streak 1")
            check("add_hosts" in ap._agent_pick(mem, "hosts_missing", cands), "streak 1 still allowed")
            now = 2200.0
            ap._agent_record(mem, "hosts_missing", "add_hosts", False, "nope again", cands, now)
            check(mem["cases"]["hosts_missing"]["fixes"]["add_hosts"]["streak"] == 2, "fail streak 2")
            check("add_hosts" not in ap._agent_pick(mem, "hosts_missing", cands), "streak 2 drops fix")
            ap._agent_record(mem, "hosts_missing", "add_hosts", True, "worked", cands, now + 100)
            check(mem["cases"]["hosts_missing"]["fixes"]["add_hosts"]["streak"] == 0, "ok resets streak")
            check("add_hosts" in ap._agent_pick(mem, "hosts_missing", cands), "reset fix allowed again")
            mem2 = {"seq": 0, "fixes": 0, "cases": {}, "history": []}
            t = 3000.0
            ap._agent_record(mem2, "ca_missing", "trust_ca", False, "fail", ["trust_ca"], t)
            check(ap._agent_state(mem2, "ca_missing", t + 1) == "warn", "one fail is warn")
            ap._agent_record(mem2, "ca_missing", "trust_ca", False, "fail", ["trust_ca"], t + 100)
            check(mem2["cases"]["ca_missing"].get("manual") is True, "all fixes failed twice -> manual")
            check(ap._agent_state(mem2, "ca_missing", t + 200) == "manual", "manual state")
            check(not ap._agent_can(mem2, "ca_missing", t + 200), "manual blocks")
            check(ap._agent_can(mem2, "ca_missing", t + 200 + 6 * 3600 + 1), "manual expires")
            check(mem2["cases"]["ca_missing"]["fixes"]["trust_ca"]["streak"] == 0, "manual reset clears streak")
            lr = ap._agent_learned(mem)
            check(lr["hosts_missing"]["best"] in ("add_hosts", "rewrite_hosts"), "learned best")
            check(lr["hosts_missing"]["fixes"]["add_hosts"]["ok"] == 1 and lr["hosts_missing"]["fixes"]["add_hosts"]["fail"] == 2,
                  "learned counts")
            mem3 = {"seq": 0, "fixes": 0, "cases": {}, "history": []}
            ap._agent_record(mem3, "x", "a", True, "ok", ["a", "b"], 10.0, ctx="ctx1")
            ap._agent_record(mem3, "x", "a", False, "no", ["a", "b"], 20.0, ctx="ctx2")
            ap._agent_record(mem3, "x", "a", False, "no", ["a", "b"], 30.0, ctx="ctx2")
            check(ap._agent_pick(mem3, "x", ["a", "b"], ctx="ctx2") == ["b"], "ctx streak drops fix")
            check("a" in ap._agent_pick(mem3, "x", ["a", "b"], ctx="ctx1"), "other ctx keeps fix")
            mem["history"] = [{"ts": i, "id": "x", "fix": "f", "ok": True, "detail": "d"} for i in range(60)]
            ap._agent_mem_save(mem)
            with open(ap.AGENT_MEMORY_FILE, encoding="utf-8") as f:
                check(len(json.load(f)["history"]) == 40, "history capped at 40")
            again = ap._agent_mem_load()
            check(again["cases"]["hosts_missing"]["fixes"]["add_hosts"]["fail"] == 2, "memory reload")
        finally:
            ap.AGENT_MEMORY_FILE, ap.LOG = saved


class FakeEnv:
    """Temp Potassium folder, hosts file, backups, cert and fake server/CA state."""

    def __init__(self):
        self.td = tempfile.TemporaryDirectory(prefix="pot_test_auto_")
        self.root = self.td.name
        self.pot = os.path.join(self.root, "PotassiumDir")
        os.makedirs(os.path.join(self.pot, "bin"))
        self.contents = {}
        for rel in core.REQUIRED_FILES:
            data = ("original " + rel).encode()
            with open(core.rel_path(self.pot, rel), "wb") as f:
                f.write(data)
            self.contents[rel] = core.sha256(data)
        self.hashes = os.path.join(self.root, "hashes.json")
        with open(self.hashes, "w", encoding="utf-8") as f:
            json.dump({"files": {rel: {"sha256": h, "size": 0} for rel, h in self.contents.items()}}, f)
        self.cfg = os.path.join(self.root, "Config")
        os.makedirs(self.cfg)
        self.backups = os.path.join(self.root, "Backups")
        self.hosts = os.path.join(self.root, "hosts")
        with open(self.hosts, "w", encoding="utf-8") as f:
            f.write("127.0.0.1 localhost\n")
        self.cert = os.path.join(self.root, "ca.crt")
        der = b"\x30\x82" + bytes(range(40))
        with open(self.cert, "w", encoding="utf-8") as f:
            f.write("-----BEGIN CERTIFICATE-----\n" + base64.b64encode(der).decode() + "\n-----END CERTIFICATE-----\n")
        self.work = os.path.join(self.root, "work")
        os.makedirs(self.work)
        self.ca_state = {"ok": False, "machine": False, "user": False}
        self.srv = {"running": False, "version": None, "pid": None}
        self.flushes = 0
        self.saved = {}
        self._patch()

    def _patch(self):
        attrs_core = ["POT_DIR", "HASHES_FILE", "HOSTS_FILE", "BACKUP_DIR", "CONFIG_DIR", "WATCH_FILE", "AGENT_FILE",
                      "CRACK_SETTINGS_FILE", "SETTINGS_FILE", "PID_FILE", "CA_CERT", "ca_cert_path", "ca_trusted",
                      "ca_trust", "server_status", "server_start", "server_stop", "file_version", "flush_dns"]
        for a in attrs_core:
            self.saved[("core", a)] = getattr(core, a)
        for a in ["WORK", "LOG", "STATE", "VERSION_FILE", "AGENT_MEMORY_FILE"]:
            self.saved[("ap", a)] = getattr(ap, a)
        core.POT_DIR = self.pot
        core.HASHES_FILE = self.hashes
        core.HOSTS_FILE = self.hosts
        core.BACKUP_DIR = self.backups
        core.CONFIG_DIR = self.cfg
        core.WATCH_FILE = os.path.join(self.cfg, "potassium-crack-watch.json")
        core.AGENT_FILE = os.path.join(self.cfg, "potassium-crack-agent.json")
        core.CRACK_SETTINGS_FILE = os.path.join(self.cfg, "potassium-crack-settings.json")
        core.SETTINGS_FILE = os.path.join(self.cfg, "settings.json")
        core.PID_FILE = os.path.join(self.cfg, "potassium-authsrv.pid")
        core.CA_CERT = self.cert
        core.ca_cert_path = lambda: self.cert
        core.file_version = lambda path: "1.8.1.0" if path.endswith("Potassium.exe") and os.path.basename(os.path.dirname(path)) != "bin" else None
        core.ca_trusted = self._ca_trusted
        core.ca_trust = self._ca_trust
        core.server_status = self._server_status
        core.server_start = self._server_start
        core.server_stop = self._server_stop
        core.flush_dns = self._flush_dns
        ap.WORK = self.work
        ap.LOG = os.path.join(self.work, "autopatch.log")
        ap.STATE = os.path.join(self.work, "autopatch_state.json")
        ap.VERSION_FILE = os.path.join(self.work, "crack_version.json")
        ap.AGENT_MEMORY_FILE = os.path.join(self.work, "agent_memory.json")

    def _ca_trusted(self, cert_path=None):
        return {"ok": self.ca_state["ok"], "machine": self.ca_state["machine"], "user": self.ca_state["user"],
                "thumbprint": "A" * 40, "cert": cert_path or self.cert,
                "detail": "trusted" if self.ca_state["ok"] else "not trusted"}

    def _ca_trust(self, enable=True, cert_path=None, stores="both"):
        if enable:
            if stores in ("both", "machine"):
                self.ca_state["machine"] = True
            if stores in ("both", "user"):
                self.ca_state["user"] = True
            self.ca_state["ok"] = self.ca_state["machine"] or self.ca_state["user"]
            detail = "trusted (fake)"
        else:
            self.ca_state = {"ok": False, "machine": False, "user": False}
            detail = "certificate removed"
        return {"ok": True, "machine": self.ca_state["machine"], "user": self.ca_state["user"],
                "thumbprint": "A" * 40, "cert": cert_path or self.cert, "detail": detail}

    def _server_status(self, **kw):
        return {"running": self.srv["running"], "pid": self.srv["pid"], "version": self.srv["version"], "port": 443,
                "pid_alive": self.srv["running"], "pid_name": "pythonw.exe" if self.srv["running"] else "",
                "listening": self.srv["running"], "pid_file": kw.get("pid_file") or core.PID_FILE, "ts": time.time()}

    def _server_start(self, pot_dir=None, **kw):
        if self.srv["running"]:
            return {"ok": True, "started": False, "detail": "server already running", "status": self._server_status()}
        self.srv.update({"running": True, "version": core.CRACK_VERSION, "pid": 5150})
        return {"ok": True, "started": True, "detail": "server started (fake)", "status": self._server_status()}

    def _server_stop(self, **kw):
        was = self.srv["running"]
        self.srv.update({"running": False, "version": None, "pid": None})
        return {"ok": True, "stopped": was, "detail": "server stopped (fake)", "pid": 5150 if was else None}

    def _flush_dns(self):
        self.flushes += 1
        return True

    def close(self):
        for (mod, a), v in self.saved.items():
            setattr(core if mod == "core" else ap, a, v)
        self.td.cleanup()


def test_autopatch_agent():
    env = FakeEnv()
    try:
        state = {"pot_dir": env.pot}
        core.backup_files(pot_dir=env.pot, backup_dir=env.backups)
        os.remove(core.rel_path(env.pot, "bin/Decompiler.exe"))
        report = core.verify(pot_dir=env.pot)
        check(not report["checks"]["files"] and not report["checks"]["hosts"] and not report["checks"]["ca"]
              and not report["checks"]["server"], "all broken detected")
        state = ap.process_once(env.pot, state, report=report)
        check(not state["patched"], "state not patched before agent")
        check(os.path.isfile(os.path.join(env.backups, "Potassium.exe")), "backup created once")
        state = ap.agent_tick(state, force=True, report=report)
        check(state["agent_status"] == "fixed", "agent fixed status: %s %s" % (state.get("agent_status"), state.get("agent_summary")))
        check(state["patched"] and core.is_patched(state), "patched after agent")
        check(core.hosts_check(env.hosts)["ok"], "hosts block added by agent")
        check(env.flushes >= 1, "DNS flush requested after hosts change")
        check(env.ca_state["ok"], "ca trusted by agent")
        check(env.srv["running"] and env.srv["version"] == core.CRACK_VERSION, "server started by agent")
        check(os.path.isfile(core.rel_path(env.pot, "bin/Decompiler.exe")), "missing file restored from backup")
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            rep = json.load(f)
        check(rep["status"] == "fixed" and rep["state"]["server"] and len(rep["fixed"]) == 4,
              "agent report fixed with 4 fixes: " + json.dumps(rep["fixed"]))
        fixed_ids = sorted(x["id"] for x in rep["fixed"])
        check(fixed_ids == ["ca_missing", "files_missing", "hosts_missing", "server_down"], "fixed case ids: " + str(fixed_ids))
        check(rep["checks"] == ap.AGENT_CHECKS and rep["case_no"] >= 1, "report checks/case_no")
        check(rep["learned"]["hosts_missing"]["best"] == "add_hosts", "learned hosts fix")
        with open(ap.AGENT_MEMORY_FILE, encoding="utf-8") as f:
            mem = json.load(f)
        check(mem["cases"]["hosts_missing"]["fixes"]["add_hosts"]["ok"] == 1, "memory saved ok")
        check(mem["fixes"] == 4, "memory fixes count")
        ap._write_heartbeat(env.pot, state)
        with open(core.WATCH_FILE, encoding="utf-8") as f:
            w = json.load(f)
        check(w["version"] == core.CRACK_VERSION and w["patched"] and w["server"] and w["hosts"] and w["ca"]
              and w["port"] == 443, "heartbeat fields")
        check(abs(w["ts"] - time.time()) < 5 and w["gui_name"] == "PotassiumDir" and w["app_version"] == "1.8.1.0",
              "heartbeat ts/version info")
        state["agent_check"] = 0
        report = core.verify(pot_dir=env.pot)
        state = ap.agent_tick(state, force=False, report=report)
        check(state["agent_status"] == "ok", "second tick ok")
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            rep = json.load(f)
        check(rep["status"] == "ok" and rep["summary"] == "all good" and rep["cases"] == [], "agent report ok")
        with open(env.hosts, encoding="utf-8") as f:
            txt = f.read()
        with open(env.hosts, "w", encoding="utf-8") as f:
            f.write(txt.replace("127.0.0.1 auth-3430394859384.potassium.pro", "127.0.0.9 auth-3430394859384.potassium.pro"))
        state["agent_check"] = 0
        report = core.verify(pot_dir=env.pot)
        check(bool(report["hosts"]["stale"]) and not report["hosts"]["ok"], "stale detected in verify")
        state = ap.agent_tick(state, force=False, report=report)
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            rep = json.load(f)
        check(rep["status"] == "fixed" and rep["fixed"][0]["id"] == "hosts_stale", "stale fixed by agent: " + json.dumps(rep["fixed"]))
        check(core.hosts_check(env.hosts)["ok"], "hosts ok after stale fix")
        env.srv["version"] = "0.0.1"
        state["agent_check"] = 0
        report = core.verify(pot_dir=env.pot)
        check(report["checks"]["server"] and report["server"]["version"] == "0.0.1", "old server version seen")
        state = ap.agent_tick(state, force=False, report=report)
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            rep = json.load(f)
        check(rep["status"] == "fixed" and rep["fixed"][0]["id"] == "server_version_mismatch", "version mismatch fixed")
        check(env.srv["version"] == core.CRACK_VERSION and env.srv["running"], "server restarted with new version")
        core.update_settings(**{"crack.auto_repair": False})
        core.hosts_block(False, path=env.hosts, backup_dir=env.backups, flush=False)
        state["agent_check"] = 0
        report = core.verify(pot_dir=env.pot)
        state = ap.agent_tick(state, force=False, report=report)
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            rep = json.load(f)
        check(rep["status"] == "warn" and "auto-repair is off" in rep["cases"][0]["detail"], "auto-repair off warns")
        check(not core.hosts_check(env.hosts)["ok"], "auto-repair off does not fix")
        state = ap.agent_tick(state, force=True, report=report)
        check(state["agent_status"] == "fixed" and core.hosts_check(env.hosts)["ok"], "force fixes even with auto-repair off")
        core.update_settings(**{"crack.auto_repair": True})
        with open(core.rel_path(env.pot, "bin/Potassium.dll"), "wb") as f:
            f.write(b"changed by update")
        state["agent_check"] = 0
        report = core.verify(pot_dir=env.pot)
        state = ap.agent_tick(state, force=False, report=report)
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            rep = json.load(f)
        check(rep["status"] == "warn" and rep["cases"][0]["id"] == "files_changed", "hash mismatch warns only")
        with open(core.rel_path(env.pot, "bin/Potassium.dll"), "rb") as f:
            check(f.read() == b"changed by update", "changed file not overwritten")
        os.remove(core.rel_path(env.pot, "bin/Decompiler.exe"))
        res = ap.restore_original(env.pot)
        check(res["ok"], "restore_original ok: " + str(res["steps"]))
        check(not env.srv["running"] and not env.ca_state["ok"] and not core.hosts_check(env.hosts)["present"],
              "restore turned crack off")
        check(os.path.isfile(core.rel_path(env.pot, "bin/Decompiler.exe")), "restore put file back")
        with open(core.rel_path(env.pot, "bin/Potassium.dll"), "rb") as f:
            check(f.read() == ("original bin/Potassium.dll").encode(), "restore puts backup content back")
    finally:
        env.close()


def test_autopatch_requests():
    env = FakeEnv()
    saved = ap._schtasks
    calls = []
    try:
        ap._schtasks = lambda args: calls.append(list(args))
        env.srv.update({"running": True, "version": core.CRACK_VERSION, "pid": 77})
        env.ca_state = {"ok": True, "machine": True, "user": True}
        core.hosts_block(True, path=env.hosts, backup_dir=env.backups, flush=False)
        core.update_settings(**{"crack.restore_requested": 12345})
        check(ap.handle_requests(env.pot) is True, "restore request exits watcher")
        st = core.load_settings()
        check(st.get("crack.restore_requested") == 0 and st.get("crack.restored") is True, "restore request cleared")
        check(not env.srv["running"] and not core.hosts_check(env.hosts)["present"] and not env.ca_state["ok"],
              "restore request applied")
        check(any(c[:2] == ["/Change", "/TN"] and "/DISABLE" in c for c in calls), "restore disables the task")
        calls.clear()
        core.update_settings(**{"crack.uninstall_requested": 999})
        check(ap.handle_requests(env.pot) is True, "uninstall request exits watcher")
        st = core.load_settings()
        check(st.get("crack.uninstall_requested") == 0 and st.get("crack.restored") is True, "uninstall cleared")
        check(any(c[:2] == ["/Delete", "/TN"] for c in calls), "uninstall deletes the task")
        check(ap.handle_requests(env.pot) is False, "no request -> keep running")
    finally:
        ap._schtasks = saved
        env.close()


def test_restart_server():
    env = FakeEnv()
    try:
        env.srv.update({"running": True, "version": "0.0.1", "pid": 9})
        state = {"pot_dir": env.pot, "restart_server": True}
        state = ap.restart_server(state, env.pot)
        check("restart_server" not in state, "restart_server flag cleared")
        check(env.srv["running"] and env.srv["version"] == core.CRACK_VERSION, "server restarted by restart_server")
        with open(ap.STATE, encoding="utf-8") as f:
            check(json.load(f).get("restart_server") is None, "state saved without flag")
    finally:
        env.close()


def test_self_update():
    with tempfile.TemporaryDirectory(prefix="pot_test_upd_") as td:
        saved = (ap.WORK, ap.LOG, ap.STATE, ap.VERSION_FILE, ap.UPDATE_MANIFEST, ap.UPDATE_FILES, ap._download)
        try:
            ap.WORK = td
            ap.LOG = os.path.join(td, "autopatch.log")
            ap.STATE = os.path.join(td, "autopatch_state.json")
            ap.VERSION_FILE = os.path.join(td, "crack_version.json")
            ap.UPDATE_FILES = ("potassium_core.py", "authsrv.py")
            good_core = b"# new core\n"
            good_srv = b"# new srv\n"
            manifest = {
                "version": "0.2.0",
                "files": {
                    "potassium_core.py": {"sha256": core.sha256(good_core), "url": "https://example.invalid/potassium_core.py"},
                    "authsrv.py": {"sha256": "0" * 64, "url": "https://example.invalid/authsrv.py"},
                    "empty.py": {"sha256": "", "url": "https://example.invalid/empty.py"},
                },
            }
            blobs = {
                "https://example.invalid/potassium_core.py": good_core,
                "https://example.invalid/authsrv.py": good_srv,
                "https://example.invalid/manifest": json.dumps(manifest).encode(),
                "https://example.invalid/manifest2": json.dumps({"version": "0.3.0", "files": {}}).encode(),
            }
            ap.UPDATE_MANIFEST = "https://example.invalid/manifest"
            ap._download = lambda url, timeout=60: blobs[url]
            with open(ap.VERSION_FILE, "w", encoding="utf-8") as f:
                json.dump({"version": "0.1.0"}, f)
            state = ap.self_update({})
            check(state.get("latest") == "0.2.0", "latest saved")
            with open(os.path.join(td, "potassium_core.py"), "rb") as f:
                check(f.read() == good_core, "good file downloaded")
            check(not os.path.exists(os.path.join(td, "authsrv.py")), "bad sha file skipped")
            check(not os.path.exists(os.path.join(td, "empty.py")), "empty sha skipped")
            with open(ap.VERSION_FILE, encoding="utf-8") as f:
                check(json.load(f)["version"] == "0.2.0", "version saved")
            check(state.get("restart_server") is True and not state.get("restart"), "restart flags set")
            with open(ap.LOG, encoding="utf-8") as f:
                check("SELF-UPDATED to 0.2.0" in f.read(), "update logged")
            state2 = ap.self_update(state)
            check(state2.get("update_check") == state.get("update_check"), "throttled")
            ap.UPDATE_MANIFEST = "https://example.invalid/manifest2"
            state3 = ap.self_update({"update_check": 0}, check_only=True)
            check(state3.get("latest") == "0.3.0", "check_only reads latest")
            with open(ap.VERSION_FILE, encoding="utf-8") as f:
                check(json.load(f)["version"] == "0.2.0", "check_only does not update")
            ap._download = lambda url, timeout=60: (_ for _ in ()).throw(OSError("offline"))
            state4 = ap.self_update({"update_check": 0})
            check(state4.get("latest") is None, "offline manifest ignored")
        finally:
            (ap.WORK, ap.LOG, ap.STATE, ap.VERSION_FILE, ap.UPDATE_MANIFEST, ap.UPDATE_FILES, ap._download) = saved


def test_main_once():
    env = FakeEnv()
    saved_argv = sys.argv
    saved = (ap.process_once, ap.self_update, ap.agent_tick, ap._write_heartbeat, ap.single_instance)
    calls = []
    try:
        ap.process_once = lambda pot_dir, state, report=None: calls.append(("process", pot_dir)) or state
        ap.self_update = lambda state, check_only=False: calls.append(("update",)) or state
        ap.agent_tick = lambda state, force=False, report=None: calls.append(("agent", force)) or state
        ap._write_heartbeat = lambda pot_dir, state: calls.append(("hb", pot_dir))
        ap.single_instance = lambda: calls.append(("mutex",)) or 123
        exe = os.path.join(env.pot, "Potassium.exe")
        sys.argv = ["potassium_autopatch.py", "--once", "--exe", exe]
        ap.main()
        check(("process", env.pot) in calls and ("hb", env.pot) in calls and ("agent", True) in calls,
              "once flow ran: " + str(calls))
        check(("mutex",) not in calls, "once skips mutex")
        calls.clear()
        sys.argv = ["potassium_autopatch.py", "--once", "--dir", env.pot]
        ap.main()
        check(("process", env.pot) in calls, "--dir accepted")
        calls.clear()
        sys.argv = ["potassium_autopatch.py", "--once", "--exe", os.path.join(env.pot, "bin", "Potassium.exe")]
        ap.main()
        check(("process", env.pot) in calls, "bin exe resolves pot dir")
    finally:
        sys.argv = saved_argv
        ap.process_once, ap.self_update, ap.agent_tick, ap._write_heartbeat, ap.single_instance = saved
        env.close()


def test_single_instance():
    if os.name != "nt":
        return
    h1 = ap.single_instance()
    if h1 is None:
        return
    try:
        check(ap.single_instance() is None, "second mutex refused")
    finally:
        try:
            import ctypes
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(h1))
        except Exception:
            pass


def test_authsrv():
    import authsrv
    name = b"auth-3430394859384.potassium.pro"
    sni_entry = b"\x00" + len(name).to_bytes(2, "big") + name
    sni_list = len(sni_entry).to_bytes(2, "big") + sni_entry
    ext = b"\x00\x00" + len(sni_list).to_bytes(2, "big") + sni_list
    exts = len(ext).to_bytes(2, "big") + ext
    hello = b"\x03\x03" + b"\x00" * 32 + b"\x00" + b"\x00\x02\x13\x01" + b"\x01\x00" + exts
    hs = b"\x01" + len(hello).to_bytes(3, "big") + hello
    rec = b"\x16\x03\x01" + len(hs).to_bytes(2, "big") + hs
    check(authsrv.parse_sni(rec) == "auth-3430394859384.potassium.pro", "SNI parsed")
    check(authsrv.parse_sni(b"GET / HTTP/1.1\r\n") == "", "plain HTTP has no SNI")
    check(authsrv.parse_sni(b"") == "" and authsrv.parse_sni(rec[:10]) == "", "short data safe")
    r = subprocess.run([sys.executable, os.path.join(HERE, "authsrv.py"), "--check"],
                       capture_output=True, text=True, timeout=60, creationflags=core.NO_WINDOW)
    check(r.returncode == 0, "authsrv --check exit 0: " + (r.stderr or "")[:200])
    j = json.loads(r.stdout)
    check(j["port"] == 443 and j["api_port"] == 18443 and j["wss_port"] == 18444, "authsrv ports")
    pot_root = os.path.dirname(HERE)
    if os.path.isdir(os.path.join(pot_root, "https")):
        check(j["api"] is not None and j["api"].endswith("api_server.py"), "authsrv finds the HTTPS API: " + str(j))
    if os.path.isdir(os.path.join(pot_root, "wss")):
        check(j["wss"] is not None and j["wss"].endswith("wss_auth.py"), "authsrv finds the WSS auth: " + str(j))


def test_ui_docs():
    with open(os.path.join(HERE, "crack_ui.js"), encoding="utf-8") as f:
        ui = f.read()
    markers = ['data-mc="diag"', 'data-mc="agent"', 'data-mc="upd"', 'data-mc="logs"', 'data-mc="watch-start"',
               'data-mc="fix"', 'data-mc="restore"', 'data-mc="uninstall"', 'data-mc="auto"', 'data-mc="autorepair"',
               'data-mc="v-watch"', 'data-mc="v-server"', 'data-mc="v-hosts"', 'data-mc="v-cert"', 'data-mc="v-agent"',
               'data-mc="v-learned"', "Config\\\\potassium-crack-watch.json", "Config\\\\potassium-crack-agent.json",
               "Config\\\\potassium-crack-settings.json", "AutoPatch\\\\PotassiumAutoPatch.exe", "AutoPatch\\\\autopatch.log",
               "AutoPatch\\\\crack_version.json", "Arreglar", "Restore original", "Uninstall", "Start watcher",
               "Run agent now", "Diagnose", "Check for update", "Auto-update", "Auto-repair", "Potassium Crack",
               "made by Ezur746", "__VERSION__", "General", "Crack", "crack.agent_run_requested",
               "crack.update_requested", "crack.restore_requested", "crack.uninstall_requested", "crack.auto_update",
               "crack.auto_repair", "crack.diagnose_requested", "crack.update_check_requested"]
    for marker in markers:
        check(marker in ui, "ui marker: " + marker)
    for gone in ["__FA__", "__PT__", "__SET__", "__SECTIONS__", "__MADIUM_VER__", "Madium", "madium",
                 'data-mc="v-madium"', 'data-mc="v-block"', 'data-mc="v-clients"']:
        check(gone not in ui, "ui should not contain " + gone)
    node = shutil.which("node")
    if node:
        r = subprocess.run([node, "--check", os.path.join(HERE, "crack_ui.js")],
                           capture_output=True, text=True, timeout=60, creationflags=core.NO_WINDOW)
        check(r.returncode == 0, "node --check crack_ui.js: " + (r.stderr or "")[:300])
    with open(os.path.join(HERE, "version.json"), encoding="utf-8") as f:
        v = json.load(f)
    check(v["version"] == core.CRACK_VERSION, "version.json version matches core")
    for name in ap.UPDATE_FILES:
        check(name in v["files"], "version.json lists " + name)
        check("sha256" in v["files"][name] and "url" in v["files"][name], "version.json entry shape " + name)
    with open(os.path.join(HERE, "notes_v0.1.0.md"), encoding="utf-8") as f:
        notes = f.read()
    check("v0.1.0" in notes and "Potassium" in notes, "notes file")
    with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
        rd = f.read()
    for marker in ["How it works", "Install (Installer)", "Arreglar", "Auto-update", "Auto-repair and Crack Agent",
                   "Crack panel", "Restore original and Uninstall", "FAQ", "Notes", "POTASSIUM-CRACK", "127.0.0.1",
                   "certutil", "Potassium 2.7.x", "tests.py"]:
        check(marker in rd, "readme marker: " + marker)
    with open(os.path.join(HERE, "hashes.json"), encoding="utf-8") as f:
        h = json.load(f)
    check(set(h["files"].keys()) == set(core.REQUIRED_FILES), "hashes.json files keys")
    for rel, info in h["files"].items():
        check(len(info["sha256"]) == 64 and info["size"] > 0, "hashes.json entry " + rel)
    exp = core.load_expected_hashes(os.path.join(HERE, "hashes.json"))
    check(exp["Potassium.exe"]["sha256"] == h["files"]["Potassium.exe"]["sha256"], "hashes.json parses")


TESTS = [
    ("hosts_text", test_hosts_text),
    ("hosts_file", test_hosts_file),
    ("hashes_verify", test_hashes_verify),
    ("agent_memory", test_agent_memory),
    ("autopatch_agent", test_autopatch_agent),
    ("autopatch_requests", test_autopatch_requests),
    ("restart_server", test_restart_server),
    ("self_update", test_self_update),
    ("main_once", test_main_once),
    ("single_instance", test_single_instance),
    ("authsrv", test_authsrv),
    ("ui_docs", test_ui_docs),
]


def main():
    failed = 0
    for name, fn in TESTS:
        t0 = time.time()
        try:
            fn()
            print("ok   %-18s %.2fs" % (name, time.time() - t0), flush=True)
        except Exception:
            failed += 1
            print("FAIL %s" % name, flush=True)
            traceback.print_exc()
    if failed:
        print("FAILED: %d test(s), %d checks passed" % (failed, CHECKS))
        return 1
    print("REPO OK (%d checks)" % CHECKS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
