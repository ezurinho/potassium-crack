# Potassium Crack v0.2.8

Local auth server for Potassium 2.7.x on Windows. No sign in, no VPN, no real account.

## What is new in v0.2.8

- **Auto attach removed**: Potassium no longer injects into Roblox by itself. The crack turns the app's **Auto attach** setting off, hides its toggle in Settings and drops every auto attach call before it reaches Potassium. No more "ran into an error while trying to inject" dialog when Roblox is closed. Attach by hand with the Attach button in Potassium after Roblox is open.
- **Launch Roblox button**: the Crack panel now has **Launch Roblox**. It opens Roblox the normal way (Roblox home screen, your saved account) so you do not depend on Fishstrap.
- **Roblox closing in half a second fixed**: Fishstrap 3.3.1 could not read the Roblox account cookie for accounts with a big user id (it read the id as a 32-bit number and failed), so it started Roblox without login and Roblox exited with a 403 WebLogin error. The Fishstrap on your PC now reads the id as a 64-bit number and launches Roblox normally.
- **Cleaner guard**: the guard now counts auto attach calls (`auto_blocked` in `/status`) and still blocks manual attach until auth is verified.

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
