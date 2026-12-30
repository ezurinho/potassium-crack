# Potassium Crack v0.1.0

Local auth server for Potassium 2.7.x on Windows. No sign in, no VPN, no real account.

## What is new

- **Local auth server**: HTTPS API and WSS auth on 127.0.0.1:443, split by server name.
- **No sign in**: a local session (user.bin) and a local certificate skip the login screen.
- **No VPN**: only `auth-3430394859384.potassium.pro` goes to 127.0.0.1 with the POTASSIUM-CRACK hosts block; api, files, chat and telemetry stay on the real servers.
- **Repair in the installer**: the Installer GUI has Install and Repair buttons, and `Installer-Potassium.exe --repair` runs the same repair hidden.
- **Watcher + Crack Agent**: hidden PotassiumAutoPatch task with heartbeat, auto-update and auto-repair.
- **Crack panel**: live status, Diagnose, Run agent now, Check for update, Logs, Start watcher, Arreglar (fallback), Restore original and Uninstall.

## Files

| File | What it does |
|---|---|
| Installer-Potassium.exe | Fresh PC install and Repair button: copies the crack, backs up files, sets hosts, certificate, user.bin, server and watcher. |
| PotassiumPatcherCLI.exe | Console patcher for an existing Potassium folder (--dir, --status, --uninstall). |
| PotassiumAutoPatch.exe | Hidden watcher and Crack Agent. |
| potassium_core.py, potassium_autopatch.py, authsrv.py | Sources. |

Arreglar-Potassium.exe is still included as a fallback repair app.

## Notes

- Built for Potassium 2.7.x (UI 1.8.1). If Potassium updates, update hashes.json.
- Uninstall removes the hosts block, the certificate and the PotassiumAutoPatch task. Potassium files are not changed.
