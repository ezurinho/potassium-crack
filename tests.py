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
        check(exp2["bin/Potassium.dll"]["accepted"] == [], "legacy string accepted empty")
        h3 = os.path.join(td, "h3.json")
        with open(h3, "w", encoding="utf-8") as f:
            json.dump({"known": ["k" * 64], "files": {
                "Potassium.exe": {"sha256": contents["Potassium.exe"], "size": 1, "accepted": ["x" * 64]},
                "bin/Potassium.dll": "z" * 64}}, f)
        exp3 = core.load_expected_hashes(h3)
        check(exp3["Potassium.exe"]["accepted"] == sorted(["x" * 64, "k" * 64]), "accepted + known merged")
        check(exp3["bin/Potassium.dll"]["accepted"] == ["k" * 64], "string entry gets known")
        parsed = core.parse_live_hashes("UJHTx.dll=%s\nPotassium.dll=%s\njunk line\n" % ("a" * 64, "b" * 64))
        check(parsed == {"UJHTx.dll": "a" * 64, "Potassium.dll": "b" * 64}, "parse key=sha text")
        parsed_json = core.parse_live_hashes(json.dumps({"A.dll": "c" * 64, "B.exe": {"sha256": "D" * 64}, "bad": "xyz"}))
        check(parsed_json == {"A.dll": "c" * 64, "B.exe": "d" * 64}, "parse json hashes")
        check(core.parse_live_hashes("") == {} and core.parse_live_hashes("nope") == {}
              and core.parse_live_hashes("{bad json") == {}, "parse junk safe")
        amap = core.live_accept_map({"UJHTx.dll": "1" * 64, "Potassium.dll": "2" * 64, "UJHTx.exe": "3" * 64,
                                     "Potassium.exe": "4" * 64, "Decompiler.exe": "5" * 64, "gui.zip": "6" * 64})
        check(amap["bin/Potassium.dll"] == {"1" * 64, "2" * 64}, "live dll accept map")
        check(amap["bin/Potassium.exe"] == {"3" * 64, "4" * 64}, "live exe accept map")
        check(amap["bin/Decompiler.exe"] == {"5" * 64}, "live decompiler accept map")
        check(amap["Potassium.exe"] == set(), "live map has no root exe")
        der = b"\x30\x82" + bytes(range(32))
        pem = "-----BEGIN CERTIFICATE-----\n" + base64.b64encode(der).decode() + "\n-----END CERTIFICATE-----\n"
        certp = os.path.join(td, "ca.crt")
        with open(certp, "w", encoding="utf-8") as f:
            f.write(pem)
        check(core.cert_thumbprint(certp) == hashlib.sha1(der).hexdigest().upper(), "cert thumbprint")
        hp = os.path.join(td, "hosts")
        with open(hp, "w", encoding="utf-8") as f:
            f.write("127.0.0.1 localhost\n" + core.hosts_apply_text("", True)[0])
        live_path = os.path.join(td, "live-hashes.json")
        saved = (core.HASHES_FILE, core.POT_DIR, core.HOSTS_FILE, core.BACKUP_DIR,
                 core.ca_trusted, core.server_status, core.file_version,
                 core.LIVE_HASHES_FILE, core.fetch_live_hashes)
        live_payload = {"UJHTx.dll": "a" * 64}
        fetch_calls = []

        def fake_fetch(timeout=3, urls=None):
            fetch_calls.append(timeout)
            return dict(live_payload)

        try:
            core.LIVE_HASHES_FILE = live_path
            core.fetch_live_hashes = fake_fetch
            check(core.live_hashes(refresh=True) == live_payload and len(fetch_calls) == 1, "live fetch refresh")
            check(core.live_hashes() == live_payload and len(fetch_calls) == 1, "live cache hit skips fetch")
            with open(live_path, encoding="utf-8") as f:
                lj = json.load(f)
            check(lj["ok"] is True and lj["attempt_ts"] > 0 and lj["hashes"] == live_payload, "live cache file shape")
            live_payload.clear()
            old_ts = lj["ts"]
            got = core.live_hashes(refresh=True)
            with open(live_path, encoding="utf-8") as f:
                lj2 = json.load(f)
            check(got == {"UJHTx.dll": "a" * 64}, "live failure keeps old hashes")
            check(lj2["ok"] is False and lj2["ts"] == old_ts and lj2["attempt_ts"] >= lj["attempt_ts"],
                  "live failure cached")
            n_calls = len(fetch_calls)
            check(core.live_hashes() == {"UJHTx.dll": "a" * 64} and len(fetch_calls) == n_calls,
                  "failed attempt throttles fetch")
            os.remove(live_path)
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
            check(rep["self_updated"] == [] and rep["live_hashes"]["ok"] is False, "no self update on fresh files")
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
            with open(core.rel_path(pot, "Potassium.exe"), "wb") as f:
                f.write(("fake Potassium.exe").encode())
            new_dll = b"app updated dll"
            new_dll_sha = core.sha256(new_dll)
            with open(core.rel_path(pot, "bin/Potassium.dll"), "wb") as f:
                f.write(new_dll)
            with open(hpath, encoding="utf-8") as f:
                hdata = json.load(f)
            hdata["files"]["bin/Potassium.dll"]["accepted"] = [contents["bin/Potassium.dll"], new_dll_sha]
            with open(hpath, "w", encoding="utf-8") as f:
                json.dump(hdata, f)
            rep6 = core.verify()
            check(rep6["checks"]["hashes"] and rep6["self_updated"] == ["bin/Potassium.dll"] and rep6["patched"],
                  "accepted hash is self-updated")
            check(rep6["files"]["bin/Potassium.dll"]["self_updated"]
                  and not rep6["files"]["bin/Potassium.dll"]["live_match"], "accepted hash flags")
            check(rep6["hash_bad"] == [], "accepted hash not bad")
            live_dll = b"live updated dll"
            live_sha = core.sha256(live_dll)
            with open(core.rel_path(pot, "bin/Potassium.dll"), "wb") as f:
                f.write(live_dll)
            hdata["files"]["bin/Potassium.dll"]["accepted"] = [contents["bin/Potassium.dll"]]
            with open(hpath, "w", encoding="utf-8") as f:
                json.dump(hdata, f)
            with open(live_path, "w", encoding="utf-8") as f:
                json.dump({"ts": time.time(), "attempt_ts": time.time(), "ok": True,
                           "hashes": {"UJHTsWfaQaTkMszMqHbjxeufjJRbDyJL.dll": live_sha}}, f)
            rep7 = core.verify()
            check(rep7["checks"]["hashes"] and rep7["self_updated"] == ["bin/Potassium.dll"] and rep7["patched"],
                  "live hash accepted")
            check(rep7["files"]["bin/Potassium.dll"]["live_match"], "live match flag")
            check(rep7["live_hashes"]["ok"] and rep7["live_hashes"]["file"] == live_path, "live hashes report")
            with open(core.rel_path(pot, "bin/Potassium.dll"), "wb") as f:
                f.write(b"random unknown bytes")
            rep8 = core.verify()
            check(not rep8["checks"]["hashes"] and rep8["hash_bad"] == ["bin/Potassium.dll"],
                  "unknown bytes still hash_bad")
            with open(core.rel_path(pot, "bin/Potassium.dll"), "wb") as f:
                f.write(live_dll)
            with open(hpath, encoding="utf-8") as f:
                hdata = json.load(f)
            hdata["files"]["bin/Potassium.dll"]["accepted"] = ["%064x" % i for i in range(1, 5)]
            with open(hpath, "w", encoding="utf-8") as f:
                json.dump(hdata, f)
            rr = core.refresh_hashes(pot_dir=pot)
            check(rr["ok"] and "bin/Potassium.dll" in rr["changed"], "refresh_hashes changed dll")
            with open(hpath, encoding="utf-8") as f:
                hdata2 = json.load(f)
            entry = hdata2["files"]["bin/Potassium.dll"]
            check(entry["sha256"] == live_sha and entry["size"] == len(live_dll), "refresh promotes sha and size")
            check(entry["accepted"][0] == live_sha and len(entry["accepted"]) <= 8,
                  "refresh accepted newest first max 8")
            check(contents["bin/Potassium.dll"] in entry["accepted"], "refresh keeps old hash")
            check("%064x" % 1 in entry["accepted"], "refresh keeps previous accepted hashes")
            check(hdata2["Potassium.dll"] == live_sha and hdata2["meta"]["updated_ts"] > 0,
                  "refresh top-level and meta")
            with open(core.rel_path(pot, "bin/Potassium.dll"), "rb") as f:
                check(f.read() == live_dll, "refresh never changes pot files")
            rr2 = core.refresh_hashes(pot_dir=pot)
            check(rr2["ok"] and rr2["changed"] == {}, "refresh_hashes idempotent")
            rep9 = core.verify()
            check(rep9["checks"]["hashes"] and rep9["self_updated"] == [], "primary hash after refresh is plain match")
        finally:
            (core.HASHES_FILE, core.POT_DIR, core.HOSTS_FILE, core.BACKUP_DIR,
             core.ca_trusted, core.server_status, core.file_version,
             core.LIVE_HASHES_FILE, core.fetch_live_hashes) = saved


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
        self.ca_calls = []
        self.srv = {"running": False, "version": None, "pid": None}
        self.flushes = 0
        self.saved = {}
        self._patch()

    def _patch(self):
        attrs_core = ["POT_DIR", "HASHES_FILE", "HOSTS_FILE", "BACKUP_DIR", "CONFIG_DIR", "WATCH_FILE", "AGENT_FILE",
                      "CRACK_SETTINGS_FILE", "SETTINGS_FILE", "PID_FILE", "CA_CERT", "ca_cert_path", "ca_trusted",
                      "ca_trust", "server_status", "server_start", "server_stop", "file_version", "flush_dns",
                      "LIVE_HASHES_FILE", "fetch_live_hashes", "USER_BIN", "APP_DATA_DIR"]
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
        core.LIVE_HASHES_FILE = os.path.join(self.cfg, "potassium-live-hashes.json")
        core.fetch_live_hashes = lambda timeout=3, urls=None: {}
        core.USER_BIN = os.path.join(self.root, "user.bin")
        core.APP_DATA_DIR = self.root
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
        machine, user = self.ca_state["machine"], self.ca_state["user"]
        hint = "" if machine else core.MACHINE_ROOT_HINT
        if machine and user:
            detail = "trusted in CurrentUser + LocalMachine Root"
        elif user:
            detail = "trusted in CurrentUser Root only; " + hint
        elif machine:
            detail = "trusted in LocalMachine Root only; CA not trusted in CurrentUser Root (run Repair)"
        else:
            detail = "not trusted in CurrentUser Root or LocalMachine Root; " + hint
        return {"ok": bool(machine and user), "machine": machine, "user": user,
                "thumbprint": "A" * 40, "cert": cert_path or self.cert, "detail": detail, "hint": hint}

    def _ca_trust(self, enable=True, cert_path=None, stores="both"):
        self.ca_calls.append((bool(enable), stores))
        want_machine = stores in ("both", "machine")
        want_user = stores in ("both", "user")
        if enable:
            if want_machine:
                self.ca_state["machine"] = True
            if want_user:
                self.ca_state["user"] = True
            self.ca_state["ok"] = self.ca_state["machine"] and self.ca_state["user"]
            detail = "trusted in CurrentUser + LocalMachine Root" if self.ca_state["ok"] else "trusted (fake)"
        else:
            if want_machine:
                self.ca_state["machine"] = False
            if want_user:
                self.ca_state["user"] = False
            self.ca_state["ok"] = False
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
        check(not os.path.isfile(core.rel_path(env.pot, "bin/Decompiler.exe")),
              "missing file waits during grace period")
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            rep = json.load(f)
        check(rep["status"] == "fixed" and len(rep["fixed"]) == 3,
              "agent fixed other cases: " + json.dumps(rep["fixed"]))
        check(any(c["id"] == "files_missing" and c["state"] == "warn" and "waiting for update" in c["detail"]
                  for c in rep["cases"]), "files_missing warns during grace")
        check("missing_since" in state, "missing_since tracked")
        state["missing_since"] = time.time() - 60
        state["agent_check"] = 0
        report = core.verify(pot_dir=env.pot)
        state = ap.agent_tick(state, force=True, report=report)
        check(state["agent_status"] == "fixed", "agent fixed status: %s %s" % (state.get("agent_status"), state.get("agent_summary")))
        check(state["patched"] and core.is_patched(state), "patched after agent")
        check(core.hosts_check(env.hosts)["ok"], "hosts block added by agent")
        check(env.flushes >= 1, "DNS flush requested after hosts change")
        check(env.ca_state["ok"] and env.ca_state["machine"] and env.ca_state["user"], "ca trusted by agent in both stores")
        check(env.srv["running"] and env.srv["version"] == core.CRACK_VERSION, "server started by agent")
        check(os.path.isfile(core.rel_path(env.pot, "bin/Decompiler.exe")), "missing file restored after grace")
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            rep = json.load(f)
        check(rep["status"] == "fixed" and rep["state"]["server"] and len(rep["fixed"]) == 1,
              "agent report fixed missing file: " + json.dumps(rep["fixed"]))
        fixed_ids = sorted(x["id"] for x in rep["fixed"])
        check(fixed_ids == ["files_missing"], "fixed case ids: " + str(fixed_ids))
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
              and w["port"] == 443 and "self_updated" in w, "heartbeat fields")
        check(abs(w["ts"] - time.time()) < 5 and w["gui_name"] == "PotassiumDir" and w["app_version"] == "1.8.1.0",
              "heartbeat ts/version info")
        state["agent_check"] = 0
        report = core.verify(pot_dir=env.pot)
        state = ap.agent_tick(state, force=False, report=report)
        check(state["agent_status"] == "ok" and "missing_since" not in state, "second tick ok")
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
    saved_policy = ap.remove_webview2_policy
    calls = []
    try:
        ap._schtasks = lambda args: calls.append(list(args))
        ap.remove_webview2_policy = lambda: (calls.append(["remove_webview2_policy"])
                                             or {"ok": True, "detail": "fake"})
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
        ap.remove_webview2_policy = saved_policy
        env.close()


def test_app_updated_agent():
    env = FakeEnv()
    try:
        core.hosts_block(True, path=env.hosts, backup_dir=env.backups, flush=False)
        env.ca_state = {"ok": True, "machine": True, "user": True}
        env.srv.update({"running": True, "version": core.CRACK_VERSION, "pid": 77})
        core.write_user_bin()
        state = {"pot_dir": env.pot}
        new_dll = b"live 2.7.6 dll bytes"
        new_sha = core.sha256(new_dll)
        with open(core.rel_path(env.pot, "bin/Potassium.dll"), "wb") as f:
            f.write(new_dll)
        with open(core.LIVE_HASHES_FILE, "w", encoding="utf-8") as f:
            json.dump({"ts": time.time(), "attempt_ts": time.time(), "ok": True,
                       "hashes": {"UJHTsWfaQaTkMszMqHbjxeufjJRbDyJL.dll": new_sha}}, f)
        report = core.verify(pot_dir=env.pot)
        check(report["checks"]["hashes"] and report["self_updated"] == ["bin/Potassium.dll"],
              "verify marks app update")
        check(report["files"]["bin/Potassium.dll"]["live_match"], "live match marked")
        state = ap.process_once(env.pot, state, report=report)
        check(state["self_updated"] == ["bin/Potassium.dll"] and state["live_match"] == ["bin/Potassium.dll"],
              "process_once stores self_updated")
        ap._write_heartbeat(env.pot, state)
        with open(core.WATCH_FILE, encoding="utf-8") as f:
            check(json.load(f).get("self_updated") == ["bin/Potassium.dll"], "heartbeat has self_updated")
        state = ap.agent_tick(state, force=True, report=report)
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            rep = json.load(f)
        check(rep["status"] == "fixed" and rep["fixed"][0]["id"] == "app_updated"
              and rep["fixed"][0]["fix"] == "refresh_hashes",
              "app_updated fixed by refresh_hashes: " + json.dumps(rep["fixed"]))
        with open(core.rel_path(env.pot, "bin/Potassium.dll"), "rb") as f:
            check(f.read() == new_dll, "updated dll bytes unchanged")
        with open(env.hashes, encoding="utf-8") as f:
            hj = json.load(f)
        check(hj["files"]["bin/Potassium.dll"]["sha256"] == new_sha, "hashes.json promoted new dll")
        check(hj["files"]["bin/Potassium.dll"]["accepted"][0] == new_sha
              and env.contents["bin/Potassium.dll"] in hj["files"]["bin/Potassium.dll"]["accepted"],
              "hashes.json keeps old and new")
        check(hj["Potassium.dll"] == new_sha, "top-level dll hash updated")
        check(state["patched"] and state["hashes_ok"], "state patched after refresh")
        state["agent_check"] = 0
        report2 = core.verify(pot_dir=env.pot)
        check(report2["self_updated"] == [], "plain match after refresh")
        state = ap.agent_tick(state, force=False, report=report2)
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            rep = json.load(f)
        check(rep["status"] == "ok" and rep["summary"] == "all good", "next tick ok")
        new_exe = b"live 2.7.6 exe bytes"
        exe_sha = core.sha256(new_exe)
        with open(core.rel_path(env.pot, "bin/Potassium.exe"), "wb") as f:
            f.write(new_exe)
        with open(core.LIVE_HASHES_FILE, "w", encoding="utf-8") as f:
            json.dump({"ts": time.time(), "attempt_ts": time.time(), "ok": True,
                       "hashes": {"UJHTsWfaQaTkMszMqHbjxeufjJRbDyJL.exe": exe_sha}}, f)
        os.remove(core.rel_path(env.pot, "bin/Decompiler.exe"))
        state["agent_check"] = 0
        state["missing_since"] = time.time() - 60
        report3 = core.verify(pot_dir=env.pot)
        check(report3["self_updated"] == ["bin/Potassium.exe"] and report3["missing"] == ["bin/Decompiler.exe"],
              "update + missing detected")
        state = ap.agent_tick(state, force=True, report=report3)
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            rep = json.load(f)
        check(rep["status"] == "warn" and any(c["id"] == "files_missing" and "waiting for update" in c["detail"]
                                              for c in rep["cases"]), "missing waits while self_updated")
        check(not os.path.isfile(core.rel_path(env.pot, "bin/Decompiler.exe")),
              "backup not restored while self_updated")
        with open(env.hashes, encoding="utf-8") as f:
            check(json.load(f)["files"]["bin/Potassium.exe"]["sha256"] != exe_sha,
                  "hashes.json not refreshed while a file is missing")
    finally:
        env.close()


class _FakeRegKey:
    def __init__(self, reg, path):
        self.reg = reg
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeWinreg:
    HKEY_LOCAL_MACHINE = "HKLM"
    KEY_QUERY_VALUE = 1
    KEY_SET_VALUE = 2
    KEY_WOW64_64KEY = 0x100
    REG_SZ = 1

    def __init__(self, values=None, keys=None):
        self.values = dict(values or {})
        self.keys = set(keys or [])
        self.calls = []

    def CreateKeyEx(self, root, path, reserved=0, access=0):
        self.calls.append(("create", path))
        self.keys.add(path)
        return _FakeRegKey(self, path)

    def OpenKey(self, root, path, reserved=0, access=0):
        self.calls.append(("open", path))
        if path not in self.keys:
            raise FileNotFoundError(path)
        return _FakeRegKey(self, path)

    def QueryValueEx(self, key, name):
        self.calls.append(("query", key.path, name))
        if (key.path, name) not in self.values:
            raise FileNotFoundError(name)
        return self.values[(key.path, name)], self.REG_SZ

    def SetValueEx(self, key, name, reserved, typ, value):
        self.calls.append(("set", key.path, name, value))
        self.keys.add(key.path)
        self.values[(key.path, name)] = value

    def DeleteValue(self, key, name):
        self.calls.append(("delete", key.path, name))
        if (key.path, name) not in self.values:
            raise FileNotFoundError(name)
        del self.values[(key.path, name)]


def test_panel_bridge_ensure():
    env = FakeEnv()
    saved = (ap._spawn_hidden, core.pythonw_exe, core.pid_alive, core.pid_name)
    spawned = []

    class FakeProc:
        pid = 12345

    try:
        script = os.path.join(env.work, "panel_bridge.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write("# fake bridge\n")

        def fake_spawn(cmd, cwd=None):
            spawned.append((list(cmd), cwd))
            return FakeProc()

        ap._spawn_hidden = fake_spawn
        core.pythonw_exe = lambda: "pythonw.exe"
        alive = {"pid": None}
        core.pid_alive = lambda pid: alive["pid"] == int(pid)
        core.pid_name = lambda pid: "pythonw.exe" if alive["pid"] == int(pid) else ""
        res = ap.ensure_panel_bridge(env.pot)
        check(res["ok"] and res["started"] and res["pid"] == 12345, "bridge spawned: " + str(res))
        check(len(spawned) == 1, "one spawn")
        cmd, cwd = spawned[0]
        check(cmd[0] == "pythonw.exe" and cmd[1] == script, "bridge command uses pythonw + script")
        check("--config-dir" in cmd and cmd[cmd.index("--config-dir") + 1] == env.cfg, "bridge config dir")
        check("--pot-dir" in cmd and cmd[cmd.index("--pot-dir") + 1] == env.pot, "bridge pot dir")
        check("--token" in cmd, "bridge token arg")
        tok = cmd[cmd.index("--token") + 1]
        with open(os.path.join(env.cfg, "potassium-panel-token"), encoding="utf-8") as f:
            check(f.read().strip() == tok and len(tok) >= 16, "token stored in Config")
        with open(ap.LOG, encoding="utf-8") as f:
            logtxt = f.read()
        check(tok not in logtxt and "panel bridge started (pid 12345)" in logtxt, "log has no token")
        alive["pid"] = 12345
        with open(os.path.join(env.cfg, "potassium-panel.pid"), "w", encoding="utf-8") as f:
            json.dump({"pid": 12345}, f)
        res2 = ap.ensure_panel_bridge(env.pot)
        check(res2["ok"] and not res2["started"] and len(spawned) == 1, "running bridge not spawned again")
        os.remove(script)
        alive["pid"] = None
        os.remove(os.path.join(env.cfg, "potassium-panel.pid"))
        res3 = ap.ensure_panel_bridge(env.pot)
        check(not res3["ok"] and not res3["started"] and "not found" in res3["detail"], "missing script reported")
    finally:
        ap._spawn_hidden, core.pythonw_exe, core.pid_alive, core.pid_name = saved
        env.close()


def test_panel_requests():
    env = FakeEnv()
    saved = (ap._schtasks, core.setup_task_watcher, ap.WINREG, ap.UPDATE_MANIFEST, ap._download, ap.full_repair)
    calls = []
    try:
        ap._schtasks = lambda args: calls.append(["schtasks"] + list(args))
        core.setup_task_watcher = lambda pot_dir=None, start=True: (
            calls.append(["setup_task_watcher"]) or {"ok": True, "detail": "task fake"})
        core.update_settings(**{"crack.repair_requested": 111})
        with open(ap.AGENT_MEMORY_FILE, "w", encoding="utf-8") as f:
            json.dump({"seq": 5, "fixes": 5, "cases": {
                "hosts_missing": {"manual": True, "skip_until": time.time() + 9999,
                                  "fixes": {"add_hosts": {"ok": 0, "fail": 2, "streak": 2}}}},
                "history": [{"ts": 1, "id": "x", "fix": "f", "ok": False, "detail": "d"}]}, f)
        orig_full = ap.full_repair
        seen = {}

        def wrapped_full(pot_dir):
            with open(os.path.join(env.cfg, "potassium-crack-repair.json"), encoding="utf-8") as f:
                seen["running"] = json.load(f)
            return orig_full(pot_dir)

        ap.full_repair = wrapped_full
        state = {"pot_dir": env.pot, "agent_check": 0}
        check(ap.handle_requests(env.pot, state) is False, "repair does not exit")
        ap.full_repair = orig_full
        check(seen.get("running", {}).get("state") == "running", "repair file running first")
        with open(os.path.join(env.cfg, "potassium-crack-repair.json"), encoding="utf-8") as f:
            rf = json.load(f)
        check(rf["state"] == "done" and rf["ok"] is True, "repair file done ok: " + json.dumps(rf))
        step_names = [s["name"] for s in rf["steps"]]
        check(step_names == ["files", "hosts", "ca", "user.bin", "server", "task"],
              "repair steps: " + str(step_names))
        check(all(s["ok"] for s in rf["steps"]), "all repair steps ok")
        check(core.load_settings().get("crack.repair_requested") == 0, "repair flag cleared")
        check(core.hosts_check(env.hosts)["ok"] and env.ca_state["ok"] and env.srv["running"],
              "repair fixed hosts/ca/server")
        check(env.ca_state["machine"] and env.ca_state["user"] and (True, "both") in env.ca_calls,
              "full_repair re-trusts CA in both stores: " + str(env.ca_calls))
        check(core.user_bin_status()["ok"], "repair wrote user.bin")
        with open(ap.AGENT_MEMORY_FILE, encoding="utf-8") as f:
            mem = json.load(f)
        check(mem["cases"] == {} and mem["history"] == [], "repair cleared agent memory")
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            ag = json.load(f)
        check(ag["status"] == "ok" and ag["summary"] == "all good",
              "agent tick ran after repair: " + str(ag.get("status")))
        with open(os.path.join(env.cfg, "potassium-diagnose.json"), encoding="utf-8") as f:
            dg = json.load(f)
        check(dg["ok"] and any(i["id"] == "hosts" and i["ok"] for i in dg["items"]), "repair wrote diagnose")
        with open(ap.LOG, "w", encoding="utf-8") as f:
            for i in range(30):
                f.write("line %d\n" % i)
        core.update_settings(**{"crack.diagnose_requested": 222})
        check(ap.handle_requests(env.pot, state) is False, "diagnose does not exit")
        check(core.load_settings().get("crack.diagnose_requested") == 0, "diagnose flag cleared")
        with open(os.path.join(env.cfg, "potassium-diagnose.json"), encoding="utf-8") as f:
            dg = json.load(f)
        check(dg["version"] == core.CRACK_VERSION and dg["checks"]["hosts"] and dg["checks"]["server"],
              "diagnose snapshot")
        check(dg["ca"]["ok"] and dg["ca"]["user"] and dg["ca"]["machine"]
              and "CurrentUser" in dg["ca"]["detail"] and "LocalMachine" in dg["ca"]["detail"],
              "diagnose reports both CA stores: " + str(dg.get("ca")))
        check(dg["heartbeat"]["age"] is not None and dg["heartbeat"]["alive"], "diagnose heartbeat age")
        check(dg["agent"]["summary"] == "all good" and dg["server"]["pid"] == 5150 and dg["server"]["port"] == 443,
              "diagnose agent and server info")
        check("POTASSIUM-CRACK" in dg["hosts_block"]
              and "127.0.0.1 auth-3430394859384.potassium.pro" in dg["hosts_block"], "diagnose hosts block text")
        check(len(dg["log_tail"]) == 20 and any(l == "line 29" for l in dg["log_tail"]),
              "diagnose last 20 log lines")
        core.update_settings(**{"crack.agent_run_requested": 333})
        ts_before = os.path.getmtime(core.AGENT_FILE)
        time.sleep(0.02)
        check(ap.handle_requests(env.pot, state) is False, "agent_run does not exit")
        check(core.load_settings().get("crack.agent_run_requested") == 0, "agent_run flag cleared")
        check(os.path.getmtime(core.AGENT_FILE) >= ts_before, "agent report rewritten")
        core.update_settings(**{"crack.start_watcher_requested": 444})
        check(ap.handle_requests(env.pot, state) is False, "start_watcher does not exit")
        check(core.load_settings().get("crack.start_watcher_requested") == 0, "start_watcher flag cleared")
        with open(ap.LOG, encoding="utf-8") as f:
            check("start watcher requested" in f.read(), "start watcher ack logged")
        ap.UPDATE_MANIFEST = "https://example.invalid/manifest"
        ap._download = lambda url, timeout=60: json.dumps({"version": "9.9.9", "files": {}}).encode()
        core.update_settings(**{"crack.update_check_requested": 555})
        check(ap.handle_requests(env.pot, state) is False, "update_check does not exit")
        check(core.load_settings().get("crack.update_check_requested") == 0, "update_check flag cleared")
        with open(os.path.join(env.cfg, "potassium-update-check.json"), encoding="utf-8") as f:
            uc = json.load(f)
        check(uc["ok"] and uc["latest"] == "9.9.9" and uc["update_available"],
              "update check file online: " + json.dumps(uc))
        check(state.get("latest") == "9.9.9" and state.get("latest_ts", 0) > 0, "update state latest set")
        ap._download = lambda url, timeout=60: (_ for _ in ()).throw(OSError("offline"))
        core.update_settings(**{"crack.update_check_requested": 556})
        check(ap.handle_requests(env.pot, state) is False, "offline update_check does not exit")
        with open(os.path.join(env.cfg, "potassium-update-check.json"), encoding="utf-8") as f:
            uc2 = json.load(f)
        check(not uc2["ok"] and "offline" in uc2["error"], "update check file offline: " + json.dumps(uc2))
        reg = FakeWinreg(values={(core.WEBVIEW2_POLICY_KEY, core.WEBVIEW2_POLICY_APP): core.WEBVIEW2_POLICY_ARGS},
                         keys=[core.WEBVIEW2_POLICY_KEY])
        ap.WINREG = reg
        core.update_settings(**{"crack.uninstall_requested": 999, "crack.diagnose_requested": 1,
                                "crack.agent_run_requested": 2, "crack.update_check_requested": 3})
        check(ap.handle_requests(env.pot, state) is True, "uninstall exits watcher")
        check((core.WEBVIEW2_POLICY_KEY, core.WEBVIEW2_POLICY_APP) not in reg.values,
              "uninstall removes webview2 policy")
        check(any(c[0] == "delete" for c in reg.calls), "webview2 delete called")
        st = core.load_settings()
        check(all(not st.get(k) for k in ap.REQUEST_KEYS), "uninstall clears all request keys: " + str(st))
        check(st.get("crack.restored") is True, "uninstall sets restored")
        check(any(c[:3] == ["schtasks", "/Delete", "/TN"] for c in calls), "uninstall deletes task")
        pid_file = os.path.join(env.cfg, "potassium-panel.pid")
        with open(pid_file, "w", encoding="utf-8") as f:
            json.dump({"pid": 4321}, f)
        saved_pid = (core.pid_alive, core.pid_name, core._run_hidden)
        hidden_calls = []
        try:
            core.pid_alive = lambda pid: int(pid) == 4321
            core.pid_name = lambda pid: "pythonw.exe"
            core._run_hidden = lambda cmd, timeout=60: (hidden_calls.append(list(cmd)) or (0, ""))
            res = ap.stop_panel_bridge()
            check(res["stopped"] and hidden_calls and hidden_calls[0][:2] == ["taskkill", "/PID"],
                  "bridge stopped via taskkill")
            check(not os.path.exists(pid_file), "panel pid file removed")
        finally:
            core.pid_alive, core.pid_name, core._run_hidden = saved_pid
    finally:
        ap._schtasks, core.setup_task_watcher, ap.WINREG, ap.UPDATE_MANIFEST, ap._download, ap.full_repair = saved
        env.close()


def test_patcher_status():
    with tempfile.TemporaryDirectory(prefix="pot_test_pstatus_") as td:
        pdir = os.path.join(HERE, "patcher")
        if pdir not in sys.path:
            sys.path.insert(0, pdir)
        import importlib
        pp = importlib.import_module("PotassiumPatcher")
        pot = os.path.join(td, "PotassiumDir")
        os.makedirs(os.path.join(pot, "bin"))
        contents = {}
        for rel in core.REQUIRED_FILES:
            data = ("patched " + rel).encode()
            with open(core.rel_path(pot, rel), "wb") as f:
                f.write(data)
            contents[rel] = core.sha256(data)
        local = os.path.join(td, "Local", "Potassium")
        crack = os.path.join(local, "Crack")
        cfg = os.path.join(local, "Config")
        os.makedirs(crack)
        os.makedirs(cfg)
        new_dll = b"self updated dll"
        new_sha = core.sha256(new_dll)
        with open(core.rel_path(pot, "bin/Potassium.dll"), "wb") as f:
            f.write(new_dll)
        with open(os.path.join(crack, "hashes.json"), "w", encoding="utf-8") as f:
            json.dump({"files": {
                rel: {"sha256": contents[rel], "size": 1,
                      "accepted": ([contents[rel], new_sha] if rel == "bin/Potassium.dll" else [contents[rel]])}
                for rel in core.REQUIRED_FILES}}, f)
        hosts = os.path.join(td, "hosts")
        with open(hosts, "w", encoding="utf-8") as f:
            f.write("127.0.0.1 localhost\n" + core.hosts_apply_text("", True)[0])
        appdata = os.path.join(td, "appdata")
        os.makedirs(appdata)
        user_bin = os.path.join(appdata, "user.bin")
        with open(user_bin, "w", encoding="utf-8") as f:
            json.dump({"jwt": core.fake_jwt("local"), "username": "local"}, f)
        watch = os.path.join(cfg, "potassium-crack-watch.json")
        with open(watch, "w", encoding="utf-8") as f:
            json.dump({"version": core.CRACK_VERSION, "ts": time.time(), "patched": True}, f)
        attrs = ("POT_LOCAL_DIR", "CONFIG_DIR", "WATCH_FILE", "AGENT_FILE", "CRACK_SETTINGS_FILE", "SETTINGS_FILE",
                 "PID_FILE", "HOSTS_FILE", "BACKUP_DIR", "USER_BIN", "APP_DATA_DIR", "CA_CERT", "ca_cert_path",
                 "ca_trusted", "server_status", "file_version", "LIVE_HASHES_FILE", "REPO_DIR", "SERVER_SCRIPT",
                 "HASHES_FILE", "fetch_live_hashes")
        saved = {a: getattr(core, a) for a in attrs}
        try:
            core.POT_LOCAL_DIR = local
            core.CONFIG_DIR = cfg
            core.WATCH_FILE = watch
            core.AGENT_FILE = os.path.join(cfg, "potassium-crack-agent.json")
            core.CRACK_SETTINGS_FILE = os.path.join(cfg, "potassium-crack-settings.json")
            core.SETTINGS_FILE = os.path.join(local, "settings.json")
            core.PID_FILE = os.path.join(cfg, "potassium-authsrv.pid")
            core.HOSTS_FILE = hosts
            core.BACKUP_DIR = os.path.join(td, "Backups")
            core.USER_BIN = user_bin
            core.APP_DATA_DIR = appdata
            core.CA_CERT = ""
            core.LIVE_HASHES_FILE = os.path.join(cfg, "potassium-live-hashes.json")
            core.fetch_live_hashes = lambda timeout=3, urls=None: {}
            core.ca_cert_path = lambda: os.path.join(crack, "ca.crt")
            core.file_version = lambda p: None
            core.ca_trusted = lambda cert_path=None: {"ok": True, "machine": True, "user": True,
                                                      "thumbprint": "A" * 40, "cert": cert_path,
                                                      "detail": "trusted in CurrentUser + LocalMachine Root",
                                                      "hint": ""}
            core.server_status = lambda **kw: {"running": True, "pid": 4242, "version": core.CRACK_VERSION,
                                               "port": 443, "pid_alive": True, "listening": True,
                                               "pid_file": kw.get("pid_file") or core.PID_FILE, "ts": time.time()}
            patched, lines = pp.status_lines(pot)
            text = "\n".join(lines)
            check(patched and "OVERALL   : PATCHED" in text, "patcher status self-updated patched: " + text)
            cline = [l for l in lines if l.strip().startswith("ca")][0]
            check("trusted in CurrentUser + LocalMachine Root" in cline,
                  "patcher status ca shows both stores: " + cline)
            hline = [l for l in lines if l.strip().startswith("hashes")][0]
            check(": ok" in hline and "ok (self-updated)" in hline and "bin/Potassium.dll" in hline,
                  "patcher status self-updated line: " + hline)
            with open(core.rel_path(pot, "bin/Decompiler.exe"), "wb") as f:
                f.write(b"unknown change")
            patched2, lines2 = pp.status_lines(pot)
            text2 = "\n".join(lines2)
            hline2 = [l for l in lines2 if l.strip().startswith("hashes")][0]
            check(not patched2 and "NOT PATCHED" in text2 and ": fail" in hline2 and "changed:" in hline2,
                  "patcher status unknown change fails: " + hline2)
        finally:
            for a, v in saved.items():
                setattr(core, a, v)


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
            ff_blob = b"# new fflags\n"
            manifest3 = {"version": "0.2.1", "files": {"fflags_presets.py": {
                "sha256": core.sha256(ff_blob), "url": "https://example.invalid/fflags_presets.py"}}}
            ap.UPDATE_FILES = ("fflags_presets.py",)
            ap.UPDATE_MANIFEST = "https://example.invalid/manifest3"
            ap._download = lambda url, timeout=60: {
                "https://example.invalid/manifest3": json.dumps(manifest3).encode(),
                "https://example.invalid/fflags_presets.py": ff_blob,
            }[url]
            with open(ap.VERSION_FILE, "w", encoding="utf-8") as f:
                json.dump({"version": "0.2.0"}, f)
            state5 = ap.self_update({"update_check": 0})
            check(state5.get("restart_panel") is True and state5.get("restart") is True
                  and not state5.get("restart_server"), "fflags_presets change restarts panel and watcher")
            with open(os.path.join(td, "fflags_presets.py"), "rb") as f:
                check(f.read() == ff_blob, "fflags_presets downloaded")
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
    check(v["version"] in ("0.2.1", core.CRACK_VERSION),
          "version.json version matches core or last release before rebuild")
    for name in ap.UPDATE_FILES:
        check(name in v["files"], "version.json lists " + name)
        check("sha256" in v["files"][name] and "url" in v["files"][name], "version.json entry shape " + name)
    with open(os.path.join(HERE, "notes_v0.2.3.md"), encoding="utf-8") as f:
        notes = f.read()
    for marker in ("v0.2.3", "Potassium", "CurrentUser", "LocalMachine", "Root", "uninstall",
                   "Auth safety guard", "handshake", "In-app panel", "Self-update hashes"):
        check(marker in notes, "notes marker: " + marker)
    with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
        rd = f.read()
    for marker in ["How it works", "Install (Installer)", "Arreglar", "Auto-update", "Auto-repair and Crack Agent",
                   "Crack panel", "Restore original and Uninstall", "FAQ", "Notes", "POTASSIUM-CRACK", "127.0.0.1",
                   "certutil", "Potassium 2.7.x", "tests.py", "In-app panel", "panel_bridge.py",
                   "Self-update hashes", "0.2.3", "Auth safety guard", "potassium-auth-verified.json",
                   "potassium-auth-error.json", "Not verified", "attach_blocked", "hidden test", "auth_error",
                   "LocalMachine Root", "certstore.py"]:
        check(marker in rd, "readme marker: " + marker)
    check(os.path.isfile(os.path.join(HERE, "panel_bridge.py")) and os.path.isfile(os.path.join(HERE, "panel.js")),
          "panel files in repo")
    with open(os.path.join(HERE, "hashes.json"), encoding="utf-8") as f:
        h = json.load(f)
    check(set(h["files"].keys()) == set(core.REQUIRED_FILES), "hashes.json files keys")
    for rel, info in h["files"].items():
        check(len(info["sha256"]) == 64 and info["size"] > 0, "hashes.json entry " + rel)
        check(info.get("accepted") and info["accepted"][0] == info["sha256"], "hashes.json accepted first " + rel)
    check("dedadd6f3eb1e3eaa5294aa22ff277c05d29ed7790e2f57a99cc9ebcd9c864dc"
          in h["files"]["bin/Potassium.dll"]["accepted"], "live dll hash accepted")
    check("11a4484cb379c3f95b53594e33c114e8e0537f70767b0e564857b38ec94a3b56"
          in h["files"]["bin/Potassium.exe"]["accepted"], "live exe hash accepted")
    check("9ea5635566d489d7b18d84e7ac7a882b56c79248564b79af29a63d3a3b478a61" in h["known"]
          and "eb49692a22b6d911baba253804fc6cb6ed44f957c6820fd990dc4d079ffb40ad" in h["known"],
          "hashes.json known list")
    check(h["meta"]["crack"] in ("0.2.1", core.CRACK_VERSION),
          "hashes.json meta crack version or last release before rebuild")
    exp = core.load_expected_hashes(os.path.join(HERE, "hashes.json"))
    check(exp["Potassium.exe"]["sha256"] == h["files"]["Potassium.exe"]["sha256"], "hashes.json parses")


def test_ca_stores():
    with tempfile.TemporaryDirectory(prefix="pot_test_ca_") as td:
        der = b"\x30\x82" + bytes(range(40))
        cert = os.path.join(td, "ca.crt")
        with open(cert, "w", encoding="utf-8") as f:
            f.write("-----BEGIN CERTIFICATE-----\n" + base64.b64encode(der).decode() + "\n-----END CERTIFICATE-----\n")
        tp = core.cert_thumbprint(cert)
        state = {"user": False, "machine": False}
        calls = []

        class FakeStoreMod:
            def __init__(self):
                self.mode = {}

            def add_to_user_root(self, pem, expect_thumb=None):
                calls.append(["add_user"])
                state["user"] = True
                return tp

            def add_to_machine_root(self, pem, expect_thumb=None):
                calls.append(["add_machine"])
                if self.mode.get("machine_add") is not None:
                    raise self.mode["machine_add"]
                state["machine"] = True
                return tp

            def remove_from_user_root(self, thumbprint):
                calls.append(["remove_user", thumbprint])
                state["user"] = False
                return 1

            def remove_from_machine_root(self, thumbprint):
                calls.append(["remove_machine", thumbprint])
                if self.mode.get("machine_remove") is not None:
                    raise self.mode["machine_remove"]
                state["machine"] = False
                return 1

        mod = FakeStoreMod()
        saved = (core.cert_in_store, core._certstore_module, core.certutil, core.ca_cert_path, core.CA_CERT)
        certutil_calls = []

        def fake_in_store(user, thumb):
            return bool(state["user" if user else "machine"])

        def fake_certutil(args, timeout=60):
            certutil_calls.append(list(args))
            return 0, "ok"

        try:
            core.cert_in_store = fake_in_store
            core._certstore_module = lambda: mod
            core.certutil = fake_certutil
            core.ca_cert_path = lambda: cert
            core.CA_CERT = cert
            r = core.ca_trusted(cert)
            check(not r["ok"] and not r["machine"] and not r["user"], "ca_trusted empty not ok")
            check(r["hint"] == core.MACHINE_ROOT_HINT, "hint when machine missing: " + str(r))
            check("CA not trusted in LocalMachine Root (run Repair as admin)" in r["detail"],
                  "detail hint when empty")
            state.update({"user": True, "machine": False})
            r = core.ca_trusted(cert)
            check(not r["ok"] and r["user"] and not r["machine"], "user only not ok")
            check(r["hint"] == "CA not trusted in LocalMachine Root (run Repair as admin)", "user only hint")
            check("trusted in CurrentUser Root only" in r["detail"], "user only detail")
            state.update({"user": False, "machine": True})
            r = core.ca_trusted(cert)
            check(not r["ok"] and r["machine"] and not r["user"], "machine only not ok")
            check("CurrentUser Root" in r["detail"], "machine only detail")
            state.update({"user": True, "machine": True})
            r = core.ca_trusted(cert)
            check(r["ok"] and r["machine"] and r["user"]
                  and r["detail"] == "trusted in CurrentUser + LocalMachine Root"
                  and r["hint"] == "", "both stores trusted: " + str(r))
            state.update({"user": False, "machine": False})
            calls.clear()
            r = core.ca_trust(True, cert_path=cert)
            check(r["ok"] and r["user"] and r["machine"], "ca_trust adds both: " + str(r))
            check(["add_user"] in calls and ["add_machine"] in calls, "machine + user add called: " + str(calls))
            check(not certutil_calls, "certutil not called when CryptoAPI works: " + str(certutil_calls))
            calls.clear()
            r = core.ca_trust(True, cert_path=cert)
            check(r["ok"] and calls == [], "already trusted skips adds: " + str(calls))
            calls.clear()
            r = core.ca_trust(False, cert_path=cert)
            check(r["ok"] and not r["user"] and not r["machine"], "ca_trust removes both: " + str(r))
            check(["remove_user", tp] in calls and ["remove_machine", tp] in calls,
                  "machine + user remove called: " + str(calls))
            check("removed from CurrentUser + LocalMachine Root" in r["detail"],
                  "remove detail both: " + r["detail"])
            state.update({"user": False, "machine": False})
            calls.clear()
            mod.mode["machine_add"] = OSError(5, "access denied")
            r = core.ca_trust(True, cert_path=cert)
            check(not r["ok"] and r["user"] and not r["machine"], "machine add failure handled: " + str(r))
            check(["add_user"] in calls and ["add_machine"] in calls, "user add still called after machine failure")
            check("CA not trusted in LocalMachine Root (run Repair as admin)" in r["detail"],
                  "machine add failure detail")
            check(r["hint"] == core.MACHINE_ROOT_HINT, "machine add failure hint")
            check("machine" in r["errors"], "machine error recorded")
            mod.mode["machine_add"] = None
            state.update({"user": True, "machine": True})
            calls.clear()
            mod.mode["machine_remove"] = OSError(5, "access denied")
            r = core.ca_trust(False, cert_path=cert)
            check(not r["ok"] and not r["user"] and r["machine"], "machine remove failure reported: " + str(r))
            check(r["removed"] == {"user": True, "machine": False} and r["left"] == ["LocalMachine Root"],
                  "removed/left fields")
            check("still in LocalMachine Root (run as admin)" in r["detail"], "machine remove detail")
            mod.mode["machine_remove"] = None
        finally:
            (core.cert_in_store, core._certstore_module, core.certutil, core.ca_cert_path, core.CA_CERT) = saved
    env = FakeEnv()
    try:
        core.hosts_block(True, path=env.hosts, backup_dir=env.backups, flush=False)
        saved_trust = core.ca_trust
        try:
            core.ca_trust = lambda enable=True, cert_path=None, stores="both": {
                "ok": False, "user": False, "machine": True,
                "detail": "removed from CurrentUser Root; still in LocalMachine Root (run as admin)"}
            res = ap.restore_original(env.pot)
            check(res["ok"], "restore ok when only machine Root left: " + str(res["steps"]))
            check(any("still in LocalMachine Root" in s for s in res["steps"]),
                  "restore reports machine Root left")
        finally:
            core.ca_trust = saved_trust
    finally:
        env.close()


def test_auth_verified_core():
    with tempfile.TemporaryDirectory(prefix="pot_test_authv_") as td:
        pot = os.path.join(td, "PotassiumDir")
        cfg = os.path.join(td, "Config")
        os.makedirs(os.path.join(pot, "bin"))
        os.makedirs(cfg)
        dll = os.path.join(pot, "bin", "Potassium.dll")
        with open(dll, "wb") as f:
            f.write(b"dll v1")
        sha1 = core.sha256(b"dll v1")
        st = core.auth_verified_state(pot, cfg)
        check(not st["ok"] and "not verified" in st["reason"], "missing verified file is not ok")
        data = core.set_auth_verified(pot, cfg, by="test", reason="unit")
        check(data["ok"] and data["dll_sha"] == sha1 and data["by"] == "test" and data["ts"] > 0, "set fields")
        with open(core.auth_verified_path(cfg), encoding="utf-8") as f:
            raw = json.load(f)
        check(raw["ok"] is True and raw["dll_sha"] == sha1 and raw["by"] == "test" and raw["reason"] == "unit",
              "verified file schema")
        st = core.auth_verified_state(pot, cfg)
        check(st["ok"] and "test" in st["reason"] and st["dll_sha"] == sha1, "verified ok with matching sha")
        with open(dll, "wb") as f:
            f.write(b"dll v2")
        st = core.auth_verified_state(pot, cfg)
        check(not st["ok"] and "changed" in st["reason"], "sha mismatch invalidates: " + str(st))
        with open(dll, "wb") as f:
            f.write(b"dll v1")
        check(core.auth_verified_state(pot, cfg)["ok"], "matching sha ok again")
        with open(core.auth_verified_path(cfg), "w", encoding="utf-8") as f:
            json.dump({"ok": True, "ts": 1, "dll_sha": sha1, "by": "direct-test", "reason": "unit"}, f)
        st = core.auth_verified_state(pot, cfg)
        check(not st["ok"] and "not verified" in st["reason"], "direct-test marker is not verified: " + str(st))
        core.set_auth_verified(pot, cfg, by="test", reason="unit")
        core.clear_auth_verified(pot, cfg, reason="auth error code 1")
        st = core.auth_verified_state(pot, cfg)
        check(not st["ok"] and st["reason"] == "auth error code 1", "clear sets reason")
        with open(core.auth_verified_path(cfg), encoding="utf-8") as f:
            raw = json.load(f)
        check(raw["ok"] is False and raw["reason"] == "auth error code 1" and raw["dll_sha"] == sha1,
              "cleared file schema")
        with open(core.auth_verified_path(cfg), "w", encoding="utf-8") as f:
            f.write("{bad json")
        check(not core.auth_verified_state(pot, cfg)["ok"], "bad json not ok")
        core.set_auth_verified(pot, cfg, by="test")
        os.remove(dll)
        st = core.auth_verified_state(pot, cfg)
        check(not st["ok"] and "not found" in st["reason"], "missing dll not ok")
        err = core.set_auth_error(cfg, 1)
        check(err["code"] == 1 and err["text"] == "Unauthorized", "set auth error text")
        check(core.auth_error(cfg)["code"] == 1, "read auth error")
        check(core.clear_auth_error(cfg) and core.auth_error(cfg) is None, "clear auth error")
        check(core.AUTH_ERROR_TEXT[7] == "Unknown error" and core.AUTH_ERROR_TEXT[9] == "Internal Error 1",
              "core error table")


def test_wss_auth_guard():
    import asyncio
    from pathlib import Path
    import wss_auth
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    check(wss_auth.AUTH_ERROR_TEXT == core.AUTH_ERROR_TEXT, "wss error table matches core")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    static_key = os.urandom(32)
    payload = b"local-test-payload"

    class FakeRequest:
        def __init__(self):
            self.headers = {"Authorization": "Bearer local.token"}
            self.path = "/"

    class FakeWS:
        def __init__(self, mode):
            self.remote_address = ("127.0.0.1", 50000)
            self.request = FakeRequest()
            self.sent = []
            self.close_code = None
            self.close_reason = None
            self.mode = mode
            self.session_key = b"S" * 32

        async def send(self, text):
            self.sent.append(text)

        async def recv(self):
            obj = json.loads(self.sent[-1])
            if "message" not in obj:
                if self.mode == "bad_step2":
                    return wss_auth.encode_json({"type": wss_auth.TYPE_CLIENT_RSA, "data": {}})
                pub = serialization.load_der_public_key(wss_auth.b64d(obj["data"]["g"]))
                cipher = pub.encrypt(self.session_key, padding.OAEP(
                    mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
                return wss_auth.encode_json({"type": wss_auth.TYPE_CLIENT_RSA, "data": {"g": wss_auth.b64e(cipher)}})
            plain = wss_auth.decrypt_envelope(self.session_key, obj)
            msg = json.loads(plain.decode("utf-8"))
            mtype = msg.get("type")
            data = msg.get("data") or {}
            if mtype == wss_auth.TYPE_SERVER_NONCE:
                if self.mode == "exception_step4":
                    raise RuntimeError("boom")
                if self.mode == "unexpected_step4":
                    return wss_auth.encode_json(wss_auth.encrypt_envelope(
                        self.session_key, wss_auth.encode_json(
                            {"type": wss_auth.TYPE_CLIENT_KEEPALIVE_ACK, "data": {}}).encode()))
                ident = "0123456789ABCDEF0123456789ABCD"
                reply = {"type": wss_auth.TYPE_CLIENT_IDENTIFIER,
                         "data": {"identifier": ident, "nonce": data.get("n")}}
                return wss_auth.encode_json(wss_auth.encrypt_envelope(
                    self.session_key, wss_auth.encode_json(reply).encode()))
            if mtype == wss_auth.TYPE_SERVER_CHALLENGE:
                op = data.get("a")
                b = int(data.get("b"))
                c = int(data.get("c"))
                packed = int(data.get("d"))
                divisor = packed & 0x7FF
                xor_mask = (packed >> 11) & 0x3FF
                offset = (packed >> 21) & 0x3FF
                lhs = (((b // divisor) - xor_mask) ^ offset) & wss_auth.MASK64
                rhs = (((c // divisor) ^ xor_mask) - offset) & wss_auth.MASK64
                if op == wss_auth.OP_ADD:
                    res = (rhs + lhs) & wss_auth.MASK64
                elif op == wss_auth.OP_SUB:
                    res = (lhs - rhs) & wss_auth.MASK64
                elif op == wss_auth.OP_MUL:
                    res = (rhs * lhs) & wss_auth.MASK64
                else:
                    res = 0
                if self.mode == "bad_answer":
                    res ^= 1
                if res >= (1 << 63):
                    res -= 1 << 64
                return wss_auth.encode_json(wss_auth.encrypt_envelope(
                    self.session_key, wss_auth.encode_json(
                        {"type": wss_auth.TYPE_CLIENT_ANSWER, "data": {"a": res}}).encode()))
            if mtype == wss_auth.TYPE_SERVER_KEEPALIVE:
                return wss_auth.encode_json(wss_auth.encrypt_envelope(
                    self.session_key, wss_auth.encode_json(
                        {"type": wss_auth.TYPE_CLIENT_KEEPALIVE_ACK, "data": {}}).encode()))
            if mtype == wss_auth.TYPE_SERVER_UNLOCK:
                raise wss_auth.ConnectionClosed(None, None)
            raise AssertionError("unexpected server type: %r" % (mtype,))

        async def close(self, code=1000, reason=""):
            self.close_code = code
            self.close_reason = reason

    async def run_case(mode):
        with tempfile.TemporaryDirectory(prefix="pot_test_wss_") as td:
            lp = Path(td) / ("wss_%s.log" % mode)
            slog = wss_auth.StepLog(lp, echo=False)
            server = wss_auth.AuthServer(key, static_key, payload, slog, 5.0, 2.0)
            ws = FakeWS(mode)
            await asyncio.wait_for(server.handle(ws), timeout=10)
            slog.close()
            return ws, lp.read_text(encoding="utf-8")

    def envelope(ws):
        obj = json.loads(ws.sent[-1])
        if "message" in obj:
            return json.loads(wss_auth.decrypt_envelope(ws.session_key, obj).decode("utf-8")), True
        return obj, False

    ws, logtxt = asyncio.run(run_case("ok"))
    msg, enc = envelope(ws)
    check(enc and msg["type"] == wss_auth.TYPE_SERVER_UNLOCK, "unlock encrypted under session key")
    inner = msg["data"]["a"]
    check(wss_auth.decrypt_envelope(static_key, inner) == payload, "unlock payload decrypts with static key")
    check(ws.close_code is None, "no close on success")
    check("auth_complete=1" in logtxt and "auth ok step=unlock conn=1" in logtxt, "auth ok log line: " + logtxt)
    check("error_code=" not in logtxt, "no error_code on success")

    ws, logtxt = asyncio.run(run_case("bad_answer"))
    msg, enc = envelope(ws)
    check(enc and msg == {"type": wss_auth.TYPE_SERVER_ERROR, "data": {"0": 1}}, "bad answer encrypted error 1")
    check(ws.close_code == 1000 and ws.close_reason == "auth error", "bad answer close 1000: %r" % ws.close_code)
    check("error code=1 error_code=1" in logtxt and "error_code=1" in logtxt, "error_code logged")
    check("close code=1000" in logtxt and "1011" not in logtxt, "close 1000 logged")
    check("auth ok" not in logtxt, "no auth ok on error")

    ws, logtxt = asyncio.run(run_case("bad_step2"))
    msg, enc = envelope(ws)
    check(not enc and msg.get("iv") == "" and msg.get("type") == wss_auth.TYPE_SERVER_ERROR
          and msg.get("data") == {"0": 2}, "step 2 error uses plaintext fallback: " + str(msg))
    check(ws.close_code == 1000, "bad step2 close 1000")
    check("error_code=2" in logtxt, "step2 error_code logged")

    ws, logtxt = asyncio.run(run_case("unexpected_step4"))
    msg, enc = envelope(ws)
    check(enc and msg == {"type": wss_auth.TYPE_SERVER_ERROR, "data": {"0": 7}}, "step 4 encrypted error 7")
    check(ws.close_code == 1000, "step 4 close 1000")
    check("error_code=7" in logtxt, "step4 error_code logged")

    ws, logtxt = asyncio.run(run_case("exception_step4"))
    msg, enc = envelope(ws)
    check(enc and msg == {"type": wss_auth.TYPE_SERVER_ERROR, "data": {"0": 9}}, "exception encrypted error 9")
    check(ws.close_code == 1000, "exception close 1000 (not 1011)")
    check("exception type=RuntimeError error_code=9" in logtxt and "1011" not in logtxt, "exception logged")


def test_watcher_auth_log():
    env = FakeEnv()
    try:
        core.hosts_block(True, path=env.hosts, backup_dir=env.backups, flush=False)
        env.ca_state = {"ok": True, "machine": True, "user": True}
        env.srv.update({"running": True, "version": core.CRACK_VERSION, "pid": 77})
        core.write_user_bin()
        crack = os.path.join(env.root, "Crack")
        os.makedirs(crack, exist_ok=True)
        wlog = os.path.join(crack, "wss.log")
        with open(wlog, "w", encoding="utf-8") as f:
            f.write("2026-12-30T00:00:00.000Z [-] listening host=127.0.0.1 port=18444\n")
        state = {"pot_dir": env.pot}
        check(ap._wss_log_path() == wlog, "wss log path in Crack: " + ap._wss_log_path())
        state = ap.watch_wss_log(state, env.pot)
        check(not core.auth_verified_state(env.pot, env.cfg)["ok"], "no auth ok yet -> not verified")
        check(state["auth_verified"] is False, "state auth_verified false")
        with open(wlog, "a", encoding="utf-8") as f:
            f.write("2026-12-30T00:00:01.000Z [1] send step=9 type=15b53ac15e2ecee0 encrypted=1\n")
            f.write("2026-12-30T00:00:01.001Z [1] auth_complete=1\n")
            f.write("2026-12-30T00:00:01.002Z [1] auth ok step=unlock conn=1\n")
        state = ap.watch_wss_log(state, env.pot)
        st = core.auth_verified_state(env.pot, env.cfg)
        check(st["ok"] and st.get("by") == "live" and st.get("dll_sha") == env.contents["bin/Potassium.dll"],
              "auth ok verifies with current dll sha: " + str(st))
        check(state["auth_verified"] is True, "state verified after auth ok")
        check(not os.path.exists(core.auth_error_path(env.cfg)), "no error file after auth ok")
        with open(wlog, "a", encoding="utf-8") as f:
            f.write("2026-12-30T00:00:02.000Z [2] error code=1 error_code=1 reason=wrong_answer\n")
            f.write("2026-12-30T00:00:02.001Z [2] send type=7dfa34b818e3bda7 encrypted=1 error_code=1 plaintext_bytes=40\n")
        state = ap.watch_wss_log(state, env.pot)
        st = core.auth_verified_state(env.pot, env.cfg)
        check(not st["ok"] and st["reason"] == "auth error code 1", "auth error clears verified: " + str(st))
        check(state["auth_verified"] is False, "state false after error")
        err = core.auth_error(env.cfg)
        check(err and err["code"] == 1 and err["text"] == "Unauthorized" and err["ts"] > 0,
              "auth error file: " + str(err))
        with open(ap.LOG, encoding="utf-8") as f:
            logtxt = f.read()
        check(logtxt.count("AUTH ERROR code=1: attach disabled") == 1, "auth error logged once: " + logtxt[-300:])
        ap._write_heartbeat(env.pot, state)
        with open(core.WATCH_FILE, encoding="utf-8") as f:
            hb = json.load(f)
        check(hb.get("auth_verified") is False, "heartbeat auth_verified false")
        with open(wlog, "a", encoding="utf-8") as f:
            f.write("2026-12-30T00:00:03.000Z [3] auth ok step=unlock conn=3\n")
        state = ap.watch_wss_log(state, env.pot)
        check(core.auth_verified_state(env.pot, env.cfg)["ok"], "auth ok again verifies")
        check(not os.path.exists(core.auth_error_path(env.cfg)), "auth ok removes error file")
        check(state["auth_verified"] is True, "state verified again")
        ap._write_heartbeat(env.pot, state)
        with open(core.WATCH_FILE, encoding="utf-8") as f:
            check(json.load(f).get("auth_verified") is True, "heartbeat auth_verified true")
        partial = "2026-12-30T00:00:04.000Z [4] auth ok step=unl"
        with open(wlog, "a", encoding="utf-8") as f:
            f.write(partial)
        state = ap.watch_wss_log(state, env.pot)
        check(state["wss_log_offset"] == os.path.getsize(wlog) - len(partial), "partial line not consumed")
        with open(wlog, "a", encoding="utf-8") as f:
            f.write("ock conn=4\n")
        before = state["wss_log_offset"]
        state = ap.watch_wss_log(state, env.pot)
        check(state["wss_log_offset"] > before, "partial line completed and consumed")
        rep = core.verify(pot_dir=env.pot)
        state = ap.process_once(env.pot, state, report=rep)
        check(state.get("auth_verified") is True, "process_once stores auth_verified")
        with open(core.rel_path(env.pot, "bin/Potassium.dll"), "wb") as f:
            f.write(b"new dll")
        state = ap.watch_wss_log(state, env.pot)
        check(state["auth_verified"] is False and not core.auth_verified_state(env.pot, env.cfg)["ok"],
              "dll change invalidates")
        with open(wlog, "w", encoding="utf-8") as f:
            f.write("2026-12-30T00:00:05.000Z [5] auth ok step=unlock conn=5\n")
        state = ap.watch_wss_log(state, env.pot)
        check(core.auth_verified_state(env.pot, env.cfg)["ok"], "truncated log processed from start")
    finally:
        env.close()


def test_agent_auth_error():
    env = FakeEnv()
    try:
        core.hosts_block(True, path=env.hosts, backup_dir=env.backups, flush=False)
        env.ca_state = {"ok": True, "machine": True, "user": True}
        env.srv.update({"running": True, "version": core.CRACK_VERSION, "pid": 77})
        core.write_user_bin()
        core.set_auth_verified(env.pot, env.cfg, by="test")
        check(core.auth_verified_state(env.pot, env.cfg)["ok"], "verified before error")
        core.set_auth_error(env.cfg, 1)
        state = {"pot_dir": env.pot}
        state = ap.agent_tick(state, force=True)
        st = core.auth_verified_state(env.pot, env.cfg)
        check(not st["ok"] and st["reason"] == "auth error code 1", "agent disabled attach: " + str(st))
        check(state.get("auth_verified") is False, "state auth_verified false")
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            rep = json.load(f)
        check(rep["status"] == "fixed" and rep["fixed"] and rep["fixed"][0]["id"] == "auth_error"
              and rep["fixed"][0]["fix"] == "disable_attach", "agent fixed auth_error: " + json.dumps(rep["fixed"]))
        with open(ap.LOG, encoding="utf-8") as f:
            check("AGENT FIXED auth_error" in f.read(), "agent fix logged")
        state["agent_check"] = 0
        state = ap.agent_tick(state, force=True)
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            rep2 = json.load(f)
        check(rep2["status"] == "warn" and any(c["id"] == "auth_error" and c["state"] == "warn"
                                              and "attach disabled" in c["detail"] for c in rep2["cases"]),
              "second tick warns, no loop: " + json.dumps(rep2["cases"]))
        check(rep2["fixed"] == [], "agent does not loop fixing")
        check(not core.auth_verified_state(env.pot, env.cfg)["ok"], "agent never re-enables attach")
        check(core.auth_error(env.cfg) is not None, "agent keeps error file")
        core.update_settings(**{"crack.auto_repair": False})
        core.set_auth_verified(env.pot, env.cfg, by="test")
        state["agent_check"] = 0
        state = ap.agent_tick(state, force=False)
        check(not core.auth_verified_state(env.pot, env.cfg)["ok"], "agent disables attach with auto-repair off")
        core.update_settings(**{"crack.auto_repair": True})
        core.clear_auth_error(env.cfg)
        core.set_auth_verified(env.pot, env.cfg, by="live")
        state["agent_check"] = 0
        state = ap.agent_tick(state, force=False)
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            rep3 = json.load(f)
        check(rep3["status"] == "ok" and rep3["cases"] == [], "no auth error -> agent ok")
        check(core.auth_verified_state(env.pot, env.cfg)["ok"], "auth stays verified after agent ok")
    finally:
        env.close()


def test_auth_guard_panel():
    import panel_bridge as pb
    guard = pb.GUARD_JS
    for marker in ("__TAURI_INTERNALS__", "__TAURI__", "invoke", "__PC_AUTH_OK", "__PC_ATTACH_BLOCKED__",
                   "__PC_AUTO_BLOCKED__", "Promise.reject", "isAttach", "isAuto", "attach", "auto_attach",
                   "inject", "attach_pid", "autoOff", "potassium.settings", "Auto attach", "guardedFetch",
                   "ipc" + chr(92) + ".localhost", "Tauri-Response", "__PC_GUARD_V3__"):
        check(marker in guard, "guard script marker: " + marker)
    check("repair_client" not in guard and "detach" not in guard, "guard must not block detach/repair_client")
    sync_js = pb.auth_sync_js(False)
    check("window.__PC_AUTH_OK=false" in sync_js and "__PC_ATTACH_BLOCKED__" in sync_js
          and "__PC_AUTO_BLOCKED__" in sync_js and pb.PRESENCE_JS in sync_js, "auth sync script")
    check("window.__PC_AUTH_OK=true" in pb.auth_sync_js(True), "auth sync true")
    node = shutil.which("node")
    if node:
        js = (
            "global.window = {};\n"
            "var clicked = 0;\n"
            "var fakeInput = { checked: true, click: function () { clicked += 1; this.checked = false; } };\n"
            "var fakeLabel = { textContent: 'Auto attach Inject into new Roblox clients automatically.', style: {},"
            " querySelector: function () { return fakeInput; } };\n"
            "global.localStorage = { data: { 'potassium.settings': JSON.stringify({ theme: 'dark', autoAttach: true }) },"
            " getItem: function (k) { return Object.prototype.hasOwnProperty.call(this.data, k) ? this.data[k] : null; },"
            " setItem: function (k, v) { this.data[k] = String(v); } };\n"
            "global.document = { querySelectorAll: function (sel) { return sel === 'label' ? [fakeLabel] : []; } };\n"
            "var realFetchCalls = [];\n"
            "window.fetch = function (url, init) { realFetchCalls.push([String(url), String(init && init.body)]);"
            " return Promise.resolve(new Response('\"real\"', { status: 200, headers: { 'Content-Type': 'application/json',"
            " 'Tauri-Response': 'ok' } })); };\n"
            "window.__TAURI_INTERNALS__ = { calls: [], invoke: function (cmd, args) { this.calls.push(cmd);"
            " return Promise.resolve('real:' + cmd); } };\n"
            "window.__TAURI__ = { invoke: function (cmd, args) { return window.__TAURI_INTERNALS__.invoke(cmd, args); } };\n"
            + guard + "\n"
            "(async function () {\n"
            "  var r = {};\n"
            "  function ipc(cmd, payload) { return window.fetch('http://ipc.localhost/' + cmd, { method: 'POST',"
            " body: JSON.stringify(payload || {}), headers: new Headers({ 'Content-Type': 'application/json' }) }); }\n"
            "  r.ready = !!window.__PC_GUARD_READY__;\n"
            "  r.auto_removed = await window.__TAURI_INTERNALS__.invoke('attach', { auto: true });\n"
            "  r.auto_removed2 = await window.__TAURI__.invoke('auto_attach', {});\n"
            "  try { await window.__TAURI__.invoke('attach_pid', { pid: 1 }); r.attach_pid = 'allowed'; }"
            " catch (e) { r.attach_pid = 'blocked'; }\n"
            "  try { await window.__TAURI__.invoke('attach', { auto: false }); r.attach = 'allowed'; }"
            " catch (e) { r.attach = 'blocked'; }\n"
            "  var fr = await ipc('attach', { auto: true });\n"
            "  r.fetch_auto = { tauri: fr.headers.get('Tauri-Response'), body: await fr.text() };\n"
            "  var fr2 = await ipc('attach', { auto: false });\n"
            "  r.fetch_blocked = { tauri: fr2.headers.get('Tauri-Response'), body: await fr2.json() };\n"
            "  r.detach = await window.__TAURI_INTERNALS__.invoke('detach', {});\n"
            "  r.repair = await window.__TAURI_INTERNALS__.invoke('repair_client', {});\n"
            "  r.calls_before = window.__TAURI_INTERNALS__.calls.slice();\n"
            "  r.blocked_before = window.__PC_ATTACH_BLOCKED__;\n"
            "  r.auto_before = window.__PC_AUTO_BLOCKED__;\n"
            "  r.real_before = realFetchCalls.length;\n"
            "  window.__PC_AUTH_OK = true;\n"
            "  r.auto_verified = await window.__TAURI_INTERNALS__.invoke('attach', { auto: true });\n"
            "  r.attach_ok = await window.__TAURI_INTERNALS__.invoke('attach', { auto: false });\n"
            "  var fr3 = await ipc('attach', { auto: false });\n"
            "  r.fetch_real = { tauri: fr3.headers.get('Tauri-Response'), body: await fr3.json() };\n"
            "  var fr4 = await ipc('attach', { auto: true });\n"
            "  r.fetch_auto_verified = { tauri: fr4.headers.get('Tauri-Response'), body: await fr4.text() };\n"
            "  r.real_after = realFetchCalls.slice();\n"
            "  r.calls_after = window.__TAURI_INTERNALS__.calls.slice();\n"
            "  r.auto_after = window.__PC_AUTO_BLOCKED__;\n"
            "  r.settings = JSON.parse(localStorage.getItem('potassium.settings'));\n"
            "  r.label_hidden = fakeLabel.style.display;\n"
            "  r.clicked = clicked;\n"
            "  console.log(JSON.stringify(r));\n"
            "  process.exit(0);\n"
            "})();\n"
        )
        r = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=60, creationflags=core.NO_WINDOW)
        check(r.returncode == 0, "node guard test rc=%s %s" % (r.returncode, (r.stderr or "")[:300]))
        out = json.loads((r.stdout or "{}").strip().splitlines()[-1])
        check(out["ready"] is True, "guard ready with fetch wrap: " + str(out))
        check(out["auto_removed"] is None and out["auto_removed2"] is None, "auto attach removed: " + str(out))
        check(out["attach"] == "blocked" and out["attach_pid"] == "blocked", "attach blocked when not verified: " + str(out))
        check(out["calls_before"] == ["detach", "repair_client"], "detach/repair allowed, attach/auto never invoked: " + str(out))
        check(out["fetch_auto"]["tauri"] == "ok" and out["fetch_auto"]["body"] == "null", "fetch auto attach removed: " + str(out))
        check(out["fetch_blocked"]["tauri"] == "error" and out["fetch_blocked"]["body"].get("kind") == "message",
              "fetch attach blocked when not verified: " + str(out))
        check(out["blocked_before"] == 3 and out["auto_before"] == 3, "blocked counters: " + str(out))
        check(out["real_before"] == 0, "blocked calls never hit real fetch: " + str(out))
        check(out["auto_verified"] is None and out["auto_after"] == 5, "auto attach removed when verified: " + str(out))
        check(out["attach_ok"] == "real:attach" and out["calls_after"] == ["detach", "repair_client", "attach"],
              "manual attach allowed when verified")
        check(out["fetch_real"]["tauri"] == "ok" and out["fetch_real"]["body"] == "real",
              "manual fetch attach allowed when verified: " + str(out))
        check(out["fetch_auto_verified"]["tauri"] == "ok" and out["fetch_auto_verified"]["body"] == "null",
              "fetch auto attach removed when verified: " + str(out))
        check(len(out["real_after"]) == 1 and out["real_after"][0][0] == "http://ipc.localhost/attach",
              "only manual attach reached real fetch: " + str(out))
        check(out["settings"].get("autoAttach") is False and out["label_hidden"] == "none" and out["clicked"] >= 1,
              "auto attach setting forced off and toggle hidden: " + str(out))
    with open(os.path.join(HERE, "panel.js"), encoding="utf-8") as f:
        pjs = f.read()
    for marker in ('data-pc="v-auth"', 'data-pc="auth-warn"', "Verified",
                   "Not verified \\u2014 attach blocked",
                   "Auth not verified: attach is blocked so Roblox never gets an Authentication Error. Run the hidden test first.",
                   "auth_verified", 'data-pc="b-launch"', "Launch Roblox", "launchRoblox", "launch_roblox"):
        check(marker in pjs, "panel.js auth marker: " + marker)
    with tempfile.TemporaryDirectory(prefix="pot_test_guard_") as td:
        pot = os.path.join(td, "PotassiumDir")
        cfg = os.path.join(td, "Config")
        os.makedirs(os.path.join(pot, "bin"))
        os.makedirs(cfg)
        for rel in core.REQUIRED_FILES:
            with open(core.rel_path(pot, rel), "wb") as f:
                f.write(("fake " + rel).encode())
        hashes = os.path.join(td, "hashes.json")
        with open(hashes, "w", encoding="utf-8") as f:
            json.dump({"files": {rel: {"sha256": core.sha256_file(core.rel_path(pot, rel)), "size": 1}
                                 for rel in core.REQUIRED_FILES}}, f)
        hosts = os.path.join(td, "hosts")
        with open(hosts, "w", encoding="utf-8") as f:
            f.write("127.0.0.1 localhost\n")
        user_bin = os.path.join(td, "user.bin")
        with open(user_bin, "w", encoding="utf-8") as f:
            json.dump({"jwt": core.fake_jwt("local"), "username": "local"}, f)
        opts = pb.parse_args([
            "--config-dir", cfg, "--pot-dir", pot, "--repo-dir", HERE,
            "--panel-js", os.path.join(HERE, "panel.js"), "--user-bin", user_bin,
            "--hashes-file", hashes, "--hosts-file", hosts, "--no-cdp", "--no-spawn", "--once",
        ])
        attrs = ["CONFIG_DIR", "CRACK_SETTINGS_FILE", "SETTINGS_FILE", "WATCH_FILE", "AGENT_FILE", "PID_FILE",
                 "POT_DIR", "USER_BIN", "HASHES_FILE", "HOSTS_FILE", "CA_CERT", "verify"]
        saved = {a: getattr(core, a) for a in attrs}
        try:
            fake_rep = {"ok": False, "patched": False, "crack_version": core.CRACK_VERSION, "checks": {},
                        "files": {}, "missing": [], "hash_bad": [], "hosts": {"ok": False, "mapped": []},
                        "ca": {"ok": False}, "server": {"running": False}, "problems": []}
            core.verify = lambda *a, **k: dict(fake_rep)
            bridge = pb.Bridge(opts)
            st = bridge.build_status()
            check(st["auth_verified"]["ok"] is False and "not verified" in st["auth_verified"]["reason"],
                  "status auth_verified false: " + str(st.get("auth_verified")))
            check(st["auth_error"] is None and st["attach_blocked"] == 0, "status auth_error/attach_blocked")
            check(st["watcher"]["auth_verified"] is False, "status watcher auth_verified")
            core.set_auth_verified(pot, cfg, by="test")
            st = bridge.build_status()
            check(st["auth_verified"]["ok"] is True and "test" in st["auth_verified"]["reason"],
                  "status auth_verified true: " + str(st["auth_verified"]))
            core.set_auth_error(cfg, 1)
            st = bridge.build_status()
            check(st["auth_error"] and st["auth_error"]["code"] == 1 and st["auth_error"]["text"] == "Unauthorized",
                  "status auth_error dict: " + str(st["auth_error"]))
            bridge.attach_blocked = 3
            bridge.auto_blocked = 2
            st_ab = bridge.build_status()
            check(st_ab["attach_blocked"] == 3 and st_ab["auto_blocked"] == 2, "status attach/auto blocked counts")
            bridge.roblox_running = lambda: [4242]
            res = bridge.do_action("launch_roblox")
            check(res["ok"] and res["already"] and not res["started"], "launch_roblox already running: " + str(res))
            bridge.roblox_running = lambda: []
            bridge.find_roblox_exe = lambda: ""
            res = bridge.do_action("launch_roblox")
            check(res["ok"] is False and "not found" in res["error"], "launch_roblox missing: " + str(res))
            fake_exe = os.path.join(td, "RobloxPlayerBeta.exe")
            with open(fake_exe, "wb") as f:
                f.write(b"MZ")
            bridge.find_roblox_exe = lambda: fake_exe
            seen = {}
            class FakeProc:
                pid = 777
            real_popen = pb.subprocess.Popen
            def fake_popen(cmd, **kw):
                seen["cmd"] = cmd
                seen["kw"] = kw
                return FakeProc()
            pb.subprocess.Popen = fake_popen
            try:
                res = bridge.do_action("launch_roblox")
            finally:
                pb.subprocess.Popen = real_popen
            check(res["ok"] and res["started"] and res["pid"] == 777 and res["exe"] == fake_exe,
                  "launch_roblox started: " + str(res))
            check(seen.get("cmd") == [fake_exe] and seen.get("kw", {}).get("cwd") == td,
                  "launch_roblox command: " + str(seen))
            with open(core.rel_path(pot, "bin/Potassium.dll"), "wb") as f:
                f.write(b"changed dll")
            st = bridge.build_status()
            check(st["auth_verified"]["ok"] is False and "changed" in st["auth_verified"]["reason"],
                  "status invalidates on dll change")
        finally:
            for a, v in saved.items():
                setattr(core, a, v)


def test_pause_autorepair():
    env = FakeEnv()
    try:
        state = {"pot_dir": env.pot}
        core.update_settings(**{"crack.pause_until": int(time.time()) + 1800})
        report = core.verify(pot_dir=env.pot)
        state = ap.agent_tick(state, force=False, report=report)
        check(state["agent_status"] == "warn" and "auto-repair is paused" in state["agent_summary"],
              "paused agent status: %s %s" % (state.get("agent_status"), state.get("agent_summary")))
        check(not core.hosts_check(env.hosts)["ok"] and not env.srv["running"], "paused: nothing fixed")
        with open(core.AGENT_FILE, encoding="utf-8") as f:
            rep = json.load(f)
        check(rep["status"] == "warn" and "auto-repair is paused" in rep["summary"],
              "paused agent report: " + str(rep.get("summary")))
        check(any("auto-repair is paused" in (c.get("detail") or "") for c in rep["cases"]),
              "paused case detail: " + json.dumps(rep["cases"])[:300])
        state["latest"] = "9.9.9"
        state["update_check"] = time.time()
        state["update_ok"] = True
        ap._write_heartbeat(env.pot, state)
        with open(core.WATCH_FILE, encoding="utf-8") as f:
            w = json.load(f)
        check(w["paused_until"] > time.time() and w["update_ok"] is True and w["update_available"] is True
              and w["update_error"] == "" and w["update_ts"], "heartbeat update/pause fields: " + json.dumps(w)[:300])
        state["agent_check"] = 0
        state = ap.agent_tick(state, force=True)
        check(state["agent_status"] == "fixed" and env.srv["running"] and core.hosts_check(env.hosts)["ok"],
              "Run agent now fixes while paused")
        core.update_settings(**{"crack.pause_until": int(time.time()) - 10})
        state["agent_check"] = 0
        state = ap.agent_tick(state, force=False)
        check(state["agent_status"] == "ok" and state["agent_summary"] == "all good", "expired pause is ignored")
    finally:
        env.close()


def test_panel_v024():
    import threading
    import urllib.request
    import panel_bridge as pb
    with open(os.path.join(HERE, "panel.js"), encoding="utf-8") as f:
        pjs = f.read()
    for marker in ('data-pc="b-repair"', 'data-pc="b-changelog"', 'data-pc="b-logs"', 'data-pc="b-pause"',
                   'data-pc="b-copydiag"', 'data-pc="b-restore"', 'data-pc="b-uninstall"', 'data-pc="auto"',
                   'data-pc="t-autorepair"', 'data-pc="v-update"', 'data-pc="v-failed"', 'data-pc="v-app"',
                   "Repair everything", "Changelog", "Logs", "Pause 1 h", "Copy diagnostics", "Restore original",
                   "Uninstall", "Update now", "Open download page", "/changelog", "/logs", "/setting",
                   "Auto-update", "Auto-repair", "Start watcher", "Check for update", "Run agent now", "Diagnose",
                   'data-pc="ff-fps"', 'data-pc="ff-ping"', 'data-pc="ff-low"', 'data-pc="ff-d3d11"',
                   'data-pc="ff-max"', 'data-pc="ff-default"', 'data-pc="v-fflags"', "/fflags", "/fflags/apply",
                   "Roblox presets", "applyFflags", "setPreset", "Max FPS", "Low ping", "Low graphics", "D3D11",
                   'data-pc="cp-full"', 'data-pc="cp-lite"', 'data-pc="cp-manual"', 'data-pc="v-crackpreset"',
                   "Crack presets", "Full auto", "Lite", "Manual", "setCrackPreset", "applyCrackPresetState",
                   "crackPresetFromSettings", "CRACK_PRESETS"):
        check(marker in pjs, "panel.js marker: " + marker)
    for gone in ("__FA__", "__PT__", "Madium", "madium"):
        check(gone not in pjs, "panel.js should not contain " + gone)
    node = shutil.which("node")
    if node:
        r = subprocess.run([node, "--check", os.path.join(HERE, "panel.js")],
                           capture_output=True, text=True, timeout=60, creationflags=core.NO_WINDOW)
        check(r.returncode == 0, "node --check panel.js: " + (r.stderr or "")[:300])
    for name in ("update", "pause", "restore", "repair", "diagnose", "agent_run", "check_update",
                 "start_watcher", "uninstall"):
        check(name in pb.ACTIONS, "action registered: " + name)
    check(pb.ACTIONS["update"] == "crack.update_requested" and pb.ACTIONS["pause"] == "crack.pause_until"
          and pb.ACTIONS["restore"] == "crack.restore_requested", "action keys")
    check("crack.auto_update" in pb.SETTING_KEYS and "crack.auto_repair" in pb.SETTING_KEYS, "setting keys")
    check("crack_ui.js" in ap.UPDATE_FILES, "auto-update covers crack_ui.js")
    check("fflags_presets.py" in ap.UPDATE_FILES, "auto-update covers fflags_presets.py")
    check(pb.FFLAGS_PRESETS == ("fps", "ping", "low", "d3d11", "max", "default"), "fflags presets list")
    check(ap.UPDATE_EVERY <= 30 and ap.UPDATE_RETRY <= 20, "fast auto-update intervals")

    with tempfile.TemporaryDirectory(prefix="pot_test_v024_") as td:
        pot = os.path.join(td, "PotassiumDir")
        cfg = os.path.join(td, "Config")
        os.makedirs(os.path.join(pot, "bin"))
        os.makedirs(cfg)
        for rel in core.REQUIRED_FILES:
            with open(core.rel_path(pot, rel), "wb") as f:
                f.write(("fake " + rel).encode())
        hashes = os.path.join(td, "hashes.json")
        with open(hashes, "w", encoding="utf-8") as f:
            json.dump({"files": {rel: {"sha256": core.sha256_file(core.rel_path(pot, rel)), "size": 1}
                                 for rel in core.REQUIRED_FILES}}, f)
        hosts = os.path.join(td, "hosts")
        with open(hosts, "w", encoding="utf-8") as f:
            f.write("127.0.0.1 localhost\n")
        user_bin = os.path.join(td, "user.bin")
        with open(user_bin, "w", encoding="utf-8") as f:
            json.dump({"jwt": core.fake_jwt("local"), "username": "local"}, f)
        rel_json = os.path.join(td, "release.json")
        with open(rel_json, "w", encoding="utf-8") as f:
            json.dump({"tag_name": "v0.2.4", "body": "# Potassium Crack v0.2.4\n- Same panel as Madium"}, f)
        env_keys = ("POTASSIUM_CHANGELOG_URL", "POTASSIUM_CRACK_SETTINGS", "POTASSIUM_FFLAGS_STATE", "LOCALAPPDATA")
        saved_env = {k: os.environ.get(k) for k in env_keys}
        os.environ["POTASSIUM_CHANGELOG_URL"] = "file:///" + rel_json.replace("\\", "/")
        os.environ["POTASSIUM_CRACK_SETTINGS"] = os.path.join(cfg, "potassium-crack-settings.json")
        attrs = ["CONFIG_DIR", "CRACK_SETTINGS_FILE", "SETTINGS_FILE", "WATCH_FILE", "AGENT_FILE", "PID_FILE",
                 "POT_DIR", "USER_BIN", "HASHES_FILE", "HOSTS_FILE", "CA_CERT", "verify"]
        saved = {a: getattr(core, a) for a in attrs}
        try:
            fake_rep = {"ok": False, "patched": False, "crack_version": core.CRACK_VERSION, "checks": {},
                        "files": {}, "missing": [], "hash_bad": [], "hosts": {"ok": False, "mapped": []},
                        "ca": {"ok": False}, "server": {"running": False}, "problems": [],
                        "potassium": {"app_version": "1.8.1.0", "gui_name": "PotassiumDir"}}
            core.verify = lambda *a, **k: dict(fake_rep)
            opts = pb.parse_args([
                "--config-dir", cfg, "--pot-dir", pot, "--repo-dir", HERE,
                "--panel-js", os.path.join(HERE, "panel.js"), "--user-bin", user_bin,
                "--hashes-file", hashes, "--hosts-file", hosts, "--no-cdp", "--no-spawn", "--once",
            ])
            bridge = pb.Bridge(opts)
            bridge.token = "tok-v024"
            bridge.autopatch_log = os.path.join(td, "autopatch.log")
            bridge.log_file = os.path.join(td, "potassium-panel.log")
            with open(bridge.autopatch_log, "w", encoding="utf-8") as f:
                f.write("line one\nline two\n\nline three\n")
            with open(bridge.log_file, "w", encoding="utf-8") as f:
                f.write("panel one\npanel two\n")
            logs = bridge.tail_logs()
            check(logs["ok"] and logs["lines"][-1] == "panel two" and "line three" in logs["lines"]
                  and len(logs["lines"]) == 5, "tail_logs: " + str(logs["lines"]))
            ch = bridge.changelog()
            check(ch["ok"] and "Same panel as Madium" in ch["body"] and ch["version"] == "v0.2.4",
                  "changelog file: " + str(ch))
            res = bridge.do_setting("crack.auto_update", False)
            check(res and res["ok"] and core.load_settings().get("crack.auto_update") is False, "do_setting auto_update")
            check(bridge.do_setting("crack.nope", True) is None, "unknown setting refused")
            res = bridge.do_action("pause")
            pu = int(res.get("value") or 0)
            check(res["ok"] and pu > time.time() + 3000 and pu <= time.time() + 3601, "pause on: " + str(res))
            res2 = bridge.do_action("pause")
            check(res2["ok"] and res2["value"] == 0, "pause off: " + str(res2))
            res3 = bridge.do_action("update")
            check(res3["ok"] and res3["key"] == "crack.update_requested", "update action")
            check(bridge.do_action("nope") is None, "unknown action refused")
            core.update_settings(**{"crack.pause_until": int(time.time()) + 600})
            with open(bridge.watch_file, "w", encoding="utf-8") as f:
                json.dump({"version": core.CRACK_VERSION, "ts": time.time(), "latest": "9.9.9",
                           "latest_ts": time.time(), "update_ok": True, "update_error": "", "update_ts": time.time(),
                           "update_available": True}, f)
            with open(bridge.agent_file, "w", encoding="utf-8") as f:
                json.dump({"ts": time.time(), "status": "warn", "summary": "hosts missing",
                           "cases": [{"id": "hosts_missing", "state": "warn", "detail": "the POTASSIUM-CRACK block is missing"}]}, f)
            st = bridge.build_status()
            check(st["update"]["available"] is True and st["update"]["latest"] == "9.9.9"
                  and st["update"]["ok"] is True and st["update"]["local"] == core.CRACK_VERSION,
                  "status update block: " + str(st.get("update")))
            check(st["pause_until"] > time.time() + 300, "status pause_until: " + str(st.get("pause_until")))
            check(st["failed"] and "block is missing" in st["failed"]["reason"], "status failed: " + str(st.get("failed")))
            check(st["releases_url"].endswith("/potassium-crack/releases/latest"), "status releases_url")
            srv = pb.ControlServer(("127.0.0.1", 0), pb.ControlHandler, bridge)
            port = srv.server_address[1]
            th = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            th.start()
            try:
                base = "http://127.0.0.1:%d" % port
                def call(path, method="GET", body=None, token="tok-v024"):
                    req = urllib.request.Request(base + path, method=method, data=body)
                    if token:
                        req.add_header("X-Panel-Token", token)
                    if body is not None:
                        req.add_header("Content-Type", "application/json")
                    try:
                        with urllib.request.urlopen(req, timeout=5) as r:
                            return r.status, json.loads(r.read().decode("utf-8"))
                    except urllib.error.HTTPError as e:
                        return e.code, json.loads(e.read().decode("utf-8"))
                code, j = call("/logs", token="")
                check(code == 401, "logs needs the token: %s" % code)
                code, j = call("/logs")
                check(code == 200 and "panel two" in j["lines"][-1], "GET /logs: %s %s" % (code, j))
                code, j = call("/changelog")
                check(code == 200 and j["ok"] and "Same panel" in j["body"], "GET /changelog: %s %s" % (code, j))
                code, j = call("/setting?name=crack.auto_repair", "POST", json.dumps({"value": False}).encode())
                check(code == 200 and j["ok"] and j["value"] is False
                      and core.load_settings().get("crack.auto_repair") is False, "POST /setting: %s %s" % (code, j))
                code, j = call("/setting?name=crack.bad", "POST", json.dumps({"value": True}).encode())
                check(code == 400, "POST /setting unknown: %s" % code)
                code, j = call("/setting?name=crack.auto_update", "POST", json.dumps({"value": False}).encode())
                check(code == 200 and j["ok"] and core.load_settings().get("crack.auto_update") is False,
                      "POST /setting auto_update false: %s %s" % (code, j))
                st_manual = bridge.build_status()
                check(st_manual["settings"].get("crack.auto_update") is False
                      and st_manual["settings"].get("crack.auto_repair") is False, "status manual preset settings")
                code, j = call("/setting?name=crack.auto_update", "POST", json.dumps({"value": True}).encode())
                code2, j2 = call("/setting?name=crack.auto_repair", "POST", json.dumps({"value": True}).encode())
                st_full = bridge.build_status()
                check(code == 200 and code2 == 200 and st_full["settings"].get("crack.auto_update") is True
                      and st_full["settings"].get("crack.auto_repair") is True, "status full auto preset settings")
                code, j = call("/action?name=pause", "POST", b"{}")
                check(code == 200 and j["ok"] and j["value"] == 0, "POST /action pause: %s %s" % (code, j))
                code, j = call("/action?name=restore", "POST", b"{}")
                check(code == 200 and j["ok"] and j["key"] == "crack.restore_requested", "POST /action restore: %s" % code)
                code, j = call("/action?name=update", "POST", b"{}")
                check(code == 200 and j["ok"] and core.load_settings().get("crack.update_requested"),
                      "POST /action update: %s %s" % (code, j))
                code, j = call("/fflags")
                check(code == 200 and j["ok"] and "fps" in j["presets"], "GET /fflags: %s %s" % (code, str(j)[:120]))
                code, j = call("/fflags/apply", "POST", json.dumps({"preset": "nope"}).encode())
                check(code == 400 and not j["ok"], "POST /fflags/apply unknown: %s" % code)
                la_ff = os.path.join(td, "FFLocal")
                os.makedirs(os.path.join(la_ff, "Roblox", "Versions", "version-t", "ClientSettings"))
                os.environ["LOCALAPPDATA"] = la_ff
                os.environ["POTASSIUM_FFLAGS_STATE"] = os.path.join(cfg, "fflags_state.json")
                code, j = call("/fflags/apply", "POST", json.dumps({"preset": "fps"}).encode())
                check(code == 200 and j["ok"] and j["count"] == 1, "POST /fflags/apply fps: %s %s" % (code, str(j)[:160]))
                ffp = os.path.join(la_ff, "Roblox", "Versions", "version-t", "ClientSettings", "ClientAppSettings.json")
                with open(ffp, encoding="utf-8") as f:
                    check(json.load(f)["_CrackPreset"] == "fps", "preset file written")
                st = bridge.build_status()
                check(st["fflags"]["preset"] == "fps" and st["fflags"]["label"] == "Max FPS",
                      "status fflags: " + str(st.get("fflags")))
            finally:
                srv.shutdown()
                srv.server_close()
        finally:
            for a, v in saved.items():
                setattr(core, a, v)
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def test_stale_pid():
    import panel_bridge as pb
    env = FakeEnv()
    saved = (ap._spawn_hidden, core.pythonw_exe, core.pid_alive, core.pid_name)
    child = None
    try:
        mypid = os.getpid()
        now = time.time()
        created = core.pid_create_time(mypid)
        check(created > 0 and abs(created - now) < 120, "pid_create_time for self: %s" % created)
        check(core.pid_same_as(mypid, now) is True, "pid_same_as accepts fresh ts")
        check(core.pid_same_as(mypid, now - 3600) is False, "pid_same_as rejects stale ts")
        check(core.pid_same_as(mypid, 0) is False, "pid_same_as rejects ts=0")
        dead = subprocess.Popen([sys.executable, "-c", "pass"], creationflags=core.NO_WINDOW)
        dead.wait(timeout=30)
        check(core.pid_same_as(dead.pid, now) is False, "pid_same_as rejects dead pid")
        check(pb.pid_same_as(mypid, now) is True and pb.pid_same_as(mypid, now - 3600) is False,
              "panel_bridge.pid_same_as mirrors core")

        pid_file = os.path.join(env.cfg, "potassium-panel.pid")
        with open(pid_file, "w", encoding="utf-8") as f:
            json.dump({"pid": mypid, "ts": now - 7200, "version": "0.2.4"}, f)
        core.pid_name = lambda pid: "pythonw.exe" if int(pid) == mypid else ""
        check(not ap.panel_running(), "stale ts pid file is not panel running")
        spawned = []

        class FakeProc:
            pid = 23456

        def fake_spawn(cmd, cwd=None):
            spawned.append(list(cmd))
            return FakeProc()

        ap._spawn_hidden = fake_spawn
        core.pythonw_exe = lambda: "pythonw.exe"
        script = os.path.join(env.work, "panel_bridge.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write("# fake bridge\n")
        res = ap.ensure_panel_bridge(env.pot)
        check(res["ok"] and res["started"] and len(spawned) == 1, "stale pid file: bridge respawned")
        check(not os.path.exists(pid_file), "stale pid file removed before spawn")
        with open(pid_file, "w", encoding="utf-8") as f:
            json.dump({"pid": mypid, "ts": now, "version": "0.2.4"}, f)
        check(ap.panel_running(), "fresh pid file is panel running")
        res2 = ap.ensure_panel_bridge(env.pot)
        check(res2["ok"] and not res2["started"] and len(spawned) == 1, "fresh pid file: not respawned")

        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                 creationflags=core.NO_WINDOW)
        opts = pb.parse_args(["--config-dir", env.cfg, "--pot-dir", env.pot, "--no-cdp", "--no-spawn",
                              "--port", "0"])
        with open(pid_file, "w", encoding="utf-8") as f:
            json.dump({"pid": child.pid, "ts": now - 7200, "version": "0.2.4"}, f)
        bridge = pb.Bridge(opts)
        httpd = bridge.start()
        check(not bridge._already_running and httpd is not None, "stale pid does not block panel start")
        if httpd is not None:
            bridge.cleanup()
            httpd.server_close()
        with open(pid_file, "w", encoding="utf-8") as f:
            json.dump({"pid": child.pid, "ts": time.time(), "version": "0.2.4"}, f)
        bridge2 = pb.Bridge(opts)
        check(bridge2.start() is None and bridge2._already_running, "live fresh pid blocks duplicate panel")
        child.kill()
        child.wait(timeout=30)
        child = None
    finally:
        if child is not None:
            child.kill()
        ap._spawn_hidden, core.pythonw_exe, core.pid_alive, core.pid_name = saved
        env.close()


def test_fflags_presets():
    import fflags_presets as ff
    with tempfile.TemporaryDirectory(prefix="pot_test_fflags_") as td:
        la = os.path.join(td, "LocalAppData")
        pf = os.path.join(td, "ProgramFiles")
        pf86 = os.path.join(td, "ProgramFilesX86")
        os.makedirs(pf)
        os.makedirs(pf86)
        rdir = os.path.join(la, "Roblox", "Versions", "version-abc", "ClientSettings")
        fdir = os.path.join(la, "Fishstrap", "Versions", "version-def", "ClientSettings")
        fmod = os.path.join(la, "Fishstrap", "Modifications", "ClientSettings")
        bdir = os.path.join(la, "Bloxstrap", "Versions", "version-ghi", "ClientSettings")
        gdir = os.path.join(la, "NewBoot", "Versions", "version-xyz", "ClientSettings")
        pdir = os.path.join(pf, "Roblox", "Versions", "version-pf", "ClientSettings")
        for d in (rdir, fdir, fmod, bdir, gdir, pdir):
            os.makedirs(d)
        with open(os.path.join(rdir, "ClientAppSettings.json"), "w", encoding="utf-8") as f:
            json.dump({"MyOwnFlag": "True", "DFIntTaskSchedulerTargetFps": "30"}, f)
        env = {"LOCALAPPDATA": la, "ProgramFiles": pf, "ProgramFiles(x86)": pf86,
               "POTASSIUM_FFLAGS_STATE": os.path.join(td, "fflags_state.json")}
        saved_env = {k: os.environ.get(k) for k in env}
        try:
            for k, v in env.items():
                os.environ[k] = v
            dirs = ff.detect_dirs()
            norm = {os.path.normcase(os.path.normpath(d)) for d in dirs}
            for need in (rdir, fdir, fmod, bdir, gdir, pdir):
                check(os.path.normcase(os.path.normpath(need)) in norm, "detect dir " + need)
            check(not any("version-missing" in d for d in dirs), "missing dirs skipped")
            res = ff.apply_preset("fps")
            check(res["ok"] and res["count"] == 6 and res["total"] == 6, "apply fps: " + str(res)[:200])
            data = json.load(open(os.path.join(rdir, "ClientAppSettings.json"), encoding="utf-8"))
            check(data["MyOwnFlag"] == "True", "user key kept")
            check(data["DFIntTaskSchedulerTargetFps"] == 9999 and data["_CrackPreset"] == "fps", "fps keys merged")
            check(isinstance(data["FFlagTaskSchedulerLimitTargetFpsTo2402"], bool)
                  and data["FFlagTaskSchedulerLimitTargetFpsTo2402"] is False, "native bool type")
            orig = os.path.join(rdir, "ClientAppSettings.json.crack-orig")
            check(os.path.isfile(orig), "backup created")
            with open(orig, encoding="utf-8") as f:
                check(json.load(f)["DFIntTaskSchedulerTargetFps"] == "30", "backup has original")
            check(not os.path.exists(os.path.join(fdir, "ClientAppSettings.json.crack-orig")),
                  "no backup when there was no original")
            fdata = json.load(open(os.path.join(fdir, "ClientAppSettings.json"), encoding="utf-8"))
            check(fdata["DFIntTaskSchedulerTargetFps"] == 9999 and fdata["_CrackPreset"] == "fps", "fishstrap file")
            st = ff.load_state()
            check(st["preset"] == "fps" and st["updated"] > 0, "state saved: " + str(st))
            res = ff.apply_preset("max")
            data = json.load(open(os.path.join(rdir, "ClientAppSettings.json"), encoding="utf-8"))
            check(data["_CrackPreset"] == "max" and data["FFlagDebugGraphicsPreferD3D11"] is True
                  and data["DFIntDebugFRMQualityLevelOverride"] == 1 and data["FFlagOptimizeNetwork"] is True
                  and data["DFIntTaskSchedulerTargetFps"] == 9999, "max is the union")
            check(json.load(open(orig, encoding="utf-8"))["DFIntTaskSchedulerTargetFps"] == "30",
                  "backup is the real original, not a preset copy")
            res = ff.apply_preset("nope")
            check(not res["ok"] and "unknown preset" in res["error"], "unknown preset refused")
            # read only file -> that folder is skipped, the rest still work
            ro = os.path.join(bdir, "ClientAppSettings.json")
            os.chmod(ro, 0o444)
            res = ff.apply_preset("low")
            check(res["ok"] and res["count"] == 5 and res.get("skipped") == 1, "read only skipped: " + str(res)[:200])
            os.chmod(ro, 0o666)
            res = ff.apply_preset("default")
            check(res["ok"] and res["count"] == 6, "default restore: " + str(res)[:200])
            with open(os.path.join(rdir, "ClientAppSettings.json"), encoding="utf-8") as f:
                back = json.load(f)
            check(back == {"MyOwnFlag": "True", "DFIntTaskSchedulerTargetFps": "30"}, "original restored: " + str(back))
            check(not os.path.exists(orig), "backup removed after restore")
            check(not os.path.exists(os.path.join(fdir, "ClientAppSettings.json")),
                  "our file deleted when there was no backup")
            check(ff.load_state()["preset"] == "default", "state default")
            # re-apply saved preset after a new Roblox version folder shows up
            res = ff.apply_preset("d3d11")
            check(res["ok"], "apply d3d11")
            newdir = os.path.join(la, "Roblox", "Versions", "version-new", "ClientSettings")
            os.makedirs(newdir)
            r2 = ff.reapply_saved()
            check(r2["ok"] and any(os.path.normcase(d["dir"]).endswith(os.path.normcase("version-new\\ClientSettings"))
                                   for d in r2["dirs"]), "reapply on new version")
            ndata = json.load(open(os.path.join(newdir, "ClientAppSettings.json"), encoding="utf-8"))
            check(ndata["_CrackPreset"] == "d3d11" and ndata["FFlagDebugGraphicsPreferD3D11"] is True,
                  "new version got the saved preset")
            ff.apply_preset("default")
            check(ff.reapply_saved().get("skipped") == "no saved preset", "nothing to re-apply after default")
            # config_dir is honored for the saved state file
            cfgx = os.path.join(td, "cfg_custom")
            os.makedirs(cfgx)
            env_state = os.environ.pop("POTASSIUM_FFLAGS_STATE")
            try:
                with open(env_state, encoding="utf-8") as f:
                    before_env = json.load(f)
                res = ff.apply_preset("fps", config_dir=cfgx)
                check(res["ok"], "apply with config_dir: " + str(res)[:200])
                stx = os.path.join(cfgx, "fflags_state.json")
                check(os.path.isfile(stx), "state saved under config_dir")
                with open(stx, encoding="utf-8") as f:
                    check(json.load(f)["preset"] == "fps", "config_dir state preset")
                with open(env_state, encoding="utf-8") as f:
                    check(json.load(f) == before_env, "env state untouched when config_dir given")
                ff.apply_preset("default", config_dir=cfgx)
            finally:
                os.environ["POTASSIUM_FFLAGS_STATE"] = env_state
            # fresh install without ClientSettings: version folder has RobloxPlayerBeta.exe
            fresh = os.path.join(la, "Roblox", "Versions", "version-fresh")
            os.makedirs(fresh)
            with open(os.path.join(fresh, "RobloxPlayerBeta.exe"), "wb") as f:
                f.write(b"MZ")
            fcs = os.path.join(fresh, "ClientSettings")
            dirs2 = ff.detect_dirs()
            check(any(os.path.normcase(os.path.normpath(d)) == os.path.normcase(os.path.normpath(fcs)) for d in dirs2),
                  "fresh version folder without ClientSettings detected")
            res = ff.apply_preset("low")
            ffile = os.path.join(fcs, "ClientAppSettings.json")
            check(res["ok"] and os.path.isfile(ffile), "ClientSettings created for fresh install")
            with open(ffile, encoding="utf-8") as f:
                check(json.load(f)["_CrackPreset"] == "low", "fresh install preset written")
            res = ff.apply_preset("default")
            check(res["ok"] and not os.path.exists(ffile), "fresh install file removed on default")
            check(not os.path.exists(fcs), "empty ClientSettings folder removed on default")
            # FramerateCap in GlobalBasicSettings_13.xml (fps and max presets)
            gla = os.path.join(td, "GbsLocal")
            gdir = os.path.join(gla, "Roblox")
            gcs = os.path.join(gdir, "Versions", "version-g", "ClientSettings")
            os.makedirs(gdir)
            os.makedirs(gcs)
            with open(os.path.join(gdir, "Versions", "version-g", "RobloxPlayerBeta.exe"), "wb") as f:
                f.write(b"MZ")
            gbs = os.path.join(gdir, "GlobalBasicSettings_13.xml")
            gbs_xml = ('<roblox version="4">\r\n\t<Item class="UserGameSettings">\r\n\t\t<Properties>\r\n'
                       '\t\t\t<int name="FramerateCap">240</int>\r\n\t\t\t<bool name="Fullscreen">false</bool>\r\n'
                       '\t\t</Properties>\r\n\t</Item>\r\n</roblox>\r\n').encode("utf-8")
            with open(gbs, "wb") as f:
                f.write(gbs_xml)
            os.environ["LOCALAPPDATA"] = gla
            os.environ["ProgramFiles"] = os.path.join(td, "GbsPF")
            os.environ["ProgramFiles(x86)"] = os.path.join(td, "GbsPF86")
            gbak = gbs + ".crack-orig"
            res = ff.apply_preset("fps")
            check(res["ok"] and res["count"] == 1, "fps with gbs: " + str(res)[:200])
            check(ff.gbs_read_cap(gbs) == 9999, "fps sets FramerateCap 9999")
            check(os.path.isfile(gbak), "gbs backup created")
            raw = open(gbs, "rb").read()
            check(raw == gbs_xml.replace(b">240<", b">9999<"), "gbs xml updated in place and rest kept")
            res = ff.apply_preset("default")
            check(res["ok"] and ff.gbs_read_cap(gbs) == 240 and not os.path.isfile(gbak), "default restores FramerateCap 240")
            res = ff.apply_preset("max")
            check(res["ok"] and ff.gbs_read_cap(gbs) == 9999, "max sets FramerateCap 9999")
            data = json.load(open(os.path.join(gcs, "ClientAppSettings.json"), encoding="utf-8"))
            check(data["DFIntTextureQualityOverride"] == 0 and data["DFIntCSGLevelOfDetailSwitchingDistance"] == 0
                  and data["DFIntCSGLevelOfDetailSwitchingDistanceL34"] == 0 and data["FIntFRMMaxGrassDistance"] == 0
                  and data["FIntFRMMinGrassDistance"] == 0 and data["FIntDebugForceMSAASamples"] == 1
                  and data["FFlagDebugGraphicsPreferD3D11"] is True and data["DFFlagDisableDPIScale"] is True,
                  "max aggressive low values: " + str(data)[:300])
            with open(gbs, "rb") as f:
                reset = f.read().replace(b">9999<", b">240<")
            with open(gbs, "wb") as f:
                f.write(reset)
            check(ff.gbs_needs_apply("max") is True and ff.gbs_needs_apply("low") is False, "gbs reset detected")
            res = ff.apply_preset("max")
            check(ff.gbs_read_cap(gbs) == 9999, "re-apply puts 9999 back")
            res = ff.apply_preset("low")
            check(res["ok"] and ff.gbs_read_cap(gbs) == 240 and not os.path.isfile(gbak), "switching to low restores FramerateCap")
            check(json.load(open(os.path.join(gcs, "ClientAppSettings.json"), encoding="utf-8"))["_CrackPreset"] == "low",
                  "low applied after gbs restore")
            with open(gbs, "rb") as f:
                no_cap = f.read().replace(b'<int name="FramerateCap">240</int>', b"")
            with open(gbs, "wb") as f:
                f.write(no_cap)
            res = ff.apply_preset("fps")
            check(res["ok"] and ff.gbs_read_cap(gbs) is None, "missing FramerateCap does not break the preset")
            os.environ["LOCALAPPDATA"] = la
            os.environ["ProgramFiles"] = pf
            os.environ["ProgramFiles(x86)"] = pf86
            # no roblox folders at all
            os.environ["LOCALAPPDATA"] = os.path.join(td, "Empty")
            os.environ["ProgramFiles"] = os.path.join(td, "EmptyPF")
            os.environ["ProgramFiles(x86)"] = os.path.join(td, "EmptyPF86")
            res = ff.apply_preset("fps")
            check(not res["ok"] and res["total"] == 0 and "no Roblox install" in res.get("error", ""), "no install message")
        finally:
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def test_reapply_fflags_gbs():
    import fflags_presets as ff
    with tempfile.TemporaryDirectory(prefix="pot_test_reapply_") as td:
        la = os.path.join(td, "Local")
        gdir = os.path.join(la, "Roblox")
        gcs = os.path.join(gdir, "Versions", "version-r", "ClientSettings")
        os.makedirs(gdir)
        os.makedirs(gcs)
        gbs = os.path.join(gdir, "GlobalBasicSettings_13.xml")
        with open(gbs, "w", encoding="utf-8", newline="") as f:
            f.write('<roblox><Item class="UserGameSettings"><Properties><int name="FramerateCap">240</int></Properties></Item></roblox>')
        state_path = os.path.join(td, "fflags_state.json")
        saved_env = {k: os.environ.get(k) for k in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)", "POTASSIUM_FFLAGS_STATE")}
        saved = (ap.LOG, ap.STATE)
        try:
            os.environ["LOCALAPPDATA"] = la
            os.environ["ProgramFiles"] = os.path.join(td, "PF")
            os.environ["ProgramFiles(x86)"] = os.path.join(td, "PF86")
            os.environ["POTASSIUM_FFLAGS_STATE"] = state_path
            ap.LOG = os.path.join(td, "autopatch.log")
            ap.STATE = os.path.join(td, "state.json")
            ff.save_state("max", state_file=state_path)
            state = ap.reapply_fflags({}, force=True)
            check(ff.gbs_read_cap(gbs) == 9999 and state.get("fflags_ok") is True, "reapply_fflags applies gbs cap")
            with open(gbs, "rb") as f:
                raw = f.read().replace(b">9999<", b">240<")
            with open(gbs, "wb") as f:
                f.write(raw)
            state["fflags_check"] = 0
            state = ap.reapply_fflags(state)
            check(ff.gbs_read_cap(gbs) == 9999, "reapply_fflags fixes a reset FramerateCap")
        finally:
            ap.LOG, ap.STATE = saved
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


TESTS = [
    ("hosts_text", test_hosts_text),
    ("hosts_file", test_hosts_file),
    ("hashes_verify", test_hashes_verify),
    ("agent_memory", test_agent_memory),
    ("autopatch_agent", test_autopatch_agent),
    ("autopatch_requests", test_autopatch_requests),
    ("app_updated_agent", test_app_updated_agent),
    ("panel_bridge_ensure", test_panel_bridge_ensure),
    ("stale_pid", test_stale_pid),
    ("panel_requests", test_panel_requests),
    ("patcher_status", test_patcher_status),
    ("restart_server", test_restart_server),
    ("self_update", test_self_update),
    ("main_once", test_main_once),
    ("single_instance", test_single_instance),
    ("authsrv", test_authsrv),
    ("ca_stores", test_ca_stores),
    ("auth_verified_core", test_auth_verified_core),
    ("wss_auth_guard", test_wss_auth_guard),
    ("watcher_auth_log", test_watcher_auth_log),
    ("agent_auth_error", test_agent_auth_error),
    ("auth_guard_panel", test_auth_guard_panel),
    ("ui_docs", test_ui_docs),
    ("pause_autorepair", test_pause_autorepair),
    ("panel_v024", test_panel_v024),
    ("fflags_presets", test_fflags_presets),
    ("reapply_fflags_gbs", test_reapply_fflags_gbs),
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
