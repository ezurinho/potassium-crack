# Potassium Crack v0.2.2

Local auth server for Potassium 2.7.x on Windows. No sign in, no VPN, no real account.

## What is new in v0.2.2

- **EC P-256 CA certificate**: `ca.crt` is now an ECDSA P-256 root CA. Its PEM is 664 bytes, so it fits in the 969-byte root CA slot that the live 2.7.6 executor DLL builds in memory. `server.crt` and `server.key` are RSA 2048 and signed by this CA, with the same 5 names.
- **Embedded CA patch finding**: the executor DLL decrypts a 969-byte WE1 root CA PEM into a private heap block at init. The hidden test overwrites that block with our 664-byte EC CA PEM plus newline padding before the token is sent. TLS, the WebSocket upgrade and the token are now accepted (`wss.log`: `auth_header=present mode=raw token_len=215`).
- **CA trusted in CurrentUser + LocalMachine Root**: install and repair trust `ca.crt` in both Root stores, and uninstall removes it from both.
- **Silent certificate helper**: `certstore.py` adds, finds and removes the CA in CurrentUser Root and LocalMachine Root with CryptoAPI (`--machine` for LocalMachine). No certutil window.
- **Install and Repair**: add the CA to both stores. If the tool is not admin, the machine Root step logs `machine Root: not admin` and the rest of the install still runs.
- **Diagnose and panel**: show CurrentUser Root and LocalMachine Root state. The certificate is ok only when both stores have the CA, with the hint `CA not trusted in LocalMachine Root (run Repair as admin)` when machine Root is missing.
- **Uninstall**: removes the CA from CurrentUser Root and LocalMachine Root. A not-admin machine error is reported, not fatal.
- **Auth safety guard unchanged**: attach still waits for the verified WSS handshake on the current `bin\Potassium.dll`. The 2.7.6 handshake is not done yet: after the token, the DLL does not answer the step 1 challenge, so attach stays blocked.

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

- Built for Potassium 2.7.x (UI 1.8.1). If Potassium updates its own files, the crack accepts and records the live hashes. A new `bin\Potassium.dll` sha invalidates the auth verification until the hidden test passes again.
- **EC CA test certs**: `ca.crt` is ECDSA P-256 (664 bytes PEM, SHA-1 `7F364B715C12FBB2627ABDCC3DBAB3F8AE0638F2`). `server.crt` (1204 bytes) and `server.key` are RSA 2048 signed by it. The hidden test writes this CA into the DLL's 969-byte embedded WE1 root CA block in memory, padded with newlines to 969 bytes.
- **Still open**: 2.7.6 protocol mismatch. After the WebSocket upgrade and token, the server sends step 1 and the DLL sends no step 2 reply (`recv_timeout`, `error_code=8`). The auth safety guard still blocks attach until the full handshake logs `auth ok`.
- Uninstall removes the hosts block, the certificate from CurrentUser Root and LocalMachine Root, the in-app panel helper, the WebView2 debug policy, the PotassiumAutoPatch task and the auth state files. Potassium files are not changed.
