#!/usr/bin/env python3
"""Deploy the 2.7.6 direct-unlock experiment to the installed crack (hidden, no GUI)."""
import os
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
CRACK = Path(os.environ["LOCALAPPDATA"]) / "Potassium" / "Crack"
TAG = ".bak-0101"


def main():
    sys.path.insert(0, str(CRACK))
    sys.path.insert(0, str(REPO))
    import potassium_core as core

    # 1. wss_auth.py with direct mode
    src = REPO / "wss_auth.py"
    dst = CRACK / "wss_auth.py"
    if not (CRACK / ("wss_auth.py" + TAG)).exists():
        shutil.copyfile(dst, CRACK / ("wss_auth.py" + TAG))
    shutil.copyfile(src, dst)
    print("wss_auth.py copied", dst.stat().st_size)

    # 2. certs (EC CA 676 bytes fits the 969-byte DLL CA block)
    for name in ("ca.crt", "server.crt", "server.key"):
        s = REPO / name
        d = CRACK / name
        if not (CRACK / (name + TAG)).exists():
            shutil.copyfile(d, CRACK / (name + TAG))
        shutil.copyfile(s, d)
        print("cert copied", name, d.stat().st_size)

    # 3. trust the EC CA in both root stores (silent CryptoAPI)
    import certstore
    pem = (CRACK / "ca.crt").read_bytes()
    der = certstore.pem_to_der(pem)
    import hashlib
    thumb = hashlib.sha1(der).hexdigest().upper()
    for store in ("user", "machine"):
        try:
            if store == "user":
                found = certstore.find_in_user_root(thumb)
                if not found:
                    certstore.add_to_user_root(pem, expect_thumb=thumb)
            else:
                found = certstore.find_in_machine_root(thumb)
                if not found:
                    certstore.add_to_machine_root(pem, expect_thumb=thumb)
            print("ca trust", store, "found_before", bool(found))
        except Exception as exc:
            print("ca trust %s error %r" % (store, exc))

    # 4. guard script
    shutil.copyfile(HERE / "pot_guard.py", CRACK / "pot_guard.py")
    print("pot_guard.py copied")

    # 5. direct mode flag + clean key file
    key_file = CRACK / "direct_key.bin"
    if key_file.exists():
        key_file.unlink()
    (CRACK / "direct_mode.flag").write_text("direct unlock experiment\n", encoding="utf-8")
    print("flag set")

    # 6. restart the auth server
    st = core.server_status()
    print("server before:", {k: st.get(k) for k in ("running", "pid", "port")})
    try:
        core.server_stop()
    except Exception as exc:
        print("server_stop error", exc)
    time.sleep(1.0)
    res = core.server_start()
    print("server_start:", {k: res.get(k) for k in ("ok", "started", "detail")})
    st2 = core.server_status()
    print("server after:", {k: st2.get(k) for k in ("running", "pid", "port")})

    # 7. pre-mark auth verified so the panel guard lets Attach through
    data = core.set_auth_verified(core.POT_DIR, core.CONFIG_DIR, by="direct-test",
                                  reason="direct unlock experiment")
    print("auth_verified:", data.get("ok"), (data.get("dll_sha") or "")[:12])

    # 8. start the guard hidden (pythonw), it waits for RobloxPlayerBeta.exe
    import subprocess
    py = core.pythonw_exe()
    log = open(CRACK / "pot_guard.out", "wb")
    proc = subprocess.Popen(
        [py, str(CRACK / "pot_guard.py"), "--out", str(key_file), "--timeout", "300"],
        cwd=str(CRACK), stdout=log, stderr=log, stdin=subprocess.DEVNULL,
        creationflags=0x08000000 | 0x00000200, close_fds=True,
    )
    print("guard started pid", proc.pid)
    print("READY")


if __name__ == "__main__":
    main()
