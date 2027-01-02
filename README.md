# Potassium Crack

Local auth server for Potassium 2.7.x on Windows. No sign in, no VPN, no real account. Made by Ezur746.

Current version: **0.2.10** (crash fix: the auth guard only trusts live, test or installer verification markers now, so a stale direct-test marker can no longer unlock Attach and crash Roblox; the local server start removes a leftover direct_mode.flag; Attach stays blocked until the WSS handshake is verified; kept from v0.2.9: auto attach really removed (the guard wraps Tauri's fetch IPC bridge and invoke, answers auto attach calls with null, /status reports auto_blocked), Launch Roblox button, Fishstrap cookie id fix; kept from v0.2.7: Max FPS and All unlock the FPS cap (FramerateCap 9999 in GlobalBasicSettings_13.xml with backup, restore and watcher re-apply), stronger allowlisted Low graphics and All values; kept from v0.2.6: Crack presets (Full auto, Lite, Manual), Roblox presets on fresh installs, preset state follows the Config folder, auto-update restarts for fflags_presets.py; kept from v0.2.5: Roblox presets in the Crack panel (Max FPS, Low ping, Low graphics, D3D11, All, Restore) for any Roblox install, faster auto-update (check every 25 s, retry 15 s, auto-restart of server, panel and watcher); kept from v0.2.4: same Crack panel as Madium, Update row, Changelog, Logs, Copy diagnostics, Pause 1 h, Restore original and the Update now flow; kept from v0.2.3: EC P-256 local CA, CA trusted in CurrentUser + LocalMachine Root, self-update hashes, auth safety guard).

Potassium is a Tauri app (`Potassium.exe`) plus an executor (`bin\Potassium.dll`). It logs in over HTTPS and then opens a TLS WebSocket to `auth-3430394859384.potassium.pro` to unlock scripts. This crack answers both on your own PC.

## How it works

1. **Hosts file**: a marked block `POTASSIUM-CRACK` sends the auth host `auth-3430394859384.potassium.pro` to `127.0.0.1`. The installer (Install or Repair) and the fallback Arreglar app add only that one line: the Tauri app uses rustls + webpki-roots, so `api.potassium.pro`, `files.potassium.pro`, `chat.potassium.pro` and `telemetry.potassium.pro` must stay on the real servers.
2. **Local certificate**: a local ECDSA P-256 root CA (`ca.crt`, 664 bytes PEM) is trusted in both the CurrentUser Root and LocalMachine Root stores. `certstore.py` adds, finds and removes it with CryptoAPI (silent, no certutil window); `certutil` remains only as a fallback in `potassium_core.py`. `server.crt` and `server.key` are RSA 2048 signed by this CA, and the server certificate has all 5 names. **Embedded CA finding (2.7.6)**: the executor DLL decrypts a 969-byte WE1 root CA PEM into a private heap block at init. The hidden test overwrites that block with our 664-byte EC CA PEM plus newline padding before the token is sent. With this patch, TLS, the WebSocket upgrade and the token are accepted (`wss.log`: `auth_header=present mode=raw token_len=215`). The 2.7.6 handshake still stops after the step 1 challenge, so attach stays blocked until the full handshake logs `auth ok`.
3. **Local server** (`authsrv.py`): listens on `127.0.0.1:443` and splits traffic by TLS server name:
   - HTTPS API (`..\https\api_server.py`): `/login` (any username and password works), `/version`, `/hashes`, `/resource`, `/gui_name`, release notes, `/chat`, `/v1/re-events`.
   - WSS auth (`..\wss\wss_auth.py`): RSA key exchange, AES-256-GCM messages, HWID/nonce step, arithmetic challenge and the final unlock.
4. Potassium opens without the login screen, the executor gets `authed`, and scripts run without a real account.

What this crack does **not** do: it does not patch Potassium binaries, does not add Defender exclusions, does not change the driver blocklist and does not write into other processes. Your Potassium files are only read, backed up to `Backups\`, and put back if they go missing.

## Auto attach removed

Potassium 2.7.x has an **Auto attach** setting: it calls `attach` with `{auto: true}` right away and every 3 seconds, and shows an inject error dialog when Roblox is closed. The crack removes that feature:

- the guard forces `autoAttach` to `false` in the app settings (`localStorage` key `potassium.settings`) on every page load;
- the **Auto attach** row in Settings -> Client is hidden and its switch is turned off;
- any `attach` call with `auto: true` (or `auto_attach` / `attach_all`) is answered with `null` before it reaches Potassium, so nothing is injected and no dialog appears. The count is in `/status` as `auto_blocked`.

Attach by hand with the **Attach** button in Potassium once Roblox is open.

## Launch Roblox and the Fishstrap fix

- The Crack panel has a **Launch Roblox** button. It starts `RobloxPlayerBeta.exe` directly (no URL, no Fishstrap), so Roblox opens on the home screen with your saved account. If Roblox is already open the panel just says so.
- Fishstrap 3.3.1 has a bug: `CookiesManager.GetAuthenticated` reads the Roblox user id as a 32-bit number, so accounts with a user id bigger than 2,147,483,647 fail with `The JSON value could not be converted to System.Int32. Path: $.id`. Fishstrap then launches Roblox without login data, Roblox gets `403 Forbidden` from `auth.roblox.com/v1/authentication-ticket/redeem` and closes in about half a second. The crack ships the small patcher source in `fishstrap_patch/` (a Mono.Cecil console tool) and on this PC `Fishstrap.exe` was patched to read the id as a 64-bit number (original saved to `Backups\Fishstrap.exe.orig`). With the fix Fishstrap loads the cookie and launches Roblox normally.

## Auth safety guard

Roblox must never show the executor "Authentication Error" dialog and must never crash from a failed auth. The crack only lets the app attach/inject when the WSS handshake is verified, and the verification is tied to the current `bin\Potassium.dll`.

- `Config\potassium-auth-verified.json` holds `{"ok": true|false, "ts": ..., "dll_sha": "<sha256 of bin\Potassium.dll>", "by": "test"|"live"|"installer", "reason": "..."}`. A missing file means "not verified". `potassium_core.auth_verified_state(pot_dir, cfg_dir)` returns `ok` only when `ok` is true and `dll_sha` equals the current `bin\Potassium.dll` sha256, so a Potassium self-update invalidates it right away.
- `Config\potassium-auth-error.json` holds `{"ts", "code", "text"}` for the last auth error (`AUTH_ERROR_TEXT` table). The panel shows it in `/status` as `auth_error`.
- **WSS error path**: every handshake error sends the encrypted error envelope `{"type":"7dfa34b818e3bda7","data":{"0":code}}` when a session key exists (plaintext fallback only for step 1/2) and closes with code 1000. A successful handshake logs `auth ok step=unlock conn=<id>`; errors keep `error_code=<code>`.
- **Watcher**: `potassium_autopatch.py` reads new `wss.log` lines. `auth ok` -> `set_auth_verified(ok=True, by="live", dll_sha=current)` and removes the error file. An error line with `error_code=` -> writes `Config\potassium-auth-error.json`, clears the verified state (`ok=false`, reason `auth error code N`) and logs `AUTH ERROR code=N: attach disabled`. The heartbeat includes `auth_verified`.
- **Agent case `auth_error`**: fix `disable_attach` makes sure `auth_verified` stays `ok=false`. It never loops and never re-enables attach.
- **In-app guard**: `panel_bridge.py` injects a document-start guard with `Page.addScriptToEvaluateOnNewDocument` + `Runtime.evaluate`. It wraps `window.fetch` for Tauri's IPC bridge (`http://ipc.localhost/<cmd>`, the way Potassium 2.7.x sends app calls) and also `window.__TAURI_INTERNALS__.invoke` / `window.__TAURI__.invoke` when present. Auto attach calls (`auto_attach`, `attach_all`, or `attach` with `auto: true`) are always answered with `null` and counted as `auto_blocked` (the feature is removed). Other attach-like calls (`attach`, `attach_*`, `inject`, `inject_dll`) are blocked while `window.__PC_AUTH_OK` is false, returning a rejected promise (or a Tauri error answer on the fetch bridge) without calling the real IPC. `detach` and `repair_client` are not blocked. The bridge re-evaluates the verified state and pushes `window.__PC_AUTH_OK` every poll; blocked calls are logged and counted in `/status` as `attach_blocked`.
- **Panel**: the status grid has an **Auth** row (`Verified` or `Not verified — attach blocked`) and shows this warning when not verified: "Auth not verified: attach is blocked so Roblox never gets an Authentication Error. Run the hidden test first."
- **Installer**: a fresh install leaves `potassium-auth-verified.json` missing/false (it never auto-verifies). Repair keeps an existing verified file only while `bin\Potassium.dll` still matches; if the dll changed it clears it.
- **Restore original / Uninstall**: clears the verified state (attach stays blocked) and removes the auth state files.

## Files

| File | What it does |
|---|---|
| `potassium_core.py` | Constants and helpers: install check, hashes, live `/hashes` cache, versions, backups, hosts block, certificate trust, server start/stop, panel token and WebView2 policy helpers, `verify()` report. |
| `potassium_autopatch.py` | Hidden watcher: heartbeat, auto-update, auto-repair, Crack Agent, restore/uninstall requests, in-app panel bridge, Repair/Diagnose/Update check requests. |
| `authsrv.py` | Local auth server launcher. Imports `..\https\api_server.py` and `..\wss\wss_auth.py` and puts one TLS listener on port 443. |
| `crack_ui.js` | Crack panel source (plain JS, `data-mc` attributes, no framework). |
| `panel_bridge.py` | Hidden in-app panel helper: injects the attach guard and `panel.js` into the Potassium window through WebView2 CDP, pushes the auth flag every poll and serves the local control API on `127.0.0.1:18445` with a random token. |
| `panel.js` | In-app **Crack** button and panel (same design as Madium: status rows with Auth and warning banner, Diagnose, Repair everything, Run agent now, Check for update, Changelog, Logs, Auto-update, Pause 1 h, Copy diagnostics, Auto-repair, Launch Roblox, Roblox presets, Crack presets, Restore original, Uninstall). |
| `hashes.json` | Expected SHA-256 for the Potassium install files (with accepted/known hashes for the live 2.7.6 files) and the `/hashes` map for the local API. |
| `version.json` | Update manifest template for GitHub releases. |
| `notes_v0.2.10.md` | Release notes for the current version. `notes_v0.2.9.md`, `notes_v0.2.8.md`, `notes_v0.2.7.md`, `notes_v0.2.6.md`, `notes_v0.2.5.md`, `notes_v0.2.4.md` and `notes_v0.2.3.md` have the older notes. |
| `fflags_presets.py` | Roblox Fast Flags presets: finds any Roblox install and writes `ClientAppSettings.json` safely (backup, merge, restore). Creates `ClientSettings` for fresh installs when the version folder has `RobloxPlayerBeta.exe` or `Madium.version`. Max FPS and All also set `FramerateCap` 9999 in `GlobalBasicSettings_13.xml` (backup, restore). |
| `certstore.py` | Silent CryptoAPI Root store helper: add/find/remove the CA in CurrentUser Root and LocalMachine Root (`--machine`). No window, no certutil. |
| `installer/PotassiumSetup.py` | Installer and repair app: fake `user.bin`, single auth-host block, CA in CurrentUser Root and LocalMachine Root, hidden server, watcher, WebView2 CDP policy and panel bridge. GUI has Install and Repair buttons. `--repair`, `--silent`, `--test DIR` modes. |
| `fix/Arreglar-Potassium.py` | Fallback one-click fix and diagnose. Never closes Potassium unless `--close`. Version guard keeps a newer crack. `--silent` and `--test DIR` modes. |
| `tests.py` | Unit tests. Run `python tests.py`, it prints `REPO OK`. |
| `tests_installer.py` | Installer and fix app tests in a temp sandbox. Run `python tests_installer.py`, it prints `INSTALLER OK`. |
| `tests_build.py` | Build, release and patcher tests in a temp sandbox. Run `python tests_build.py`, it prints `BUILD TOOLS OK`. |

Runtime files (created on demand):

- `%LOCALAPPDATA%\Potassium\Crack\` - runtime files (`authsrv.py`, `potassium_core.py`, `potassium_autopatch.py`, `api_server.py`, `wss_auth.py`, `certs.py`, `certstore.py`, `static_key.json`, `ca.crt`, `server.crt`, `server.key`, `crack_ui.js`, `panel_bridge.py`, `panel.js`, `fflags_presets.py`, `hashes.json`, `PotassiumAutoPatch.exe`).
- `%LOCALAPPDATA%\Potassium\Crack\Backups\` - one copy of each original Potassium file, `hosts.orig` and `user.bin.orig`.
- `%LOCALAPPDATA%\Potassium\Crack\setup.log`, `fix.log`, `autopatch.log`, `autopatch_state.json`, `crack_version.json`, `agent_memory.json` - logs and watcher files.
- `%LOCALAPPDATA%\Potassium\Config\potassium-auth-verified.json` - WSS auth verified state (`ok`, `ts`, `dll_sha`, `by`, `reason`).
- `%LOCALAPPDATA%\Potassium\Config\potassium-auth-error.json` - last WSS auth error (`ts`, `code`, `text`).
- `%LOCALAPPDATA%\Potassium\Config\potassium-crack-watch.json` - watcher heartbeat.
- `%LOCALAPPDATA%\Potassium\Config\potassium-crack-agent.json` - agent report.
- `%LOCALAPPDATA%\Potassium\Config\potassium-crack-settings.json` - panel settings and requests.
- `%LOCALAPPDATA%\Potassium\Config\potassium-crack-repair.json` - last Repair result.
- `%LOCALAPPDATA%\Potassium\Config\potassium-diagnose.json` - last Diagnose report.
- `%LOCALAPPDATA%\Potassium\Config\potassium-update-check.json` - last update check result.
- `%LOCALAPPDATA%\Potassium\Config\potassium-live-hashes.json` - cached live `/hashes` list (30 min throttle, 3 s timeout).
- `%LOCALAPPDATA%\Potassium\Config\potassium-webview2-policy.json` - previous WebView2 policy value for restore.
- `%LOCALAPPDATA%\Potassium\Config\potassium-panel.pid`, `potassium-panel.log`, `potassium-panel-token` - panel bridge pid, log and API token.
- `%LOCALAPPDATA%\Potassium\Config\fflags_state.json` - saved Roblox preset (`preset`, `updated`, `dirs`, `gbs`).
- `%LOCALAPPDATA%\Roblox\GlobalBasicSettings_13.xml.crack-orig` - original global settings file kept while the Max FPS or All preset sets `FramerateCap` 9999.
- `%LOCALAPPDATA%\Potassium\Config\potassium-authsrv.pid` - server PID and version.
- `%LOCALAPPDATA%\Potassium\Config\potassium-authsrv.log` - launcher log.
- `%APPDATA%\com.pot.potassium-tauri\user.bin` and `user.bin.bak` - fake local session (username `local`, 10-year JWT).

## Install (Installer)

`installer\PotassiumSetup.py` (release exe: `Installer-Potassium.exe`) installs and repairs the local crack. Run it as administrator.

1. Finds Potassium (`C:\Games\jsjsjsjs\Roblox\OpXOyuApWKTlFzrV`, `--dir` or `POTASSIUM_DIR`), checks the 4 files with `potassium_core.verify`, backs up the originals once to `Crack\Backups\` and copies the runtime files to `%LOCALAPPDATA%\Potassium\Crack`.
2. Writes a fake `user.bin` (10-year local JWT, username `local`) to `%APPDATA%\com.pot.potassium-tauri\user.bin` plus `.bak`; a real one is saved first to `Crack\Backups\user.bin.orig`.
3. Adds the `POTASSIUM-CRACK` hosts block with only `127.0.0.1 auth-3430394859384.potassium.pro`, trusts `ca.crt` in CurrentUser Root and LocalMachine Root (silent CryptoAPI; if not admin it logs `machine Root: not admin` and keeps going), starts `authsrv.py` hidden on `127.0.0.1:443`, registers the `PotassiumAutoPatch` task (with `RunLevel HighestAvailable`) and starts the watcher. Waits up to 15 s for `Config\potassium-crack-watch.json`.
4. Sets the HKLM WebView2 policy value `Potassium.exe` under `SOFTWARE\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments` to `--remote-debugging-port=9333 --remote-allow-origins=*` (previous value saved in `Config\potassium-webview2-policy.json`; no `UserDataFolder` value) and starts `panel_bridge.py` hidden with `pythonw` and a random API token stored in `Config\potassium-panel-token`. Waits up to 6 s for `Config\potassium-panel.pid`.
5. The GUI opens when run without `--silent` or `--test` and has two buttons: **Install** and **Repair**. Both use the same log box.
6. `--silent` runs with no window and logs every OK/FAIL step to `Crack\setup.log` and stdout. `--repair` runs the Repair mode hidden (`--silent --repair` works too) and logs to the same `setup.log`. `--test DIR` runs the same steps inside a sandbox folder without touching the real hosts file, cert store, registry or `user.bin`.

## Arreglar

The **Repair** button in the installer runs the one-click fix. From a terminal or script use `Installer-Potassium.exe --repair` (add `--silent` for no window). Run it as administrator; it never closes Potassium or Roblox.

1. Re-copies missing or changed runtime files to `Crack` (skipped when `Crack\crack_version.json` is newer than the tool, so an older repair never downgrades a newer crack), re-adds the single-line hosts block if it is missing or stale, re-trusts `ca.crt` in CurrentUser Root and LocalMachine Root and rewrites the fake `user.bin` if it is missing or its `exp` is expired.
2. Starts `authsrv.py` hidden if it is down, registers or starts the watcher if the heartbeat is missing or stale, then prints clear OK/BAD lines for files, hashes, runtime, hosts, CA, server, user.bin, heartbeat and agent report.
3. `Arreglar-Potassium.exe` (source: `fix\Arreglar-Potassium.py`) is only a fallback if the installer is not available. It runs the same repair code, never closes Potassium or Roblox unless you pass `--close`, and logs to `Crack\fix.log` with `--silent`. `--test DIR` repairs a sandbox folder. The GUI opens when run without `--silent` or `--test`.

## Auto-patch watcher

`potassium_autopatch.py` runs hidden with `pythonw` (or as `PotassiumAutoPatch.exe`). It has:

- **Single instance**: mutex `Local\PotassiumAutoPatch`.
- **Args**: `--exe PATH` (Potassium.exe or its folder), `--dir PATH` (Potassium folder), `--once` (one check, one update check, one agent pass, heartbeat, exit), `--update` (force an update check).
- **Heartbeat** every 5 seconds in `Config\potassium-crack-watch.json`:
  `version`, `ts`, `pot_dir`, `patched`, `server`, `server_pid`, `server_version`, `port`, `hosts`, `ca`, `files`, `hashes`, `self_updated`, `app_version`, `gui_name`, `latest`, `latest_ts`, `agent_status`, `agent_summary`, `auth_verified`.
- **WSS auth log**: reads new `wss.log` lines. `auth ok` verifies the handshake for the current `bin\Potassium.dll` and clears the auth error file; an error line with `error_code=` writes `Config\potassium-auth-error.json`, disables attach (`auth error code N`) and logs `AUTH ERROR code=N: attach disabled`.
- **Requests from the panel** read from `Config\potassium-crack-settings.json`:
  `crack.agent_run_requested`, `crack.diagnose_requested`, `crack.update_requested`, `crack.update_check_requested`, `crack.repair_requested`, `crack.start_watcher_requested`, `crack.restore_requested`, `crack.uninstall_requested`.
- **Panel bridge**: starts `panel_bridge.py` hidden on start and checks every 30 s (`Config\potassium-panel.pid`). If the bridge is dead it starts it again with `pythonw` and the token from `Config\potassium-panel-token`.
- **Repair request**: runs a full repair (files backup, hosts, CA, user.bin, server, task), clears the agent memory/cooldowns, runs one agent pass, writes `Config\potassium-crack-repair.json` (`state`: `running` then `done`, `steps`, `ok`) and `Config\potassium-diagnose.json`.
- **Diagnose request**: writes `Config\potassium-diagnose.json` with the `verify()` snapshot, heartbeat age, agent summary, hosts block text, server pid/port and the last 20 `autopatch.log` lines.
- **Update check request**: forces a manifest check and writes the result to `Config\potassium-update-check.json`.

## Auto-update

Every hour (or when the panel asks) the watcher downloads
`https://github.com/ezurinho/potassium-crack/releases/latest/download/version.json`.

- Compares `version` with the local `crack_version.json`.
- Downloads `potassium_core.py`, `potassium_autopatch.py`, `authsrv.py`, `PotassiumAutoPatch.exe`, `panel_bridge.py`, `panel.js` and `crack_ui.js` only when the sha256 differs.
- Checks the sha256 of every download before replacing the file. A bad hash is skipped.
- Saves the new version, restarts the local server when `authsrv.py` or the core changed, restarts the watcher when its own files changed and restarts the panel bridge when the panel files changed.
- Turn it off with the **Auto-update** toggle (`crack.auto_update`).

## Self-update hashes

Potassium updates its own files from `files.potassium.pro`. The crack handles that without breaking:

- `hashes.json` has per-file `accepted` hashes and a top-level `known` list. It ships with the live 2.7.6 hashes (`bin/Potassium.dll` `dedadd6f…`, `bin/Potassium.exe` `11a4484c…`) and the original install hashes.
- The watcher fetches `https://files.potassium.pro/hashes` (then `https://api.potassium.pro/hashes`) with a 3 s timeout, caches the result in `Config\potassium-live-hashes.json` and throttles checks to once every 30 minutes. Offline never fails hard: the last cache is kept.
- `verify()` accepts a file whose sha matches the shipped hash, an `accepted` hash, or the cached live `/hashes` value. It marks `self_updated` / `live_match` and keeps `checks["hashes"]` true. Unknown files still show `hash_bad`.
- When the Crack Agent sees `app_updated` (a file matches live `/hashes`), the `refresh_hashes` fix promotes the new sha into `hashes.json` (keeping old and live shas in `accepted`, max 8) and updates the top-level `/hashes` keys. It never writes into the Potassium folder.
- A missing file waits 30 seconds and is not restored while `self_updated` is non-empty, so the app's own update swap is never overwritten with an old backup.
- `PotassiumPatcherCLI.exe --status` prints `ok (self-updated): …` and writes nothing.

## Auto-repair and Crack Agent

The watcher runs the Crack Agent every 5 seconds. The agent has 5 steps: **observe** (check files, hashes, hosts, certificate, server), **decide** (pick the fix with the best record), **act** (run the fix), **verify** (check the result again), **learn** (save ok/fail/streak in `agent_memory.json`).

| Case | When it fires | Fixes tried |
|---|---|---|
| `app_updated` | Potassium updated its own files and they match the live `/hashes` list | `refresh_hashes` (update `hashes.json`, never touch Potassium files) |
| `files_missing` | A Potassium file is missing (30 s grace; waits while `self_updated` is non-empty) | `restore_backup` (copy from `Backups\`) |
| `hosts_missing` | The `POTASSIUM-CRACK` block is missing | `add_hosts`, `rewrite_hosts` |
| `hosts_stale` | A Potassium name points to another address | `rewrite_hosts`, `add_hosts` |
| `ca_missing` | `ca.crt` is not trusted in both Root stores (`CA not trusted in LocalMachine Root (run Repair as admin)`) | `trust_ca` (CurrentUser + LocalMachine Root) |
| `server_down` | The local auth server is not running | `start_server`, `restart_server` |
| `server_version_mismatch` | The running server is from an older crack version | `restart_server` |
| `auth_error` | `Config\potassium-auth-error.json` exists and attach is still enabled | `disable_attach` (keeps `auth_verified` false; never loops, never re-enables) |

Agent rules:

- A fix that fails twice in a row is dropped for that case. When every fix fails twice the case becomes `manual` and rests for 6 hours.
- A success resets the streak and adds 45 seconds of cooldown. A failure adds 90 seconds.
- `agent_memory.json` keeps `ok`, `fail` and `streak` per case and fix, plus the last 40 history lines.
- `Config\potassium-crack-agent.json` is the report: `status` (`ok`, `fixed`, `warn`, `manual`), `summary`, `checks`, `state`, `cases`, `fixed`, `history`, `learned`, `memory`.
- If Potassium files changed and do not match `hashes.json` or the live `/hashes` list, the agent only warns (`files_changed`) and does not overwrite them.
- Turn auto-repair off with the **Auto-repair** toggle (`crack.auto_repair`). The agent still checks and reports, but only fixes when you click **Run agent now**.
- **Pause 1 h** (`crack.pause_until`, epoch seconds) pauses auto-repair for one hour. The agent still checks and reports and says `auto-repair is paused`; **Run agent now** still fixes.

## Crack panel

`panel_bridge.py` injects `panel.js` into the Potassium window through WebView2 CDP (`127.0.0.1:9333`, only while the HKLM policy is set) and serves a small local API on `127.0.0.1:18445`. The panel has the same look, rows and buttons as the Madium Crack panel.

A small **Crack** button at the bottom right opens the panel (`Crack •` when a new version is out).

**Status rows**:

- **Crack**: crack version.
- **Potassium**: app version from the heartbeat.
- **Auth**: `Verified` or `Not verified — attach blocked`.
- **Server**: `running · port 443 · pid 1234` or `stopped`.
- **Hosts**: `on · 1 name to 127.0.0.1` or `off · block missing`.
- **Certificate**: `trusted` or the detail with the hint `CA not trusted in LocalMachine Root (run Repair as admin)`.
- **Auto-patch**: `running · checked 3s ago · v0.2.4` or `not running · last check 5m ago`.
- **Update**: `ok · latest v0.2.10`, `v0.2.11 is out (you have v0.2.10)` or `failed: ...`.
- **Agent**: status and summary from the agent report (`all good`, `fixed: ...`, `needs manual: ...`).
- **Failed**: the last problem the agent could not fix, or `none`.
- **Learned**: best fix per problem with its ok/total record.

**Buttons**:

- **Diagnose**: asks the watcher for a fresh check and prints each check, plus steps for anything that needs a manual fix.
- **Repair everything**: asks the watcher for a full repair (files, hosts, certificate, user.bin, server, task).
- **Run agent now**: runs the agent right away (even with auto-repair off or paused).
- **Check for update**: asks the watcher to read the GitHub manifest; when a newer version is out it shows **Update now** and **Open download page**.
- **Changelog**: loads the latest release notes from GitHub.
- **Logs**: last lines of `autopatch.log` and `potassium-panel.log`.
- **Start watcher**: shown when the heartbeat is stale; starts the watcher and waits for the heartbeat.
- **Auto-update** toggle (`crack.auto_update`).
- **Roblox presets** (Max FPS, Low ping, Low graphics, D3D11, All, Restore) and **Crack presets** (Full auto, Lite, Manual): see below.
- **Pause 1 h**: pauses auto-repair for one hour (`crack.pause_until`); the button shows `Paused 42m` and clicking again resumes.
- **Copy diagnostics**: copies a short status + log summary to the clipboard.
- **Restore original** and **Uninstall** (both ask to click again to confirm).
- **Auto-repair** toggle in Crack extras (`crack.auto_repair`).

The panel talks to the helper on `127.0.0.1:18445`:

- `GET /status` - full status JSON.
- `POST /action?name=<action>` - `diagnose`, `agent_run`, `check_update`, `update`, `pause`, `repair`, `restore`, `start_watcher`, `uninstall`.
- `POST /setting?name=<key>` - `crack.auto_update` and `crack.auto_repair` toggles.
- `GET /logs` - last 40 lines of `autopatch.log` and `potassium-panel.log`.
- `GET /changelog` - latest GitHub release notes (cached 10 minutes).

Every request needs `X-Panel-Token`; the random token lives in `Config\potassium-panel-token` and is injected into `panel.js` by the bridge. It is never written to the log or `/status`.

The bridge writes `Config\potassium-panel.pid` and `Config\potassium-panel.log`, and exits if another bridge is already running. The watcher starts the bridge hidden (`pythonw`, `CREATE_NO_WINDOW`, `close_fds=True`) on start and every 30 seconds if it is down.

## In-app panel

The in-app panel is `panel.js`, injected by `panel_bridge.py` (see **Crack panel** above). `crack_ui.js` is still shipped for older installs; do not inject both in the same page.

## Roblox presets

The Crack panel has a **Roblox presets** row with six buttons: **Max FPS**, **Low ping**, **Low graphics**, **D3D11**, **All** (fps + ping + low + d3d11) and **Restore**.

How it works (`fflags_presets.py`):

- It finds every Roblox install on the PC: `%LOCALAPPDATA%\Roblox`, `Fishstrap`, `Bloxstrap`, `Froststrap`, `Voidstrap`, `Hydroxide`, `C:\Program Files\Roblox` and any other folder with `Versions\version-*\ClientSettings`. Nothing is hardcoded to one PC or one version.
- A version folder that has `RobloxPlayerBeta.exe` or `Madium.version` counts even when `ClientSettings` does not exist yet; the folder is created on the first preset and removed again by **Restore** when it is empty.
- In each `ClientSettings` folder it writes `ClientAppSettings.json`. Before the first write it copies the original to `ClientAppSettings.json.crack-orig`.
- It merges: your own keys stay, the preset keys are added, and `_CrackPreset` records the active preset id.
- **Max FPS** and **All** also set `FramerateCap` to `9999` in `GlobalBasicSettings_13.xml` (the real FPS unlock above 240). Before the first write it copies the file to `GlobalBasicSettings_13.xml.crack-orig`; only that one number changes, every other setting stays.
- **Low graphics** and **All** use the strong allowlisted values: `DFIntTextureQualityOverride` 0, `DFIntDebugFRMQualityLevelOverride` 1, `DFIntCSGLevelOfDetailSwitchingDistance` (+L12/L23/L34) 0, `FIntFRMMaxGrassDistance` 0, `FIntFRMMinGrassDistance` 0, `FIntDebugForceMSAASamples` 1, `FFlagDebugSkyGray` true, `FFlagDebugGraphicsPreferD3D11` true and `DFFlagDisableDPIScale` true.
- Files are written atomically (tmp file + replace). Folders that cannot be written are skipped, not fatal. If `GlobalBasicSettings_13.xml` cannot be written or has no `FramerateCap` line, the preset still applies the flags and never breaks.
- **Restore** puts `ClientAppSettings.json.crack-orig` and `GlobalBasicSettings_13.xml.crack-orig` back and removes the backups. If there is no backup and the file only has our keys, it deletes the file. Switching to a preset that does not set the FPS cap (Low ping, Low graphics, D3D11) also puts the original `FramerateCap` back.
- The active preset is saved in `Config\fflags_state.json` (or the Config folder passed with `--config-dir`). The watcher re-applies it on start, when a new Roblox version folder appears and when Roblox resets `FramerateCap`.

## Crack presets

The **Crack presets** row sets both real crack settings in one click and highlights the active preset:

- **Full auto**: Auto-update on and Auto-repair on.
- **Lite**: Auto-update on and Auto-repair off.
- **Manual**: Auto-update off and Auto-repair off.

The buttons, the checkboxes and `/status` read the same `crack.auto_update` and `crack.auto_repair` keys, so they always agree.

Panel API: `GET /fflags` returns the state and the folder list; `POST /fflags/apply` with `{"preset": "fps"}` applies one preset. Both need the `X-Panel-Token` header like the other endpoints.

Note: Roblox only honors the flags on its official allowlist (Sep 29, 2025; unchanged as of Jan 2026). All flags in the Low graphics and All presets are on that allowlist. `DFIntTaskSchedulerTargetFps` is not on the allowlist and is ignored, so the real FPS unlock is `FramerateCap` 9999 in `GlobalBasicSettings_13.xml`; Roblox staff said on Jan 2, 2026 that they do not ban for editing that file, but they may limit it later. The ping flags are classic flags; Roblox ignores the ones outside the list and nothing breaks.

## Restore original and Uninstall

- **Restore original**: stops the local server, removes the `POTASSIUM-CRACK` hosts block (and flushes DNS), removes `ca.crt` from both Root stores, puts Potassium files back from `Backups\`, disables the `PotassiumAutoPatch` task, stops the panel bridge and removes the HKLM WebView2 policy value (restoring the previous value when one was saved).
- **Uninstall**: same as Restore original and also deletes the `PotassiumAutoPatch` task, clears every request key in `Config\potassium-crack-settings.json` and removes the panel pid/token files.

After either one, Potassium starts normally and tries to reach the real servers again.

## Tests

```bat
python tests.py
python tests_installer.py
python tests_build.py
python ..\panel\tests_panel.py --no-browser
```

The tests use temp folders and fake stores. They never touch the real hosts file, the real certificate store, the real registry or a running Potassium. `tests.py` ends with `REPO OK`; `tests_installer.py` runs the installer and the fix app in a sandbox and ends with `INSTALLER OK`; `tests_build.py` checks the build script, release files and patcher and ends with `BUILD TOOLS OK`.

## FAQ

**Do I need a Potassium account?** No. The local `/login` accepts any username and password and returns a local JWT.

**Do I need a VPN?** No. Only `auth-3430394859384.potassium.pro` goes to `127.0.0.1`; the other Potassium names stay on the real servers.

**Does it change my Potassium files?** No. It only reads them, hashes them, backs them up to `Backups\` once, and restores them if they go missing.

**Potassium opens but scripts do not run.** Open the Crack panel and click **Diagnose**. Check that Auth, Server, Hosts and Certificate are green. If the executor cannot connect, check `potassium-authsrv.log`, `..\https\api.log` and `..\wss\wss.log`.

**Why is attach blocked?** The panel shows **Not verified — attach blocked** until the WSS handshake passes on the current `bin\Potassium.dll`. Run the hidden Roblox test first; when the handshake logs `auth ok`, the watcher marks it verified and attach works. A Potassium update that changes `bin\Potassium.dll` blocks attach again until the next hidden test. On 2.7.6 the DLL now accepts TLS, the WebSocket upgrade and the token (`auth_header=present mode=raw token_len=215`), but it does not answer the step 1 challenge yet (`recv_timeout`, `error_code=8`), so `auth ok` is not logged and attach stays blocked. A leftover `direct-test` marker from the direct unlock experiment is ignored now (v0.2.10), so Attach cannot inject the DLL and crash Roblox.

**The hosts block does not save.** The hosts file needs administrator rights. Run the Installer as administrator and click **Repair** (or run `Installer-Potassium.exe --repair`).

**The local server does not start.** Port 443 must be free. Close other apps that use 443, then click **Run agent now** or run `Installer-Potassium.exe --repair`. The launcher log is `Config\potassium-authsrv.log`.

**A certificate warning appears in the browser.** The certificate is only for the Potassium names and only `auth-3430394859384.potassium.pro` is redirected to `127.0.0.1`. Do not use the local CA for anything else. Uninstall removes it from CurrentUser Root and LocalMachine Root.

**The panel says `CA not trusted in LocalMachine Root (run Repair as admin)`.** The certificate check needs the CA in both Root stores. Run the Installer Repair or `Arreglar-Potassium.exe` as administrator so `ca.crt` is trusted in CurrentUser Root and LocalMachine Root.

**Potassium updated and the crack stopped working.** Small file updates are handled: the crack accepts the live `/hashes` values, records them in `hashes.json` and never overwrites the Potassium files. If the protocol changed, the crack is built for Potassium 2.7.x (UI 1.8.1). Check for a new crack version in the panel.

**Where is the agent memory?** `agent_memory.json` in `%LOCALAPPDATA%\Potassium\Crack\`. Delete it to make the agent forget what it learned.

**Why do api, files, chat and telemetry go to the real servers?** The Tauri app uses rustls with webpki-roots and rejects the local CA, so only `auth-3430394859384.potassium.pro` is redirected to `127.0.0.1`. The local server still answers `/chat` and `/v1/re-events` with empty 200 replies if a name points to it.

## Notes

- Built for **Potassium 2.7.x** (UI 1.8.1, resource `UJHTsWfaQaTkMszMqHbjxeufjJRbDyJL`, gui `OpXOyuApWKTlFzrV`).
- If Potassium changes its auth protocol, update the message ids, static key and handshake in `..\wss\wss_auth.py`, the endpoints in `..\https\api_server.py`, then bump `CRACK_VERSION` in `potassium_core.py` and publish a new `version.json`.
- If Potassium updates its binaries, the watcher accepts the live `/hashes` values and records them in `hashes.json` (`app_updated` → `refresh_hashes`). You can also run the Installer again (Install or Repair). A new `bin\Potassium.dll` sha also clears the auth verification until the hidden test passes again.
- Auth is verified only for the current `bin\Potassium.dll` sha. Repair keeps the verified file while the sha matches; a fresh install starts not verified.
- **EC CA test certs (2.7.6)**: `ca.crt` is ECDSA P-256 (664 bytes PEM, SHA-1 `7F364B715C12FBB2627ABDCC3DBAB3F8AE0638F2`); `server.crt` (1204 bytes) and `server.key` are RSA 2048 signed by it. The live 2.7.6 DLL builds a 969-byte WE1 root CA PEM in a private heap block at init; the hidden test overwrites it with our EC CA PEM padded with newlines to 969 bytes before sending the token. Result: TLS, the WebSocket upgrade and the token are accepted (`wss.log`: `auth_header=present mode=raw token_len=215`). **Still open**: 2.7.6 protocol mismatch (the DLL sends no step 2 reply after the step 1 challenge; `recv_timeout`, `error_code=8`) and the auth safety guard still blocks attach until the full handshake logs `auth ok`.
- **v0.2.10**: only `live`, `test` and `installer` verification markers count; `server_start` removes a leftover `direct_mode.flag` / `direct_key.bin` so the WSS server always runs the normal handshake.
- Only hosts + local CA (CurrentUser Root and LocalMachine Root) + local server + the WebView2 debug policy for `Potassium.exe` are changed on your PC. Restore original or Uninstall undoes all of them (not-admin machine Root errors are reported, not fatal).
