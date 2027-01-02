# Potassium Crack v0.2.6

Local auth server for Potassium 2.7.x on Windows. No sign in, no VPN, no real account.

## What is new in v0.2.6

- **Crack presets in the panel**: one click sets the crack settings. **Full auto** (Auto-update on + Auto-repair on), **Lite** (Auto-update on + Auto-repair off) and **Manual** (both off). The active preset is highlighted and stays in sync with the checkboxes and `/status`.
- **Roblox presets on fresh installs**: `fflags_presets.py` now finds version folders that have `RobloxPlayerBeta.exe` or `Madium.version` even when `ClientSettings` does not exist yet. The folder is created on the first preset and removed by **Restore** when it is empty.
- **Saved preset follows the Config folder**: `apply_preset(..., config_dir=...)` now writes `fflags_state.json` into that Config folder instead of the default one. `--config-dir` installs keep their own preset state.
- **Auto-update restarts for `fflags_presets.py`**: when an update changes `fflags_presets.py`, the watcher restarts the panel bridge and itself so the new module is loaded.
- **Docs**: fixed two escape typos in the README Roblox presets section.

## Kept from v0.2.5

- **Roblox presets in the Crack panel**: Max FPS, Low ping, Low graphics, D3D11, All and Restore. Merge with your own keys, backup `ClientAppSettings.json.crack-orig`, atomic writes, `_CrackPreset` marker.
- **Fast auto-update**: check every 25 s, retry 15 s after a network error, auto-restart of server, panel and watcher.
- **Panel API**: `GET /fflags` and `POST /fflags/apply` with the panel token; `/status` has an `fflags` block.

## Kept from v0.2.4

- **One Crack panel for both cracks**: same header, status grid, button rows and output box as Madium.
- **Status rows**: Update and Failed.
- **Buttons**: Repair everything, Changelog, Logs, Copy diagnostics, Pause 1 h, Restore original and the Update now flow.
- **Auto-update covers `crack_ui.js`**.

## Kept from v0.2.3

- **Lighter watcher**: one cached Toolhelp snapshot, cached file hashes and longer sleeps.
- **EC P-256 CA certificate**: `ca.crt` is an ECDSA P-256 root CA, trusted in CurrentUser Root and LocalMachine Root.
- **Self-update hashes**: when Potassium updates its own files, the crack accepts and records the live `/hashes`.
- **Auth safety guard**: attach waits for the verified WSS handshake on the current `bin\Potassium.dll`.

## Files

Same files as v0.2.5: `PotassiumAutoPatch.exe`, `Installer-Potassium.exe`, `Arreglar-Potassium.exe`, `PotassiumPatcherCLI.exe`, `potassium_core.py`, `potassium_autopatch.py`, `authsrv.py`, `crack_ui.js`, `panel_bridge.py`, `panel.js`, `fflags_presets.py`.

## Notes

- Roblox only honors the flags on its official allowlist (Sep 2025). The fps and ping presets write the classic flags anyway: Roblox ignores the ones outside the list and nothing breaks. The real frame cap is in Roblox Settings -> Maximum Frame Rate.
- Uninstall removes the hosts block, the certificate from CurrentUser Root and LocalMachine Root, the in-app panel helper, the WebView2 debug policy, the PotassiumAutoPatch task and the auth state files. Potassium files are not changed.
