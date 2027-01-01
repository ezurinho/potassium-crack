# Potassium 2.7.6 direct unlock experiment

Status: prototype, unit tested only. Needs one real test with Roblox + Potassium (GUI) before
anything ships.

## Problem

On 2.7.6 the executor DLL accepts TLS, the WebSocket upgrade and the token, then ignores the
1.8.0 handshake message (`9f4c2a8d3b7e1f05`): no reply, `recv_timeout` / `error_code=8`.

The 2.7.6 handler hashes the JSON `type` string with FNV-1a 64 (`0x180114a10`) and compares it
with constants. The unlock constant is `0x81fb71ef71f28e79`; the 1.8.0 type strings do not hash
to it. The unlock branch decrypts `data.a` with the session AES key (`g_SessionAesKey`, a
SecByteBlock at `0x1804cba00`) and then checks a latency gate (`[0x1804dd638] > 12.0` at
`0x1805cb7cc`).

## Pieces

- `pot_guard.py` (hidden helper, runs next to Roblox): attaches as debugger to
  RobloxPlayerBeta.exe, waits for `Potassium.dll` and then
  1. patches the FNV helper `base+0x114a10` to `mov rax, 0x81fb71ef71f28e79; ret` so any type
     string reaches the unlock branch;
  2. writes `1000.0` into the gate at `base+0x4dd638`;
  3. replaces the 969-byte embedded root CA PEM in the DLL heap with `ca.crt` (so the DLL trusts
     the local TLS certificate, same idea as the earlier hidden test);
  4. reads the 32-byte session key from `base+0x4cba00` (pointer) / `base+0x4cba08` (size) and
     writes it to `--out`; then detaches.
- `wss_auth.py --direct-unlock-key-file <file>` (or env `POTASSIUM_CRACK_DIRECT_KEY`): instead
  of the 1.8.0 handshake, waits for the key file, sends
  `{"iv": "", "type": "15b53ac15e2ecee0", "data": {"a": {"iv": b64(12B), "message": b64(ct+tag)}}}`
  where `data.a` is AES-256-GCM under the session key over the unlock payload, logs
  `auth ok step=direct_unlock conn=N` (the watcher turns that into auth verified), and keeps
  the socket open without sending anything else (all types would hit the patched branch).
- `test_direct_unlock.py`: unit test for the direct unlock envelope (no GUI, no network).

## Test steps (needs GUI, do it on Esteban's PC only when he says)

1. Copy `wss_auth.py` from this repo into `%LOCALAPPDATA%\Potassium\Crack\` (keep a backup of
   the old file).
2. Stop the running `authsrv` and start the auth server in direct mode on port 443:
   `pythonw wss_auth.py --host 127.0.0.1 --port 443 --cert %LOCALAPPDATA%\Potassium\Crack\server.crt --key %LOCALAPPDATA%\Potassium\Crack\server.key --static-key-file %LOCALAPPDATA%\Potassium\Crack\static_key.json --log %LOCALAPPDATA%\Potassium\Crack\wss.log --direct-unlock-key-file %LOCALAPPDATA%\Potassium\Crack\direct_key.bin --handshake-timeout 30 --quiet`
3. Start the guard hidden: `pythonw experiments\pot_guard.py --out %LOCALAPPDATA%\Potassium\Crack\direct_key.bin --timeout 120`
4. Unblock attach for the test: the in-app guard rejects Attach until auth is verified, so write
   the verified state first (`potassium_core.set_auth_verified(pot_dir, config_dir, by="direct-test", reason="direct unlock experiment")`) or stop `panel_bridge`.
5. Open Potassium, click Attach. Watch `%LOCALAPPDATA%\Potassium\Crack\pot_guard.log` and
   `wss.log`:
   - guard: `patched fnv=True gate=True`, `ca block ... patched=True`, `session key written`
   - server: `direct_unlock=1`, `send step=1 ... direct=1`, `auth ok step=direct_unlock conn=1`
6. If the DLL logs `authed` and attaches (Potassium shows Attached), the unlock works. Then the
   guard + direct mode can be folded into the crack (v0.2.4) and the panel guard removed.
