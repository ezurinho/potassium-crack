# Potassium Crack v0.2.10

Local auth server for Potassium 2.7.x on Windows. No sign in, no VPN, no real account.

## What is new in v0.2.10

- **Crash fix when clicking Attach**: the auth guard now only trusts a real verification marker (`live`, `test` or `installer`). A leftover `direct-test` marker from the direct unlock experiment counted as verified, so Attach injected Potassium into Roblox even though the WSS handshake was never solved. That injection ended in the executor `Authentication Error` dialog and a Roblox crash. Direct-test markers are ignored now, so Attach stays blocked with `Auth not verified: attach is blocked` and Roblox does not crash.
- **No more direct unlock experiment mode**: the local server start removes a leftover `Crack\direct_mode.flag` (and `direct_key.bin`). While that flag existed, the local WSS auth server waited for a key file that never came instead of running the normal handshake.
- **Attach stays blocked until the real WSS handshake is verified**: on Potassium 2.7.6 the executor DLL still does not answer the step 1 challenge, so `auth ok` is not logged and Attach stays blocked on purpose. Use Madium or the **Launch Roblox** button for now.

## Kept from v0.2.9

- **Auto attach is really gone**: the guard wraps Tauri's `fetch` bridge (`http://ipc.localhost/<cmd>`) and `invoke`, answers auto attach calls with `null`, forces `autoAttach: false` and hides the Auto attach row. `/status` reports `auto_blocked`.
- **Launch Roblox** button in the Crack panel (starts `RobloxPlayerBeta.exe` directly, no Fishstrap).
- **Fishstrap cookie id fix**: reads the Roblox user id as a 64-bit number so accounts with a big id log in and Roblox no longer closes in half a second with a 403 WebLogin error.

## Kept from v0.2.7 and earlier

- Max FPS and All unlock the real FPS cap (`FramerateCap` 9999 in `GlobalBasicSettings_13.xml` with backup, restore and watcher re-apply), stronger allowlisted Low graphics and All values.
- Roblox presets and Crack presets in the panel, fast auto-update, one Crack panel for both cracks, Update row, Changelog, Logs, Copy diagnostics, Pause 1 h, Restore original and Uninstall.
- EC P-256 local CA trusted in CurrentUser + LocalMachine Root, self-update hashes, auth safety guard.
