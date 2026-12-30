# Potassium Crack v0.2.1

Local auth server for Potassium 2.7.x on Windows. No sign in, no VPN, no real account.

## What is new in v0.2.1

- **Auth safety guard**: the app only lets Potassium attach when the WSS auth handshake is verified on the current `bin\Potassium.dll`. Until then the in-app helper blocks the `attach` call, so Roblox never gets the Authentication Error dialog and never crashes from a failed auth.
- **Verified state file**: `Config\potassium-auth-verified.json` stores `ok`, `ts`, `dll_sha` and `by`. A missing file or a different `bin\Potassium.dll` sha means "not verified".
- **WSS log watcher**: the watcher reads new `wss.log` lines. `auth ok` marks the handshake verified and removes the error file. An error line with `error_code=` writes `Config\potassium-auth-error.json`, clears the verified state and logs `AUTH ERROR code=N: attach disabled`.
- **Clean WSS error path**: every handshake error sends the encrypted error envelope when a session key exists (plaintext fallback only for step 1/2) and closes with code 1000.
- **Panel Auth row**: the in-app panel shows Auth: Verified or Not verified — attach blocked, plus a warning banner that tells you to run the hidden test first.
- **Installer**: a fresh install never verifies auth. Repair keeps a verified file only while `bin\Potassium.dll` still matches.
- **Agent case**: `auth_error` -> `disable_attach` keeps attach disabled. It never loops and never re-enables attach.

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
- Uninstall removes the hosts block, the certificate, the in-app panel helper, the WebView2 debug policy, the PotassiumAutoPatch task and the auth state files. Potassium files are not changed.
