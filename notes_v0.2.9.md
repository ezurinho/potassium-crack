# Potassium Crack v0.2.9

Local auth server for Potassium 2.7.x on Windows. No sign in, no VPN, no real account.

## What is new in v0.2.9

- **Auto attach is really gone now**: v0.2.8 tried to stop auto attach, but Potassium 2.7.x sends its app calls through Tauri's `fetch` bridge (`http://ipc.localhost/<cmd>`), not only through `invoke`. The guard now wraps `window.fetch` too, so every auto attach call (`attach` with `auto: true`, `auto_attach`, `attach_all`) is answered with `null` and never reaches Potassium. No injection on app open and no inject error dialog when Roblox is closed.
- **Guard is verified working**: the panel now reports `auto_blocked` in `/status` and writes `blocked auto attach call xN (auto attach removed)` in the panel log when an auto attach call is dropped.
- **Manual Attach stays blocked until auth is verified**: if the local auth is not verified, `attach` gets a clean error answer (`Auth not verified: attach is blocked`) instead of reaching Potassium.
- **Settings stay clean**: the Auto attach setting is forced off (`localStorage` key `potassium.settings`, `autoAttach: false`) and the row in Settings -> Client is hidden.
- **Kept from v0.2.8**: **Launch Roblox** button in the Crack panel (starts `RobloxPlayerBeta.exe` directly) and the **Fishstrap cookie id fix** (reads the Roblox user id as a 64-bit number so accounts with a big id log in and Roblox no longer closes in half a second with a 403 WebLogin error).

## Kept from v0.2.7

- **Max FPS and All unlock the real FPS cap**: `FramerateCap` 9999 in `GlobalBasicSettings_13.xml` with backup, restore and watcher re-apply.
- **Stronger Low graphics and All presets** (all allowlisted flags).
- **Roblox presets in the Crack panel**: Max FPS, Low ping, Low graphics, D3D11, All and Restore.
- **Crack presets**: Full auto, Lite, Manual.
- **Fast auto-update**: check every 25 s, retry 15 s after a network error, auto-restart of server, panel and watcher.

## Kept from earlier versions

- **One Crack panel for both cracks**: same header, status grid, button rows and output box as Madium.
- **Update row, Failed row, Changelog, Logs, Copy diagnostics, Pause 1 h, Restore original and the Update now flow**.
- **Lighter watcher** (cached Toolhelp snapshot and file hashes), **EC P-256 CA trusted in CurrentUser + LocalMachine Root**, **self-update hashes**, **auth safety guard**.
