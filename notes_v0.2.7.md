# Potassium Crack v0.2.7

Local auth server for Potassium 2.7.x on Windows. No sign in, no VPN, no real account.

## What is new in v0.2.7

- **Max FPS and All now unlock the real FPS cap**: they set `FramerateCap` to `9999` in `GlobalBasicSettings_13.xml`. Before the first write the file is copied to `GlobalBasicSettings_13.xml.crack-orig`; only that number changes. **Restore** puts the original back, and switching to a preset without the FPS cap (Low ping, Low graphics, D3D11) restores it too.
- **The watcher keeps the cap**: if Roblox resets `FramerateCap` (for example when the game closes), the watcher writes `9999` again within 20 s.
- **Stronger Low graphics and All presets** (all flags on the Roblox allowlist): `DFIntTextureQualityOverride` 0, `DFIntDebugFRMQualityLevelOverride` 1, `DFIntCSGLevelOfDetailSwitchingDistance` (+L12/L23/L34) 0, `FIntFRMMaxGrassDistance` 0, `FIntFRMMinGrassDistance` 0, `FIntDebugForceMSAASamples` 1, `FFlagDebugSkyGray` true, `FFlagDebugGraphicsPreferD3D11` true, `DFFlagDisableDPIScale` true.
- **Safe when the cap file is missing**: if `GlobalBasicSettings_13.xml` does not exist, cannot be written or has no `FramerateCap` line, the presets still apply the flags and nothing breaks.
- **Docs**: README explains the FPS cap file, the allowlist (unchanged as of Jan 2026) and the new values.

## Kept from v0.2.6

- **Crack presets in the panel**: Full auto (Auto-update on + Auto-repair on), Lite (Auto-update on + Auto-repair off) and Manual (both off), with the active preset highlighted.
- **Roblox presets on fresh installs**: version folders with `RobloxPlayerBeta.exe` or `Madium.version` are found even without `ClientSettings`; the folder is created on the first preset and removed by **Restore** when empty.
- **Saved preset follows the Config folder**: `apply_preset(..., config_dir=...)` writes `fflags_state.json` into that Config folder.
- **Auto-update restarts for `fflags_presets.py`**: the watcher restarts the panel bridge and itself when that file changes.

## Kept from v0.2.5

- **Roblox presets in the Crack panel**: Max FPS, Low ping, Low graphics, D3D11, All and Restore. Merge with your own keys, backup `ClientAppSettings.json.crack-orig`, atomic writes, `_CrackPreset` marker.
- **Fast auto-update**: check every 25 s, retry 15 s after a network error, auto-restart of server, panel and watcher.
- **Panel API**: `GET /fflags` and `POST /fflags/apply` with the panel token; `/status` has an `fflags` block and `GET /fflags` also lists the `GlobalBasicSettings_13.xml` files.

## Kept from v0.2.4 and v0.2.3

- **One Crack panel for both cracks**: same header, status grid, button rows and output box as Madium.
- **Update row, Failed row, Changelog, Logs, Copy diagnostics, Pause 1 h, Restore original and the Update now flow**.
- **Lighter watcher** (cached Toolhelp snapshot and file hashes), **EC P-256 CA trusted in CurrentUser + LocalMachine Root**, **self-update hashes**, **auth safety guard** (attach waits for the verified WSS handshake on the current `bin\Potassium.dll`).

## Files

Same files as v0.2.6: `PotassiumAutoPatch.exe`, `Installer-Potassium.exe`, `Arreglar-Potassium.exe`, `PotassiumPatcherCLI.exe`, `potassium_core.py`, `potassium_autopatch.py`, `authsrv.py`, `crack_ui.js`, `panel_bridge.py`, `panel.js`, `fflags_presets.py`.

## Notes

- Roblox only honors the flags on its official allowlist (Sep 29, 2025; unchanged as of Jan 2026). All flags in Low graphics and All are on it. `DFIntTaskSchedulerTargetFps` is not on the allowlist and is ignored, so the real unlock is `FramerateCap` 9999 in `GlobalBasicSettings_13.xml`.
- Uninstall removes the hosts block, the certificate from CurrentUser Root and LocalMachine Root, the in-app panel helper, the WebView2 debug policy, the PotassiumAutoPatch task and the auth state files. Potassium files are not changed.
