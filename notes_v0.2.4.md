# Potassium Crack v0.2.4

Local auth server for Potassium 2.7.x on Windows. No sign in, no VPN, no real account.

## What is new in v0.2.4

- **One Crack panel for both cracks**: the Potassium panel now looks and works like the Madium Crack panel. Same header, same status grid, same button rows, same output box.
- **New status rows**: Update (`ok · latest v0.2.4`, `v0.2.5 is out` or `failed: ...`) and Failed (the last problem the agent could not fix, or `none`).
- **New buttons**: Repair everything, Changelog (loads the latest GitHub release notes), Logs (last lines of the logs), Copy diagnostics (status + log summary to the clipboard), Pause 1 h (pauses auto-repair for one hour) and Restore original.
- **Update now flow**: when a newer version is out, the panel shows Update now and Open download page, like Madium. Update now asks the watcher to update and waits for the new version.
- **Auto-update covers `crack_ui.js`**: the self-update list now also includes `crack_ui.js`, and the panel helper restarts after the panel files change.
- **Pause 1 h**: new setting `crack.pause_until` (epoch seconds). While paused the Crack Agent still checks and reports and says `auto-repair is paused`; Run agent now still fixes.
- **Panel helper API**: new `/logs`, `/changelog` and `/setting` endpoints, plus `update`, `pause` and `restore` actions. `/status` now has `update`, `pause_until` and `failed`.
- **Heartbeat**: the watch file now has `update_ok`, `update_error`, `update_ts`, `update_available` and `paused_until`.

## Kept from v0.2.3

- **Lighter watcher**: one cached Toolhelp snapshot, cached file hashes and longer sleeps.
- **EC P-256 CA certificate**: `ca.crt` is an ECDSA P-256 root CA, trusted in CurrentUser Root and LocalMachine Root.
- **Self-update hashes**: when Potassium updates its own files, the crack accepts and records the live `/hashes`.
- **Auth safety guard**: attach waits for the verified WSS handshake on the current `bin\Potassium.dll`.

## Notes

- Same files as v0.2.3: `PotassiumAutoPatch.exe`, `Installer-Potassium.exe`, `Arreglar-Potassium.exe`, `PotassiumPatcherCLI.exe`, `potassium_core.py`, `potassium_autopatch.py`, `authsrv.py`, `crack_ui.js`, `panel_bridge.py`, `panel.js`.
- Uninstall removes the hosts block, the certificate from CurrentUser Root and LocalMachine Root, the in-app panel helper, the WebView2 debug policy, the PotassiumAutoPatch task and the auth state files. Potassium files are not changed.
