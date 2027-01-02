# Potassium Crack v0.2.5

Local auth server for Potassium 2.7.x on Windows. No sign in, no VPN, no real account.

## What is new in v0.2.5

- **Roblox presets in the Crack panel**: one click sets Roblox Fast Flags for every Roblox install on the PC. Buttons: Max FPS, Low ping, Low graphics, D3D11, All (fps + ping + low + d3d11) and Restore.
- **Finds any Roblox**: Roblox, Fishstrap, Bloxstrap, Froststrap, Voidstrap, Hydroxide and any other bootstrapper with `Versions\version-*\ClientSettings`. Nothing is hardcoded to one PC or one version.
- **Safe writes**: keeps your own keys (merge), saves the first copy as `ClientAppSettings.json.crack-orig`, writes atomically and marks the file with `_CrackPreset`.
- **Restore**: puts the backup back (or deletes the file when it only has our keys and there was no backup).
- **Stays applied**: the watcher re-applies the saved preset on start and when a new Roblox version folder shows up.
- **Fast auto-update**: the watcher checks GitHub every 25 s (retry 15 s after a network error) and restarts the server, the panel and itself when files change. `fflags_presets.py` is part of the update list.
- **Panel API**: new `GET /fflags` and `POST /fflags/apply` endpoints; `/status` now has an `fflags` block.

## Kept from v0.2.4

- **One Crack panel for both cracks**: same header, status grid, button rows and output box as Madium.
- **Status rows**: Update and Failed.
- **Buttons**: Repair everything, Changelog, Logs, Copy diagnostics, Pause 1 h and Restore original.
- **Update now flow** and **auto-update covers `crack_ui.js`**.

## Kept from v0.2.3

- **Lighter watcher**: one cached Toolhelp snapshot, cached file hashes and longer sleeps.
- **EC P-256 CA certificate**: `ca.crt` is an ECDSA P-256 root CA, trusted in CurrentUser Root and LocalMachine Root.
- **Self-update hashes**: when Potassium updates its own files, the crack accepts and records the live `/hashes`.
- **Auth safety guard**: attach waits for the verified WSS handshake on the current `bin\Potassium.dll`.

## Files

Same files as v0.2.4 plus `fflags_presets.py`: `PotassiumAutoPatch.exe`, `Installer-Potassium.exe`, `Arreglar-Potassium.exe`, `PotassiumPatcherCLI.exe`, `potassium_core.py`, `potassium_autopatch.py`, `authsrv.py`, `crack_ui.js`, `panel_bridge.py`, `panel.js`, `fflags_presets.py`.

## Notes

- Roblox only honors the flags on its official allowlist (Sep 2025). The fps and ping presets write the classic flags anyway: Roblox ignores the ones outside the list and nothing breaks. The real frame cap is in Roblox Settings -> Maximum Frame Rate.
- Uninstall removes the hosts block, the certificate from CurrentUser Root and LocalMachine Root, the in-app panel helper, the WebView2 debug policy, the PotassiumAutoPatch task and the auth state files. Potassium files are not changed.
