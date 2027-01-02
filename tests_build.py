#!/usr/bin/env python3
"""Build tool tests for the Potassium crack.

Checks the build script imports and --help, the release file generator on a
fake build_hashes.json in a temp folder, and the patcher CLI --status in a
temp sandbox. Never touches the real hosts file, certificate store or user.bin.
Run: python tests_build.py  ->  ends with BUILD TOOLS OK
"""
import base64
import hashlib
import importlib.util
import json
import os
import py_compile
import subprocess
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
NO_WINDOW = 0x08000000
CHECKS = 0
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import potassium_core as core

BUILD_SCRIPT = os.path.join(HERE, "build", "build_potassium.py")
RELEASE_SCRIPT = os.path.join(HERE, "release", "make_release_files.py")
GOFILE_SCRIPT = os.path.join(HERE, "release", "gofile_upload.py")
PATCHER_MOD = os.path.join(HERE, "patcher", "PotassiumPatcher.py")
PATCHER_CLI = os.path.join(HERE, "patcher", "PotassiumPatcherCLI.py")


def check(cond, msg):
    global CHECKS
    if not cond:
        raise AssertionError(msg)
    CHECKS += 1


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_compile_and_imports():
    with tempfile.TemporaryDirectory(prefix="pot_test_pyc_") as td:
        for path in (BUILD_SCRIPT, RELEASE_SCRIPT, GOFILE_SCRIPT, PATCHER_MOD, PATCHER_CLI,
                     os.path.join(HERE, "certstore.py")):
            cfile = os.path.join(td, os.path.basename(path) + "c")
            py_compile.compile(path, cfile=cfile, doraise=True)
            check(os.path.isfile(cfile), "compiled " + os.path.basename(path))
    mod = load_module("build_potassium", BUILD_SCRIPT)
    check(mod.VERSION == "0.2.10", "build version 0.2.10")
    check(mod.STEPS == ("autopatch", "installer", "fix", "patcher", "all", "hashes"), "build steps")
    check(mod.EXE_NAMES == {
        "autopatch": "PotassiumAutoPatch.exe",
        "installer": "Installer-Potassium.exe",
        "fix": "Arreglar-Potassium.exe",
        "patcher": "PotassiumPatcherCLI.exe",
    }, "exe names")
    check(os.path.isfile(os.path.join(mod.MADIUM_ROOT, "pyi_noiso.py")), "pyi_noiso.py present in Madium root")
    data = mod.data_files()
    names = {os.path.basename(src) for src, _ in data}
    for need in ("potassium_core.py", "potassium_autopatch.py", "authsrv.py", "hashes.json", "api_server.py",
                 "wss_auth.py", "certs.py", "static_key.json", "ca.crt", "server.crt", "server.key",
                 "panel_bridge.py", "panel.js", "fflags_presets.py"):
        check(need in names, "runtime data " + need)
    check("panel_bridge.py" in mod.REPO_DATA and "panel.js" in mod.REPO_DATA, "panel files in REPO_DATA")
    cert_src = [src for src, dest in data if os.path.basename(src) == "certstore.py" and dest == "."]
    check(cert_src and os.path.normcase(os.path.abspath(cert_src[0])) ==
          os.path.normcase(os.path.join(HERE, "certstore.py")), "repo certstore.py bundled: " + str(cert_src))
    dests = {(os.path.basename(src), dest) for src, dest in data}
    check(("potassium_core.py", ".") in dests and ("potassium_core.py", "repo") in dests, "repo data dests")
    check(("api_server.py", "https") in dests and ("wss_auth.py", "wss") in dests, "https/wss data dests")
    args = mod.pyi_cmd("autopatch")
    check("--onefile" in args and "--windowed" in args, "autopatch onefile windowed")
    check(args[-1] == os.path.join(HERE, "potassium_autopatch.py"), "autopatch entry script")
    added = [args[i + 1] for i, a in enumerate(args) if a == "--add-data"]
    check(any(a.startswith(os.path.join(HERE, "potassium_core.py") + ";") for a in added), "autopatch adds core")
    check(any(a.endswith(";https") and "api_server.py" in a for a in added), "autopatch adds api_server")
    pargs = mod.pyi_cmd("patcher")
    check("--onefile" in pargs and "--console" in pargs, "patcher onefile console")
    check(pargs[-1] == PATCHER_CLI, "patcher entry script")
    r = subprocess.run([sys.executable, BUILD_SCRIPT, "--help"], capture_output=True, text=True, timeout=60,
                       creationflags=NO_WINDOW, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    check(r.returncode == 0, "build --help rc 0: " + (r.stderr or "")[:200])
    for step in ("autopatch", "installer", "fix", "patcher", "all", "hashes"):
        check(step in r.stdout, "build --help lists " + step)
    p = subprocess.run([sys.executable, PATCHER_CLI, "--help"], capture_output=True, text=True, timeout=60,
                       creationflags=NO_WINDOW, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    check(p.returncode == 0, "patcher --help rc 0: " + (p.stderr or "")[:200])
    for flag in ("--dir", "--silent", "--status", "--uninstall"):
        check(flag in p.stdout, "patcher --help lists " + flag)


def test_release_generator():
    with tempfile.TemporaryDirectory(prefix="pot_test_release_") as td:
        root = os.path.join(td, "repo")
        out = os.path.join(td, "out")
        os.makedirs(root)
        os.makedirs(out)
        exes = ["PotassiumAutoPatch.exe", "Installer-Potassium.exe", "Arreglar-Potassium.exe", "PotassiumPatcherCLI.exe"]
        hashes = {"version": "0.2.10", "files": {}}
        for i, name in enumerate(exes):
            data = ("fake exe " + name + " " + str(i)).encode()
            p = os.path.join(out, name)
            with open(p, "wb") as f:
                f.write(data)
            hashes["files"][name] = {"path": p, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                                     "md5": hashlib.md5(data).hexdigest()}
        sources = ["potassium_core.py", "potassium_autopatch.py", "authsrv.py", "crack_ui.js",
                   "panel_bridge.py", "panel.js", "fflags_presets.py", "README.md"]
        for name in sources:
            with open(os.path.join(root, name), "w", encoding="utf-8") as f:
                f.write("# fake " + name + "\n")
        hashes_path = os.path.join(root, "build_hashes.json")
        with open(hashes_path, "w", encoding="utf-8") as f:
            json.dump(hashes, f, indent=2)
        r = subprocess.run([sys.executable, RELEASE_SCRIPT, "--hashes", hashes_path, "--root", root],
                           capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        check(r.returncode == 0, "release rc 0: " + (r.stdout or "") + (r.stderr or ""))
        vp = os.path.join(root, "version.json")
        check(os.path.isfile(vp), "version.json written")
        with open(vp, encoding="utf-8") as f:
            ver = json.load(f)
        check(ver["version"] == "0.2.10" and ver["notes"] == "notes_v0.2.10.md", "version 0.2.10")
        expected = exes + ["potassium_core.py", "potassium_autopatch.py", "authsrv.py", "crack_ui.js",
                           "panel_bridge.py", "panel.js", "fflags_presets.py"]
        check(sorted(ver["files"].keys()) == sorted(expected), "version files: " + str(list(ver["files"])))
        for name in expected:
            e = ver["files"][name]
            dp = os.path.join(root, "dist", name)
            check(os.path.isfile(dp), "dist file " + name)
            with open(dp, "rb") as f:
                data = f.read()
            check(e["sha256"] == hashlib.sha256(data).hexdigest(), "sha256 " + name)
            check(e["size"] == len(data), "size " + name)
            check(e["url"] == "https://github.com/ezurinho/potassium-crack/releases/latest/download/" + name, "url " + name)
        np = os.path.join(root, "notes_v0.2.10.md")
        check(os.path.isfile(np), "notes written")
        with open(np, encoding="utf-8") as f:
            notes = f.read()
        for marker in ("v0.2.10", "Potassium", "Local auth server", "No sign in", "No VPN", "Watcher + Crack Agent",
                       "Crack panel", "In-app panel", "Self-update hashes", "Auth safety guard",
                       "CurrentUser", "LocalMachine", "Root", "uninstall", "handshake"):
            check(marker in notes, "notes marker: " + marker)
        for name in exes + sources + ["version.json", "notes_v0.2.10.md"]:
            check(os.path.isfile(os.path.join(root, "dist", name)), "dist has " + name)
        with open(os.path.join(root, "dist", "Installer-Potassium.exe"), "rb") as f:
            check(f.read() == b"fake exe Installer-Potassium.exe 1", "exe copied from hashes path")
        # missing build_hashes.json fails cleanly
        r2 = subprocess.run([sys.executable, RELEASE_SCRIPT, "--hashes", os.path.join(td, "nope.json"), "--root", root],
                            capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW,
                            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        check(r2.returncode != 0 and "not found" in (r2.stderr or r2.stdout), "missing hashes fails")


def _snapshot(root):
    out = {}
    for base, dirs, files in os.walk(root):
        dirs.sort()
        for name in sorted(files):
            p = os.path.join(base, name)
            rel = os.path.relpath(p, root)
            with open(p, "rb") as f:
                out[rel] = hashlib.sha256(f.read()).hexdigest()
    return out


def test_patcher_status_sandbox():
    with tempfile.TemporaryDirectory(prefix="pot_test_patch_") as td:
        pot = os.path.join(td, "PotassiumInstall")
        os.makedirs(os.path.join(pot, "bin"))
        contents = {}
        for rel in core.REQUIRED_FILES:
            data = ("sandbox " + rel).encode()
            with open(core.rel_path(pot, rel), "wb") as f:
                f.write(data)
            contents[rel] = core.sha256(data)
        local = os.path.join(td, "Local", "Potassium")
        crack = os.path.join(local, "Crack")
        cfg = os.path.join(local, "Config")
        os.makedirs(crack)
        os.makedirs(cfg)
        hashes = os.path.join(crack, "hashes.json")
        with open(hashes, "w", encoding="utf-8") as f:
            json.dump({"files": {rel: {"sha256": h, "size": 0} for rel, h in contents.items()}}, f)
        hosts = os.path.join(td, "hosts")
        with open(hosts, "w", encoding="utf-8") as f:
            f.write("127.0.0.1 localhost\n" + core.hosts_apply_text("", True)[0])
        ca = os.path.join(td, "ca.crt")
        der = b"\x30\x82" + bytes(range(40))
        with open(ca, "w", encoding="utf-8") as f:
            f.write("-----BEGIN CERTIFICATE-----\n" + base64.b64encode(der).decode() + "\n-----END CERTIFICATE-----\n")
        appdata = os.path.join(td, "appdata")
        os.makedirs(appdata)
        user_bin = os.path.join(appdata, "user.bin")
        with open(user_bin, "w", encoding="utf-8") as f:
            json.dump({"jwt": core.fake_jwt("local"), "username": "local"}, f)
        watch = os.path.join(cfg, "potassium-crack-watch.json")
        with open(watch, "w", encoding="utf-8") as f:
            json.dump({"version": core.CRACK_VERSION, "ts": time.time(), "patched": True, "pot_dir": pot}, f)
        backups = os.path.join(td, "Backups")
        env = dict(os.environ)
        env.update({
            "POTASSIUM_DIR": pot,
            "POTASSIUM_LOCAL_DIR": local,
            "POTASSIUM_CONFIG_DIR": cfg,
            "POTASSIUM_HOSTS_FILE": hosts,
            "POTASSIUM_CA_CERT": ca,
            "POTASSIUM_APP_DATA": appdata,
            "POTASSIUM_USER_BIN": user_bin,
            "POTASSIUM_BACKUP_DIR": backups,
            "PYTHONDONTWRITEBYTECODE": "1",
        })
        before_tree = _snapshot(td)
        with open(hosts, "rb") as f:
            hosts_before = f.read()
        real_hosts = core.HOSTS_FILE
        real_stat = None
        if os.path.isfile(real_hosts):
            st = os.stat(real_hosts)
            real_stat = (st.st_size, st.st_mtime_ns)
        r = subprocess.run([sys.executable, PATCHER_CLI, "--dir", pot, "--status"], capture_output=True, text=True,
                           timeout=60, creationflags=NO_WINDOW, env=env, cwd=HERE)
        check(r.returncode in (0, 1), "patcher --status rc %s: %s" % (r.returncode, (r.stderr or "")[:300]))
        check("Traceback" not in (r.stderr or ""), "patcher --status no traceback: " + (r.stderr or "")[:300])
        out = r.stdout or ""
        check("Potassium Patcher status" in out, "status title")
        check(pot in out and crack in out, "status shows sandbox paths")
        rows = {}
        for line in out.splitlines():
            parts = line.strip().split(":", 2)
            if len(parts) >= 2:
                rows[parts[0].strip()] = line
        for key in ("files", "hashes", "hosts", "ca", "server", "user.bin", "heartbeat"):
            check(key in rows, "status row " + key)
        for key in ("files", "hashes", "hosts", "user.bin", "heartbeat"):
            check(": ok" in rows[key], "status row ok: " + rows[key])
        check(": fail" in rows["ca"], "ca not trusted in sandbox: " + rows["ca"])
        check(": fail" in rows["server"], "server not running in sandbox: " + rows["server"])
        check("OVERALL" in out and "NOT PATCHED" in out, "status overall not patched")
        check(local in out and real_hosts not in out, "status uses the sandbox paths")
        with open(hosts, "rb") as f:
            check(f.read() == hosts_before, "sandbox hosts not changed")
        check(_snapshot(td) == before_tree, "status did not write files")
        if real_stat is not None:
            st = os.stat(real_hosts)
            check((st.st_size, st.st_mtime_ns) == real_stat, "real hosts file not touched")
        # status on a missing folder still prints a report
        missing = os.path.join(td, "Nope")
        r2 = subprocess.run([sys.executable, PATCHER_CLI, "--dir", missing, "--status"], capture_output=True, text=True,
                            timeout=60, creationflags=NO_WINDOW, env=env, cwd=HERE)
        check(r2.returncode == 1 and "NOT PATCHED" in (r2.stdout or ""), "status missing dir not patched")
        check("Traceback" not in (r2.stderr or ""), "status missing dir no traceback")
        # --silent --status still prints the report
        r3 = subprocess.run([sys.executable, PATCHER_CLI, "--dir", pot, "--status", "--silent"], capture_output=True,
                            text=True, timeout=60, creationflags=NO_WINDOW, env=env, cwd=HERE)
        check("OVERALL" in (r3.stdout or ""), "silent status still prints report")


def test_patcher_apply_uninstall_sandbox():
    """apply -> status -> uninstall in a temp sandbox with fake hosts, CA, server and task."""
    with tempfile.TemporaryDirectory(prefix="pot_test_flow_") as td:
        pot = os.path.join(td, "PotassiumInstall")
        os.makedirs(os.path.join(pot, "bin"))
        for rel in core.REQUIRED_FILES:
            with open(core.rel_path(pot, rel), "wb") as f:
                f.write(("fake " + rel).encode())
        local = os.path.join(td, "Local", "Potassium")
        cfg = os.path.join(local, "Config")
        os.makedirs(cfg)
        hosts = os.path.join(td, "hosts")
        with open(hosts, "w", encoding="utf-8") as f:
            f.write("127.0.0.1 localhost\n")
        appdata = os.path.join(td, "appdata")
        os.makedirs(appdata)
        user_bin = os.path.join(appdata, "user.bin")
        orig_user = b'{"jwt":"real-old","username":"realuser"}'
        with open(user_bin, "wb") as f:
            f.write(orig_user)
        pdir = os.path.join(HERE, "patcher")
        if pdir not in sys.path:
            sys.path.insert(0, pdir)
        pp = load_module("PotassiumPatcher", PATCHER_MOD)
        state = {"ca_user": False, "ca_machine": False, "srv": False, "calls": []}
        attrs = ["POT_LOCAL_DIR", "CONFIG_DIR", "WATCH_FILE", "AGENT_FILE", "CRACK_SETTINGS_FILE", "SETTINGS_FILE",
                 "PID_FILE", "HOSTS_FILE", "BACKUP_DIR", "USER_BIN", "APP_DATA_DIR", "CA_CERT", "ca_cert_path",
                 "ca_trusted", "ca_trust", "certutil", "server_status", "server_start", "server_stop",
                 "setup_task_watcher", "task_delete", "watcher_stop", "file_version", "flush_dns", "REPO_DIR",
                 "SERVER_SCRIPT", "HASHES_FILE", "LIVE_HASHES_FILE", "fetch_live_hashes", "set_webview2_policy"]
        saved = {a: getattr(core, a) for a in attrs}
        orig_deploy = pp.deploy_runtime
        try:
            core.POT_LOCAL_DIR = local
            core.CONFIG_DIR = cfg
            core.WATCH_FILE = os.path.join(cfg, "potassium-crack-watch.json")
            core.AGENT_FILE = os.path.join(cfg, "potassium-crack-agent.json")
            core.CRACK_SETTINGS_FILE = os.path.join(cfg, "potassium-crack-settings.json")
            core.SETTINGS_FILE = os.path.join(local, "settings.json")
            core.PID_FILE = os.path.join(cfg, "potassium-authsrv.pid")
            core.HOSTS_FILE = hosts
            core.USER_BIN = user_bin
            core.APP_DATA_DIR = appdata
            core.CA_CERT = ""
            core.ca_cert_path = lambda: os.path.join(local, "Crack", "ca.crt")
            core.file_version = lambda p: None
            core.flush_dns = lambda: True
            core.LIVE_HASHES_FILE = os.path.join(cfg, "potassium-live-hashes.json")
            core.fetch_live_hashes = lambda timeout=3, urls=None: {}
            core.set_webview2_policy = lambda enable=True, **kw: (
                state["calls"].append(["webview2_policy", enable]) or {"ok": True, "detail": "policy fake"})

            def fake_certutil(args, timeout=60):
                state["calls"].append(["certutil"] + list(args))
                return 0, "ok"

            def fake_ca_trusted(cert_path=None):
                ok = state["ca_user"] and state["ca_machine"]
                return {"ok": ok, "machine": state["ca_machine"], "user": state["ca_user"],
                        "thumbprint": "A" * 40, "cert": cert_path,
                        "detail": "trusted in CurrentUser + LocalMachine Root" if ok else "not trusted",
                        "hint": "" if state["ca_machine"] else core.MACHINE_ROOT_HINT}

            def fake_ca_trust(enable=True, cert_path=None, stores="both"):
                state["calls"].append(["ca_trust", bool(enable), stores])
                if enable:
                    if stores in ("both", "machine"):
                        state["ca_machine"] = True
                    if stores in ("both", "user"):
                        state["ca_user"] = True
                else:
                    if stores in ("both", "machine"):
                        state["ca_machine"] = False
                    if stores in ("both", "user"):
                        state["ca_user"] = False
                ok = (state["ca_user"] and state["ca_machine"]) if enable else (
                    not state["ca_user"] and not state["ca_machine"])
                if enable:
                    detail = "trusted in CurrentUser + LocalMachine Root" if ok else "trusted (fake)"
                else:
                    detail = ("certificate removed from CurrentUser + LocalMachine Root" if ok
                              else "certificate removed (fake)")
                return {"ok": ok, "machine": state["ca_machine"], "user": state["ca_user"],
                        "thumbprint": "A" * 40, "cert": cert_path, "detail": detail, "hint": ""}

            def fake_server_status(**kw):
                return {"running": state["srv"], "pid": 4242 if state["srv"] else None,
                        "version": core.CRACK_VERSION if state["srv"] else None, "port": 443,
                        "pid_alive": state["srv"], "listening": state["srv"],
                        "pid_file": kw.get("pid_file") or core.PID_FILE, "ts": time.time()}

            def fake_start(pot_dir=None, **kw):
                state["srv"] = True
                state["calls"].append(["server_start"])
                return {"ok": True, "started": True, "detail": "server started (fake)"}

            def fake_stop(**kw):
                state["srv"] = False
                state["calls"].append(["server_stop"])
                return {"ok": True, "stopped": True, "detail": "server stopped (fake)"}

            def fake_setup(pot_dir=None, start=True):
                state["calls"].append(["setup_task_watcher", pot_dir])
                return {"ok": True, "detail": "task PotassiumAutoPatch registered (task xml); watcher started (pid 555)"}

            core.certutil = fake_certutil
            core.ca_trusted = fake_ca_trusted
            core.ca_trust = fake_ca_trust
            core.server_status = fake_server_status
            core.server_start = fake_start
            core.server_stop = fake_stop
            core.setup_task_watcher = fake_setup
            core.task_delete = lambda: (state["calls"].append(["task_delete"]) or {"ok": True, "detail": "task deleted"})
            core.watcher_stop = lambda **kw: (state["calls"].append(["watcher_stop"]) or {"ok": True, "detail": "watcher stopped"})

            def deploy_wrap(cdir=None):
                r = orig_deploy(cdir)
                hashes = {}
                for rel in core.REQUIRED_FILES:
                    p = core.rel_path(pot, rel)
                    hashes[rel] = {"sha256": core.sha256_file(p), "size": os.path.getsize(p)}
                with open(os.path.join(core.crack_dir(), "hashes.json"), "w", encoding="utf-8") as f:
                    json.dump({"files": hashes}, f)
                return r
            pp.deploy_runtime = deploy_wrap

            lines = []
            res = pp.apply_crack(pot, log=lines.append)
            check(res["ok"], "apply ok: " + " | ".join(lines))
            check(len(res["steps"]) == 9 and all(s["ok"] for s in res["steps"]), "apply 9 steps ok")
            check(state["srv"] and state["ca_user"] and state["ca_machine"],
                  "apply started server and trusted ca in both stores (fake)")
            check(["ca_trust", True, "both"] in state["calls"], "apply trusts CA in both stores")
            for rel in ("authsrv.py", "potassium_core.py", "potassium_autopatch.py", "hashes.json",
                        "api_server.py", "certs.py", "certstore.py", "ca.crt", "server.crt", "server.key",
                        "wss_auth.py", "static_key.json", "panel_bridge.py", "panel.js"):
                check(os.path.isfile(os.path.join(local, "Crack", rel)), "deployed Crack/" + rel)
            check(os.path.isfile(os.path.join(local, "Crack", "Backups", "user.bin.orig")), "user.bin backed up")
            check(os.path.isfile(os.path.join(local, "Crack", "Backups", "Potassium.exe")), "Potassium.exe backed up")
            with open(os.path.join(local, "Crack", "Backups", "user.bin.orig"), "rb") as f:
                check(f.read() == orig_user, "user.bin.orig is the real session")
            check(any(c[0] == "setup_task_watcher" for c in state["calls"]), "task + watcher setup called")
            check(core.hosts_check(hosts)["ok"], "hosts block added in sandbox")

            patched, slines = pp.status_lines(pot)
            check(patched, "status patched after apply: " + " | ".join(slines))
            ca_line = [l for l in slines if l.strip().startswith("ca")][0]
            check("trusted in CurrentUser + LocalMachine Root" in ca_line,
                  "status ca shows both stores: " + ca_line)

            state["calls"].clear()
            ulines = []
            ures = pp.uninstall_crack(pot, log=ulines.append)
            check(ures["ok"], "uninstall ok: " + " | ".join(ulines))
            calls = [c[0] for c in state["calls"]]
            check("watcher_stop" in calls and "task_delete" in calls and "server_stop" in calls, "uninstall stops watcher/task/server")
            check(["webview2_policy", False] in state["calls"], "uninstall removes webview2 policy")
            check(["ca_trust", False, "both"] in state["calls"], "uninstall removes CA from both stores")
            check(not state["srv"] and not state["ca_user"] and not state["ca_machine"],
                  "uninstall stopped server and removed ca in both stores (fake)")
            with open(hosts, encoding="utf-8") as f:
                htxt = f.read()
            check("potassium.pro" not in htxt and "POTASSIUM-CRACK" not in htxt and "127.0.0.1 localhost" in htxt,
                  "hosts block removed, other lines kept")
            with open(user_bin, "rb") as f:
                check(f.read() == orig_user, "user.bin restored from backup")
            backups = os.path.join(local, "Crack", "Backups")
            check(os.path.isdir(backups) and os.path.isfile(os.path.join(backups, "Potassium.exe")), "Backups kept")
            check(os.listdir(os.path.join(local, "Crack")) == ["Backups"], "only Backups left in Crack")
            check(not os.path.exists(os.path.join(local, "Crack", "authsrv.py")), "authsrv.py removed from Crack")
            check(not os.path.exists(os.path.join(local, "https")), "no https folder left")
            check(not os.path.exists(os.path.join(local, "wss")), "no wss folder left")
            check(not os.path.exists(os.path.join(cfg, "potassium-crack-watch.json")), "crack config files removed")
            check(os.path.isfile(os.path.join(HERE, "authsrv.py")), "repo authsrv.py untouched")
            check(os.path.isfile(os.path.join(os.path.dirname(HERE), "https", "api_server.py")), "repo https untouched")
            check(os.path.isfile(os.path.join(os.path.dirname(HERE), "wss", "wss_auth.py")), "repo wss untouched")
        finally:
            pp.deploy_runtime = orig_deploy
            for a, v in saved.items():
                setattr(core, a, v)


TESTS = [
    ("compile_imports", test_compile_and_imports),
    ("release_generator", test_release_generator),
    ("patcher_status", test_patcher_status_sandbox),
    ("patcher_flow", test_patcher_apply_uninstall_sandbox),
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
    print("BUILD TOOLS OK (%d checks)" % CHECKS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
