# Deploy v0.1.0 - 2026-12-29

## Build hashes (sha256)

| File | Size | sha256 |
|---|---:|---|
| PotassiumAutoPatch.exe | 10251708 | 90dcc1ae98fed77ed96c50f805013d3f40d824aa5c40c866f1dce212caf1325d |
| Installer-Potassium.exe | 33420937 | 230dc40a3e49e993d357c517427b18a85990ea88198fa6b908f3bc7de381ad05 |
| Arreglar-Potassium.exe | 33441474 | 17cac52e4bea4538e8c86581e131cc7ba158ce8d5bf7b516cec308271aa1b896 |
| PotassiumPatcherCLI.exe | 30336117 | 7b35ff2a5ec7147fb80cfe1840c8133e51017be6d278aa1aaa77ecd1526b19aa |

## Git

- Main commit: `83683e4258a933c06f0b889675f6e1349c7d21a9`
- Message: `v0.1.0: single auth-host hosts block, Repair inside the installer`
- Pushed to `origin/main`.
- Deploy report commit: `4b562c4dc76da1fb55ae3bb638c037481c068728` (this file).

## Tests

- `python tests.py` -> `REPO OK (239 checks)`
- `python tests_installer.py` -> `INSTALLER OK (270 checks)`
- `python tests_build.py` -> `BUILD TOOLS OK (156 checks)`

## Release v0.1.0

- All 20 files in `dist` re-uploaded with `gh release upload v0.1.0 dist/* --clobber`.
- Release assets: 20. Every local `dist` sha256 and size matches the GitHub release asset digest.
- `https://raw.githubusercontent.com/ezurinho/potassium-crack/main/version.json` matches local `version.json`; all 8 hashes match `dist`.

## Deploy on this PC

- Live Potassium bin files kept (updated by the app): `bin\Potassium.exe` sha256 `11a4484cb379c3f95b53594e33c114e8e0537f70767b0e564857b38ec94a3b56` (17217024 bytes), `bin\Potassium.dll` sha256 `dedadd6f3eb1e3eaa5294aa22ff277c05d29ed7790e2f57a99cc9ebcd9c864dc` (8578048 bytes).
- Stopped old watcher (`taskkill /IM PotassiumAutoPatch.exe /F /T`) and old authsrv pid 28044. Port 443 free.
- Ran installer from source with `POTASSIUM_SRC_DIR=<repo>\dist`: `Result: OK (10/10 steps)`.
  - `hosts     hosts block already set`
  - `server    server started (pid 27836, port 443)`
  - `watcher   heartbeat ok (Config\potassium-crack-watch.json)`
- Edited `%LOCALAPPDATA%\Potassium\Crack\hashes.json` `files` entries for `bin/Potassium.exe` and `bin/Potassium.dll` to the live hashes and sizes above. Other entries kept.
- Watcher processes: PotassiumAutoPatch.exe pids 26880 and 26372. Port 443: pid 27836.

### Patcher status

```
Potassium Patcher status (crack v0.1.0)
  Potassium : C:\Games\jsjsjsjs\Roblox\OpXOyuApWKTlFzrV
  Crack dir : C:\Users\Administrator\AppData\Local\Potassium\Crack
  files     : ok    4 of 4 files
  hashes    : ok    match hashes.json
  hosts     : ok    auth-3430394859384.potassium.pro -> 127.0.0.1
  ca        : ok    trusted
  server    : ok    pid 27836, port 443, v0.1.0
  user.bin  : ok    local session (local)
  heartbeat : ok    1s ago, v0.1.0, patched
  OVERALL   : PATCHED
```

### Hosts block

```
# POTASSIUM-CRACK start
127.0.0.1 auth-3430394859384.potassium.pro
# POTASSIUM-CRACK end
```

No api, files, chat or telemetry lines. After 10 s the block is still the same single auth line.

### Heartbeat and agent

- `Config\potassium-crack-watch.json`: `version 0.1.0`, `patched true`, `server true`, `server_pid 27836`, `port 443`, `hosts true`, `ca true`, `files true`, `hashes true`, `agent_status ok`.
- `Config\potassium-crack-agent.json`: `status ok`, `summary all good`, `cases []`, `checks 6`, `fixes 6`.
- After 10 s: heartbeat fresh (5.0 s), `patched true`, `hashes true`, `agent_status ok`; agent fresh (6.2 s), `status ok`, `cases []`; hosts block still single line; watcher pids 26880 and 26372 alive.
- Visible windows check: 17 visible windows, none from Python, cmd, PowerShell, installer or Arreglar. No window opened by the deploy.

## Gofile

- Link: https://gofile.io/d/YS3X5T0L
- File: `Installer-Potassium.exe` (33420937 bytes)
- md5: `92802736ec465f32323e519f7b12c02b` (local = remote, OK)
- Log: `gofile_potassium.log`
