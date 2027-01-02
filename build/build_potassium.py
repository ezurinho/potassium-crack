#!/usr/bin/env python3
"""Potassium crack build script: builds the release exes with PyInstaller in process.

Usage: python build_potassium.py <step>
Steps:
  autopatch  -> dist\\PotassiumAutoPatch.exe   (hidden watcher + Crack Agent)
  installer  -> dist\\Installer-Potassium.exe  (fresh PC installer, embeds the runtime files)
  fix        -> dist\\Arreglar-Potassium.exe   (one click fix)
  patcher    -> dist\\PotassiumPatcherCLI.exe  (console patcher for an existing install)
  all        -> runs autopatch, installer, fix, patcher in order
  hashes     -> rebuilds build_hashes.json from the exes already in dist\\

PyInstaller runs in this process: pyi_noiso.py (Madium root) disables the
isolated child Python that dies under load. Logs go to build_<step>.log and
size/sha256/md5 per exe go to build_hashes.json.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
POT_DIR = os.path.dirname(ROOT)
HTTPS_DIR = os.path.join(POT_DIR, "https")
WSS_DIR = os.path.join(POT_DIR, "wss")
DIST = os.path.join(ROOT, "dist")
PYI_WORK = os.path.join(HERE, "pyi")
HASHES_FILE = os.path.join(ROOT, "build_hashes.json")
MADIUM_ROOT = r"C:\Users\Administrator\.capy\work\madium-crack"
NO_WINDOW = 0x08000000
VERSION = "0.2.10"

STEPS = ("autopatch", "installer", "fix", "patcher", "all", "hashes")
EXE_NAMES = {
    "autopatch": "PotassiumAutoPatch.exe",
    "installer": "Installer-Potassium.exe",
    "fix": "Arreglar-Potassium.exe",
    "patcher": "PotassiumPatcherCLI.exe",
}
REPO_DATA = ("potassium_core.py", "potassium_autopatch.py", "authsrv.py", "hashes.json", "crack_ui.js",
             "panel_bridge.py", "panel.js", "fflags_presets.py")
HTTPS_DATA = ("api_server.py", "certs.py", "ca.crt", "server.crt", "server.key")
WSS_DATA = ("wss_auth.py", "static_key.json")


def data_files(include_watcher=False):
    """(src, dest) pairs added to the bundle: flat names plus repo/https/wss folders."""
    out = []

    def add(src, dest):
        if os.path.isfile(src):
            out.append((src, dest))

    for name in REPO_DATA:
        src = os.path.join(ROOT, name)
        add(src, ".")
        add(src, "repo")
    for name in HTTPS_DATA:
        src = os.path.join(HTTPS_DIR, name)
        add(src, ".")
        add(src, "https")
    add(os.path.join(HTTPS_DIR, "ca.key"), "https")
    for name in WSS_DATA:
        src = os.path.join(WSS_DIR, name)
        add(src, ".")
        add(src, "wss")
    certstore_src = os.path.join(ROOT, "certstore.py")
    if not os.path.isfile(certstore_src):
        certstore_src = os.path.join(POT_DIR, "integration", "certstore.py")
    add(certstore_src, ".")
    if include_watcher:
        exe = os.path.join(DIST, "PotassiumAutoPatch.exe")
        if os.path.isfile(exe):
            out.append((exe, "."))
            out.append((exe, "repo"))
    return out


def _require(path, label):
    if not os.path.isfile(path):
        raise SystemExit("missing %s (%s)" % (label, path))


def _add_data(args, files):
    for src, dest in files:
        args += ["--add-data", "%s;%s" % (src, dest)]


def pyi_cmd(step):
    name = EXE_NAMES[step]
    work = os.path.join(PYI_WORK, step)
    args = ["--noconfirm", "--onefile", "--name", name[:-4],
            "--distpath", DIST, "--workpath", work, "--specpath", work,
            "--paths", ROOT]
    if step == "autopatch":
        args.append("--windowed")
        _add_data(args, data_files(include_watcher=False))
        args.append(os.path.join(ROOT, "potassium_autopatch.py"))
        return args
    if step == "installer":
        src = os.path.join(ROOT, "installer", "PotassiumSetup.py")
        _require(src, "installer\\PotassiumSetup.py")
        _require(os.path.join(DIST, "PotassiumAutoPatch.exe"), "dist\\PotassiumAutoPatch.exe (run the autopatch step first)")
        args += ["--windowed", "--uac-admin", "--paths", os.path.dirname(src)]
        _add_data(args, data_files(include_watcher=True))
        args.append(src)
        return args
    if step == "fix":
        src = os.path.join(ROOT, "fix", "Arreglar-Potassium.py")
        _require(src, "fix\\Arreglar-Potassium.py")
        _require(os.path.join(DIST, "PotassiumAutoPatch.exe"), "dist\\PotassiumAutoPatch.exe (run the autopatch step first)")
        args += ["--windowed", "--uac-admin", "--paths", os.path.dirname(src)]
        inst = os.path.join(ROOT, "installer")
        if os.path.isdir(inst):
            args += ["--paths", inst]
            setup_py = os.path.join(inst, "PotassiumSetup.py")
            if os.path.isfile(setup_py):
                _add_data(args, [(setup_py, ".")])
        _add_data(args, data_files(include_watcher=True))
        args.append(src)
        return args
    if step == "patcher":
        src = os.path.join(ROOT, "patcher", "PotassiumPatcherCLI.py")
        _require(src, "patcher\\PotassiumPatcherCLI.py")
        args += ["--console", "--paths", os.path.dirname(src)]
        _add_data(args, data_files(include_watcher=True))
        args.append(src)
        return args
    raise ValueError("unknown step: %s" % step)


def _run_pyinstaller(args, log_path):
    """Run PyInstaller.__main__.run in this process (pyi_noiso, no isolated child)."""
    if MADIUM_ROOT not in sys.path:
        sys.path.insert(0, MADIUM_ROOT)
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    rc = 0
    with open(log_path, "w", encoding="utf-8") as lf:
        old_out, old_err = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = lf, lf
        try:
            import pyi_noiso  # noqa: F401  (must be imported before PyInstaller.__main__)
            from PyInstaller.__main__ import run as pyi_run
            pyi_run(args)
        except SystemExit as e:
            rc = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        except Exception:
            import traceback
            traceback.print_exc()
            rc = 1
        finally:
            sys.stdout, sys.stderr = old_out, old_err
    return rc


def file_hashes(path):
    h256 = hashlib.sha256()
    h5 = hashlib.md5()
    size = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h256.update(chunk)
            h5.update(chunk)
            size += len(chunk)
    return {"size": size, "sha256": h256.hexdigest(), "md5": h5.hexdigest()}


def load_hashes():
    try:
        with open(HASHES_FILE, "r", encoding="utf-8") as f:
            j = json.load(f)
        if isinstance(j, dict) and isinstance(j.get("files"), dict):
            return j
        if isinstance(j, dict):
            return {"version": VERSION, "files": j}
    except Exception:
        pass
    return {"version": VERSION, "files": {}}


def save_hashes(data):
    data["version"] = VERSION
    data["ts"] = time.time()
    with open(HASHES_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def record_exe(step, exe_path=None):
    name = EXE_NAMES[step]
    path = exe_path or os.path.join(DIST, name)
    if not os.path.isfile(path):
        return None
    info = file_hashes(path)
    info["path"] = path
    data = load_hashes()
    data["files"][name] = info
    save_hashes(data)
    return info


def build_step(step):
    if step not in EXE_NAMES:
        print("unknown step: %s" % step)
        return 2
    name = EXE_NAMES[step]
    log_path = os.path.join(ROOT, "build_%s.log" % step)
    t0 = time.time()
    try:
        args = pyi_cmd(step)
    except SystemExit as e:
        print("%s: %s" % (name, e))
        return 1
    os.makedirs(DIST, exist_ok=True)
    os.makedirs(os.path.join(PYI_WORK, step), exist_ok=True)
    rc = _run_pyinstaller(args, log_path)
    exe = os.path.join(DIST, name)
    if rc == 0 and not os.path.isfile(exe):
        rc = 1
    if rc != 0:
        print("%s: FAILED rc=%s (see %s)" % (name, rc, log_path))
        return rc or 1
    info = record_exe(step, exe)
    print("%s: %d bytes  sha256 %s  md5 %s  (%.1fs)" % (name, info["size"], info["sha256"], info["md5"], time.time() - t0))
    return 0


def collect_hashes():
    data = load_hashes()
    count = 0
    for step, name in EXE_NAMES.items():
        p = os.path.join(DIST, name)
        if not os.path.isfile(p):
            print("%s: missing in %s" % (name, DIST))
            continue
        info = file_hashes(p)
        info["path"] = p
        data["files"][name] = info
        print("%s: %d bytes  sha256 %s  md5 %s" % (name, info["size"], info["sha256"], info["md5"]))
        count += 1
    save_hashes(data)
    return 0 if count else 1


def build_all():
    rc = 0
    for step in ("autopatch", "installer", "fix", "patcher"):
        r = subprocess.run([sys.executable, os.path.abspath(__file__), step], creationflags=NO_WINDOW)
        if r.returncode != 0:
            rc = r.returncode
            break
    return rc


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="build_potassium.py",
        description="Build the Potassium crack exes with PyInstaller in process (pyi_noiso).",
        epilog="Steps: autopatch, installer, fix, patcher, all, hashes.")
    p.add_argument("step", nargs="?", default=None, choices=list(STEPS), help="step to build (default: show help)")
    args = p.parse_args(argv)
    if not args.step:
        p.print_help()
        return 0
    if args.step == "all":
        return build_all()
    if args.step == "hashes":
        return collect_hashes()
    return build_step(args.step)


if __name__ == "__main__":
    raise SystemExit(main())
