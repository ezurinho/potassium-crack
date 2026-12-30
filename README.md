# Potassium Crack

Local auth server for Potassium 2.7.x on Windows. No sign in, no VPN, no real account. Made by Ezur746.

Potassium is a Tauri app (`Potassium.exe`) plus an executor (`bin\Potassium.dll`). It logs in over HTTPS and then opens a TLS WebSocket to `auth-3430394859384.potassium.pro` to unlock scripts. This crack answers both on your own PC.

## How it works

1. **Hosts file**: a marked block `POTASSIUM-CRACK` sends the auth host `auth-3430394859384.potassium.pro` to `127.0.0.1`. The installer (Install or Repair) and the fallback Arreglar app add only that one line: the Tauri app uses rustls + webpki-roots, so `api.potassium.pro`, `files.potassium.pro`, `chat.potassium.pro` and `telemetry.potassium.pro` must stay on the real servers.
2. **Local certificate**: a local root CA (`ca.crt`) is trusted in the CurrentUser Root store (`certutil -user -addstore -f Root`). The server certificate has all 5 names.
3. **Local server** (`authsrv.py`): listens on `127.0.0.1:443` and splits traffic by TLS server name:
   - HTTPS API (`..\https\api_server.py`): `/login` (any username and password works), `/version`, `/hashes`, `/resource`, `/gui_name`, release notes, `/chat`, `/v1/re-events`.
   - WSS auth (`..\wss\wss_auth.py`): RSA key exchange, AES-256-GCM messages, HWID/nonce step, arithmetic challenge and the final unlock.
4. Potassium opens without the login screen, the executor gets `authed`, and scripts run without a real account.

What this crack does **not** do: it does not patch Potassium binaries, does not add Defender exclusions, does not change the driver blocklist and does not write into other processes. Your Potassium files are only read, backed up to `Backups\`, and put back if they go missing.

## Files

| File | What it does |
|---|---|
| `potassium_core.py` | Constants and helpers: install check, hashes, versions, backups, hosts block, certificate trust, server start/stop, `verify()` report. |
| `potassium_autopatch.py` | Hidden watcher: heartbeat, auto-update, auto-repair, Crack Agent, restore/uninstall requests. |
| `authsrv.py` | Local auth server launcher. Imports `..\https\api_server.py` and `..\wss\wss_auth.py` and puts one TLS listener on port 443. |
| `crack_ui.js` | Crack panel source (plain JS, `data-mc` attributes, no framework). |
| `hashes.json` | Expected SHA-256 for the Potassium install files and the `/hashes` map for the local API. |
| `version.json` | Update manifest template for GitHub releases. |
| `notes_v0.1.0.md` | Release notes template. |
| `installer/PotassiumSetup.py` | Installer and repair app: fake `user.bin`, single auth-host block, CA in CurrentUser Root, hidden server and watcher. GUI has Install and Repair buttons. `--repair`, `--silent`, `--test DIR` modes. |
| `fix/Arreglar-Potassium.py` | Fallback one-click fix and diagnose. Never closes Potassium unless `--close`. Version guard keeps a newer crack. `--silent` and `--test DIR` modes. |
| `tests.py` | Unit tests. Run `python tests.py`, it prints `REPO OK`. |
| `tests_installer.py` | Installer and fix app tests in a temp sandbox. Run `python tests_installer.py`, it prints `INSTALLER OK`. |

Runtime files (created on demand):

- `%LOCALAPPDATA%\Potassium\Crack\` - runtime files (`authsrv.py`, `potassium_core.py`, `potassium_autopatch.py`, `api_server.py`, `wss_auth.py`, `certs.py`, `static_key.json`, `ca.crt`, `server.crt`, `server.key`, `crack_ui.js`, `hashes.json`, `PotassiumAutoPatch.exe`).
- `%LOCALAPPDATA%\Potassium\Crack\Backups\` - one copy of each original Potassium file, `hosts.orig` and `user.bin.orig`.
- `%LOCALAPPDATA%\Potassium\Crack\setup.log`, `fix.log`, `autopatch.log`, `autopatch_state.json`, `crack_version.json`, `agent_memory.json` - logs and watcher files.
- `%LOCALAPPDATA%\Potassium\Config\potassium-crack-watch.json` - watcher heartbeat.
- `%LOCALAPPDATA%\Potassium\Config\potassium-crack-agent.json` - agent report.
- `%LOCALAPPDATA%\Potassium\Config\potassium-crack-settings.json` - panel settings and requests.
- `%LOCALAPPDATA%\Potassium\Config\potassium-authsrv.pid` - server PID and version.
- `%LOCALAPPDATA%\Potassium\Config\potassium-authsrv.log` - launcher log.
- `%APPDATA%\com.pot.potassium-tauri\user.bin` and `user.bin.bak` - fake local session (username `local`, 10-year JWT).

## Install (Installer)

`installer\PotassiumSetup.py` (release exe: `Installer-Potassium.exe`) installs and repairs the local crack. Run it as administrator.

1. Finds Potassium (`C:\Games\jsjsjsjs\Roblox\OpXOyuApWKTlFzrV`, `--dir` or `POTASSIUM_DIR`), checks the 4 files with `potassium_core.verify`, backs up the originals once to `Crack\Backups\` and copies the runtime files to `%LOCALAPPDATA%\Potassium\Crack`.
2. Writes a fake `user.bin` (10-year local JWT, username `local`) to `%APPDATA%\com.pot.potassium-tauri\user.bin` plus `.bak`; a real one is saved first to `Crack\Backups\user.bin.orig`.
3. Adds the `POTASSIUM-CRACK` hosts block with only `127.0.0.1 auth-3430394859384.potassium.pro`, trusts `ca.crt` in CurrentUser Root only, starts `authsrv.py` hidden on `127.0.0.1:443`, registers the `PotassiumAutoPatch` task and starts the watcher. Waits up to 15 s for `Config\potassium-crack-watch.json`.
4. The GUI opens when run without `--silent` or `--test` and has two buttons: **Install** and **Repair**. Both use the same log box.
5. `--silent` runs with no window and logs every OK/FAIL step to `Crack\setup.log` and stdout. `--repair` runs the Repair mode hidden (`--silent --repair` works too) and logs to the same `setup.log`. `--test DIR` runs the same steps inside a sandbox folder without touching the real hosts file, cert store or `user.bin`.

## Arreglar

The **Repair** button in the installer runs the one-click fix. From a terminal or script use `Installer-Potassium.exe --repair` (add `--silent` for no window). Run it as administrator; it never closes Potassium or Roblox.

1. Re-copies missing or changed runtime files to `Crack` (skipped when `Crack\crack_version.json` is newer than the tool, so an older repair never downgrades a newer crack), re-adds the single-line hosts block if it is missing or stale, re-trusts `ca.crt` in CurrentUser Root and rewrites the fake `user.bin` if it is missing or its `exp` is expired.
2. Starts `authsrv.py` hidden if it is down, registers or starts the watcher if the heartbeat is missing or stale, then prints clear OK/BAD lines for files, hashes, runtime, hosts, CA, server, user.bin, heartbeat and agent report.
3. `Arreglar-Potassium.exe` (source: `fix\Arreglar-Potassium.py`) is only a fallback if the installer is not available. It runs the same repair code, never closes Potassium or Roblox unless you pass `--close`, and logs to `Crack\fix.log` with `--silent`. `--test DIR` repairs a sandbox folder. The GUI opens when run without `--silent` or `--test`.

## Auto-patch watcher

`potassium_autopatch.py` runs hidden with `pythonw` (or as `PotassiumAutoPatch.exe`). It has:

- **Single instance**: mutex `Local\PotassiumAutoPatch`.
- **Args**: `--exe PATH` (Potassium.exe or its folder), `--dir PATH` (Potassium folder), `--once` (one check, one update check, one agent pass, heartbeat, exit), `--update` (force an update check).
- **Heartbeat** every 5 seconds in `Config\potassium-crack-watch.json`:
  `version`, `ts`, `pot_dir`, `patched`, `server`, `server_pid`, `server_version`, `port`, `hosts`, `ca`, `files`, `hashes`, `app_version`, `gui_name`, `latest`, `latest_ts`, `agent_status`, `agent_summary`.
- **Requests from the panel** read from `Config\potassium-crack-settings.json`:
  `crack.agent_run_requested`, `crack.diagnose_requested`, `crack.update_requested`, `crack.update_check_requested`, `crack.restore_requested`, `crack.uninstall_requested`.

## Auto-update

Every hour (or when the panel asks) the watcher downloads
`https://github.com/ezurinho/potassium-crack/releases/latest/download/version.json`.

- Compares `version` with the local `crack_version.json`.
- Downloads `potassium_core.py`, `potassium_autopatch.py`, `authsrv.py` and `PotassiumAutoPatch.exe` only when the sha256 differs.
- Checks the sha256 of every download before replacing the file. A bad hash is skipped.
- Saves the new version, restarts the local server when `authsrv.py` or the core changed, and restarts the watcher when its own files changed.
- Turn it off with the **Auto-update** toggle (`crack.auto_update`).

## Auto-repair and Crack Agent

The watcher runs the Crack Agent every 5 seconds. The agent has 5 steps: **observe** (check files, hashes, hosts, certificate, server), **decide** (pick the fix with the best record), **act** (run the fix), **verify** (check the result again), **learn** (save ok/fail/streak in `agent_memory.json`).

| Case | When it fires | Fixes tried |
|---|---|---|
| `files_missing` | A Potassium file is missing | `restore_backup` (copy from `Backups\`) |
| `hosts_missing` | The `POTASSIUM-CRACK` block is missing | `add_hosts`, `rewrite_hosts` |
| `hosts_stale` | A Potassium name points to another address | `rewrite_hosts`, `add_hosts` |
| `ca_missing` | `ca.crt` is not trusted | `trust_ca` (machine + user), `trust_ca_user` (user only) |
| `server_down` | The local auth server is not running | `start_server`, `restart_server` |
| `server_version_mismatch` | The running server is from an older crack version | `restart_server` |

Agent rules:

- A fix that fails twice in a row is dropped for that case. When every fix fails twice the case becomes `manual` and rests for 6 hours.
- A success resets the streak and adds 45 seconds of cooldown. A failure adds 90 seconds.
- `agent_memory.json` keeps `ok`, `fail` and `streak` per case and fix, plus the last 40 history lines.
- `Config\potassium-crack-agent.json` is the report: `status` (`ok`, `fixed`, `warn`, `manual`), `summary`, `checks`, `state`, `cases`, `fixed`, `history`, `learned`, `memory`.
- If Potassium files changed since `hashes.json` (for example a Potassium update), the agent only warns (`files_changed`) and does not overwrite them. Update `hashes.json` for the new version.
- Turn auto-repair off with the **Auto-repair** toggle (`crack.auto_repair`). The agent still checks and reports, but only fixes when you click **Run agent now**.

## Crack panel

`crack_ui.js` adds a small **Crack** button at the bottom right of the Potassium window and a panel with two sections:

**General** rows:

- **Crack**: panel version.
- **Potassium**: app version and install folder name from the heartbeat.
- **Auto-patch**: `running · heartbeat 3s ago · v0.1.0` or `not running · last heartbeat 5m ago`.
- **Server**: `running · port 443 · pid 1234` or `stopped`.
- **Hosts**: `on · auth host to 127.0.0.1` or `off · block missing`.
- **Certificate**: `trusted` or `not trusted`.
- **Agent**: status and summary from the agent report (`all good`, `fixed: ...`, `needs manual: ...`).
- **Learned**: best fix per problem with its ok/total record.

**Crack** controls:

- **Diagnose**: asks the watcher for a fresh check and prints each check, plus steps for anything that needs a manual fix.
- **Run agent now**: runs the agent right away (even with auto-repair off).
- **Check for update**: reads the GitHub manifest (or asks the watcher), shows **Update now** when a newer version is out.
- **Logs**: last 12 lines of `AutoPatch\autopatch.log` and an **Open folder** button.
- **Start watcher**: shown when the heartbeat is stale; opens `AutoPatch\PotassiumAutoPatch.exe` and waits for the heartbeat.
- **Arreglar**: opens the fallback repair app `Arreglar-Potassium.exe`.
- **Auto-update** and **Auto-repair** toggles.
- **Restore original** and **Uninstall** (both ask to click again to confirm).

The panel talks to the watcher through `Config\potassium-crack-settings.json` and reads `Config\potassium-crack-watch.json` and `Config\potassium-crack-agent.json`.

## Restore original and Uninstall

- **Restore original**: stops the local server, removes the `POTASSIUM-CRACK` hosts block (and flushes DNS), removes `ca.crt` from both Root stores, puts Potassium files back from `Backups\`, disables the `PotassiumAutoPatch` task and closes the watcher.
- **Uninstall**: same as Restore original and also deletes the `PotassiumAutoPatch` task.

After either one, Potassium starts normally and tries to reach the real servers again.

## Tests

```bat
python tests.py
python tests_installer.py
```

The tests use temp folders and fake stores. They never touch the real hosts file, the real certificate store or a running Potassium. `tests.py` ends with `REPO OK`; `tests_installer.py` runs the installer and the fix app in a sandbox and ends with `INSTALLER OK`.

## FAQ

**Do I need a Potassium account?** No. The local `/login` accepts any username and password and returns a local JWT.

**Do I need a VPN?** No. Only `auth-3430394859384.potassium.pro` goes to `127.0.0.1`; the other Potassium names stay on the real servers.

**Does it change my Potassium files?** No. It only reads them, hashes them, backs them up to `Backups\` once, and restores them if they go missing.

**Potassium opens but scripts do not run.** Open the Crack panel and click **Diagnose**. Check that Server, Hosts and Certificate are green. If the executor cannot connect, check `potassium-authsrv.log`, `..\https\api.log` and `..\wss\wss.log`.

**The hosts block does not save.** The hosts file needs administrator rights. Run the Installer as administrator and click **Repair** (or run `Installer-Potassium.exe --repair`).

**The local server does not start.** Port 443 must be free. Close other apps that use 443, then click **Run agent now** or run `Installer-Potassium.exe --repair`. The launcher log is `Config\potassium-authsrv.log`.

**A certificate warning appears in the browser.** The certificate is only for the Potassium names and only `auth-3430394859384.potassium.pro` is redirected to `127.0.0.1`. Do not use the local CA for anything else. Uninstall removes it from the Root store.

**Potassium updated and the crack stopped working.** The protocol may have changed. The crack is built for Potassium 2.7.x (UI 1.8.1). Check for a new crack version in the panel, and update `hashes.json` when the Potassium binaries change.

**Where is the agent memory?** `agent_memory.json` in `%LOCALAPPDATA%\Potassium\Crack\`. Delete it to make the agent forget what it learned.

**Why do api, files, chat and telemetry go to the real servers?** The Tauri app uses rustls with webpki-roots and rejects the local CA, so only `auth-3430394859384.potassium.pro` is redirected to `127.0.0.1`. The local server still answers `/chat` and `/v1/re-events` with empty 200 replies if a name points to it.

## Notes

- Built for **Potassium 2.7.x** (UI 1.8.1, resource `UJHTsWfaQaTkMszMqHbjxeufjJRbDyJL`, gui `OpXOyuApWKTlFzrV`).
- If Potassium changes its auth protocol, update the message ids, static key and handshake in `..\wss\wss_auth.py`, the endpoints in `..\https\api_server.py`, then bump `CRACK_VERSION` in `potassium_core.py` and publish a new `version.json`.
- If Potassium updates its binaries, run the Installer again (Install or Repair) or update `hashes.json` with the new SHA-256 values.
- Only hosts + local CA + local server are changed on your PC. Restore original or Uninstall undoes all three.
