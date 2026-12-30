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

## Tests

- `python tests.py` -> `REPO OK (239 checks)`
- `python tests_installer.py` -> `INSTALLER OK (270 checks)`
- `python tests_build.py` -> `BUILD TOOLS OK (156 checks)`

## Release v0.1.0

- All 20 files in `dist` re-uploaded with `gh release upload v0.1.0 dist/* --clobber`.
- Release assets: 20. Every local `dist` sha256 and size matches the GitHub release asset digest.
- `https://raw.githubusercontent.com/ezurinho/potassium-crack/main/version.json` matches local `version.json`; all 8 hashes match `dist`.

## Deploy on this PC

- Stopped old watcher pids 9360 and 17404, old authsrv pid 8508. Port 443 free.
- Restored `bin\Potassium.exe` and `bin\Potassium.dll` from `Crack\Backups` (they had the raw UJHT test files; now they match `hashes.json`).
- Ran installer from source with `POTASSIUM_SRC_DIR=<repo>\dist`: `Result: OK (10/10 steps)`.
  - `runtime   copied 4 files to Crack`
  - `hosts     added 127.0.0.1 auth-3430394859384.potassium.pro`
  - `server    server started (pid 28044, port 443)`
  - `watcher   heartbeat ok (Config\potassium-crack-watch.json)`
- Watcher processes: PotassiumAutoPatch.exe pids 22104 and 4796. Port 443: pid 28044.

### Patcher status

```
Potassium Patcher status (crack v0.1.0)
  Potassium : C:\Games\jsjsjsjs\Roblox\OpXOyuApWKTlFzrV
  Crack dir : C:\Users\Administrator\AppData\Local\Potassium\Crack
  files     : ok    4 of 4 files
  hashes    : ok    match hashes.json
  hosts     : ok    auth-3430394859384.potassium.pro -> 127.0.0.1
  ca        : ok    trusted
  server    : ok    pid 28044, port 443, v0.1.0
  user.bin  : ok    local session (local)
  heartbeat : ok    6s ago, v0.1.0, patched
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

- `Config\potassium-crack-watch.json`: `version 0.1.0`, `patched true`, `server true`, `server_pid 28044`, `port 443`, `hosts true`, `ca true`, `files true`, `hashes true`, `agent_status ok`.
- `Config\potassium-crack-agent.json`: `status ok`, `summary all good`, `cases []`, `checks 6`, `fixes 6`.
- After 10 s: heartbeat fresh (11.6 s), `patched true`, `agent_status ok`, hosts block still single line.

## Gofile

- Link: https://gofile.io/d/YS3X5T0L
- File: `Installer-Potassium.exe` (33420937 bytes)
- md5: `92802736ec465f32323e519f7b12c02b` (local = remote, OK)
- Log: `gofile_potassium.log`
