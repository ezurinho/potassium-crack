#!/usr/bin/env python3
"""Write the release files for Potassium Crack from build_hashes.json.

- version.json: version 0.2.2, files with sha256/size/url for GitHub releases.
- notes_v0.2.2.md: short English release notes.
- dist\\: copy the exes and sources.

Usage: python make_release_files.py [--hashes PATH] [--root DIR] [--version 0.2.2]
"""
import argparse
import hashlib
import json
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
VERSION = "0.2.2"
REPO_URL = "https://github.com/ezurinho/potassium-crack"
DOWNLOAD_URL = REPO_URL + "/releases/latest/download/"
EXES = ["PotassiumAutoPatch.exe", "Installer-Potassium.exe", "Arreglar-Potassium.exe", "PotassiumPatcherCLI.exe"]
SOURCES = ["potassium_core.py", "potassium_autopatch.py", "authsrv.py", "crack_ui.js",
           "panel_bridge.py", "panel.js"]
VERSION_FILES = EXES + SOURCES


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_hashes(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        j = json.load(f)
    files = j.get("files") if isinstance(j, dict) and isinstance(j.get("files"), dict) else j
    if not isinstance(files, dict):
        raise SystemExit("bad build_hashes.json: %s" % path)
    return {name: info for name, info in files.items() if isinstance(info, dict)}


def find_file(name, hashes, root, dist):
    """Where the real file is: build_hashes path, dist\\name or root\\name."""
    cands = []
    entry = hashes.get(name) or {}
    if entry.get("path"):
        cands.append(entry["path"])
    cands += [os.path.join(dist, name), os.path.join(root, name)]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def build_notes(version=VERSION):
    return """# Potassium Crack v%s

Local auth server for Potassium 2.7.x on Windows. No sign in, no VPN, no real account.

## What is new in v0.2.2

- **EC P-256 CA certificate**: `ca.crt` is now an ECDSA P-256 root CA. Its PEM is 664 bytes, so it fits in the 969-byte root CA slot that the live 2.7.6 executor DLL builds in memory. `server.crt` and `server.key` are RSA 2048 and signed by this CA, with the same 5 names.
- **Embedded CA patch finding**: the executor DLL decrypts a 969-byte WE1 root CA PEM into a private heap block at init. The hidden test overwrites that block with our 664-byte EC CA PEM plus newline padding before the token is sent. TLS, the WebSocket upgrade and the token are now accepted (`wss.log`: `auth_header=present mode=raw token_len=215`).
- **CA trusted in CurrentUser + LocalMachine Root**: install and repair trust `ca.crt` in both Root stores, and uninstall removes it from both.
- **Silent certificate helper**: `certstore.py` adds, finds and removes the CA in CurrentUser Root and LocalMachine Root with CryptoAPI (`--machine` for LocalMachine). No certutil window.
- **Install and Repair**: add the CA to both stores. If the tool is not admin, the machine Root step logs `machine Root: not admin` and the rest of the install still runs.
- **Diagnose and panel**: show CurrentUser Root and LocalMachine Root state. The certificate is ok only when both stores have the CA, with the hint `CA not trusted in LocalMachine Root (run Repair as admin)` when machine Root is missing.
- **Uninstall**: removes the CA from CurrentUser Root and LocalMachine Root. A not-admin machine error is reported, not fatal.
- **Auth safety guard unchanged**: attach still waits for the verified WSS handshake on the current `bin\\Potassium.dll`. The 2.7.6 handshake is not done yet: after the token, the DLL does not answer the step 1 challenge, so attach stays blocked.

## Base features

- **Local auth server**: HTTPS API and WSS auth on 127.0.0.1:443, split by server name.
- **No sign in**: a local session (user.bin) and a local certificate skip the login screen.
- **No VPN**: only `auth-3430394859384.potassium.pro` goes to 127.0.0.1 with the POTASSIUM-CRACK hosts block; api, files, chat and telemetry stay on the real servers.
- **Repair in the installer**: the Installer GUI has Install and Repair buttons, and `Installer-Potassium.exe --repair` runs the same repair hidden.
- **Watcher + Crack Agent**: hidden PotassiumAutoPatch task with heartbeat, auto-update and auto-repair.
- **Crack panel**: live status, Diagnose, Run agent now, Check for update, Logs, Start watcher, Arreglar (fallback), Restore original and Uninstall.
- **In-app panel**: a new **Potassium Crack** button inside the Potassium window with Repair, Diagnose, Run agent now, Check for update, Start watcher and Uninstall. It talks to a hidden local helper on 127.0.0.1:18445 with a random token.
- **Self-update hashes**: when Potassium updates its own files, the crack checks the live /hashes list, accepts the new hashes, records them in hashes.json and never overwrites or downgrades the Potassium files.
- **Elevated watcher**: the PotassiumAutoPatch task runs with the highest available rights so the in-app panel and Repair work.

## Files

| File | What it does |
|---|---|
| Installer-Potassium.exe | Fresh PC install and Repair button: copies the crack, backs up files, sets hosts, certificate, user.bin, server, watcher and the in-app panel. |
| PotassiumPatcherCLI.exe | Console patcher for an existing Potassium folder (--dir, --status, --uninstall). |
| PotassiumAutoPatch.exe | Hidden watcher, Crack Agent and WSS auth log watcher. |
| potassium_core.py, potassium_autopatch.py, authsrv.py | Sources. |
| panel_bridge.py, panel.js | Hidden in-app panel helper, attach guard and panel script. |

Arreglar-Potassium.exe is still included as a fallback repair app.

## Notes

- Built for Potassium 2.7.x (UI 1.8.1). If Potassium updates its own files, the crack accepts and records the live hashes. A new `bin\\Potassium.dll` sha invalidates the auth verification until the hidden test passes again.
- **EC CA test certs**: `ca.crt` is ECDSA P-256 (664 bytes PEM, SHA-1 `7F364B715C12FBB2627ABDCC3DBAB3F8AE0638F2`). `server.crt` (1204 bytes) and `server.key` are RSA 2048 signed by it. The hidden test writes this CA into the DLL's 969-byte embedded WE1 root CA block in memory, padded with newlines to 969 bytes.
- **Still open**: 2.7.6 protocol mismatch. After the WebSocket upgrade and token, the server sends step 1 and the DLL sends no step 2 reply (`recv_timeout`, `error_code=8`). The auth safety guard still blocks attach until the full handshake logs `auth ok`.
- Uninstall removes the hosts block, the certificate from CurrentUser Root and LocalMachine Root, the in-app panel helper, the WebView2 debug policy, the PotassiumAutoPatch task and the auth state files. Potassium files are not changed.
""" % version


def make_release(hashes_path=None, root=None, version=VERSION):
    root = os.path.abspath(root or REPO_ROOT)
    hashes_path = os.path.abspath(hashes_path or os.path.join(root, "build_hashes.json"))
    dist = os.path.join(root, "dist")
    if not os.path.isfile(hashes_path):
        raise SystemExit("build_hashes.json not found: %s (run build_potassium.py first)" % hashes_path)
    hashes = load_hashes(hashes_path)
    os.makedirs(dist, exist_ok=True)
    copied, missing = [], []
    for name in EXES:
        src = find_file(name, hashes, root, dist)
        if not src:
            missing.append(name)
            continue
        dst = os.path.join(dist, name)
        if os.path.abspath(src) != os.path.abspath(dst):
            shutil.copyfile(src, dst)
        copied.append(name)
    for name in SOURCES + ["README.md"]:
        src = os.path.join(root, name)
        if not os.path.isfile(src):
            if name in SOURCES:
                missing.append(name)
            continue
        dst = os.path.join(dist, name)
        if os.path.abspath(src) != os.path.abspath(dst):
            shutil.copyfile(src, dst)
        copied.append(name)
    files = {}
    for name in VERSION_FILES:
        p = os.path.join(dist, name)
        if not os.path.isfile(p):
            continue
        sha = sha256_file(p)
        files[name] = {"sha256": sha, "size": os.path.getsize(p), "url": DOWNLOAD_URL + name}
    ver = {"version": version, "notes": "notes_v%s.md" % version, "files": files}
    version_path = os.path.join(root, "version.json")
    with open(version_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(ver, f, indent=2)
    notes_path = os.path.join(root, "notes_v%s.md" % version)
    with open(notes_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(build_notes(version))
    for src, name in ((version_path, "version.json"), (notes_path, "notes_v%s.md" % version)):
        dst = os.path.join(dist, name)
        if os.path.abspath(src) != os.path.abspath(dst):
            shutil.copyfile(src, dst)
    return {"ok": not missing, "root": root, "dist": dist, "version": ver, "notes": notes_path,
            "copied": copied, "missing": missing}


def main(argv=None):
    p = argparse.ArgumentParser(description="Write version.json, notes and dist files for Potassium Crack.")
    p.add_argument("--hashes", default=None, help="build_hashes.json (default: repo\\build_hashes.json)")
    p.add_argument("--root", default=None, help="repo folder for version.json, notes and dist (default: repo root)")
    p.add_argument("--version", default=VERSION, help="release version (default: %s)" % VERSION)
    args = p.parse_args(argv)
    res = make_release(hashes_path=args.hashes, root=args.root, version=args.version)
    print("version.json: %d files" % len(res["version"]["files"]))
    print("notes: %s" % res["notes"])
    print("dist: %s (%d files)" % (res["dist"], len(res["copied"])))
    if res["missing"]:
        print("missing: " + ", ".join(res["missing"]))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
