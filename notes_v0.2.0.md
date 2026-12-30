# Potassium Crack v0.2.0

Local auth server for Potassium 2.7.x on Windows. No sign in, no VPN, no real account.

## What is new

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
| PotassiumAutoPatch.exe | Hidden watcher and Crack Agent. |
| potassium_core.py, potassium_autopatch.py, authsrv.py | Sources. |
| panel_bridge.py, panel.js | Hidden in-app panel helper and panel script. |

Arreglar-Potassium.exe is still included as a fallback repair app.

## Notes

- Built for Potassium 2.7.x (UI 1.8.1). If Potassium updates its own files, the crack accepts and records the live hashes.
- Uninstall removes the hosts block, the certificate, the in-app panel helper, the WebView2 debug policy and the PotassiumAutoPatch task. Potassium files are not changed.
