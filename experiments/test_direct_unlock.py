#!/usr/bin/env python3
"""Unit test for the 2.7.6 direct-unlock mode of wss_auth.py (no GUI, no network)."""
import asyncio
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import wss_auth
from cryptography.hazmat.primitives.asymmetric import rsa


class FakeRequest:
    def __init__(self):
        self.headers = {"Authorization": "Bearer local.token"}
        self.path = "/"


class FakeWS:
    def __init__(self):
        self.remote_address = ("127.0.0.1", 50001)
        self.request = FakeRequest()
        self.sent = []

    async def send(self, text):
        self.sent.append(text)

    async def recv(self):
        raise wss_auth.ConnectionClosed(None, None)

    async def close(self, code=1000, reason=""):
        pass


def main():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    static_key = os.urandom(32)
    payload = b"direct-test-payload"
    session_key = bytes(range(32))
    with tempfile.TemporaryDirectory(prefix="pot_test_direct_") as td:
        kf = Path(td) / "direct_key.bin"
        lp = Path(td) / "wss.log"

        def writer():
            time.sleep(0.3)
            kf.write_bytes(session_key)

        t = threading.Thread(target=writer, daemon=True)
        t.start()
        slog = wss_auth.StepLog(lp, echo=False)
        server = wss_auth.AuthServer(key, static_key, payload, slog, 5.0, 3.0, direct_key_file=kf)
        ws = FakeWS()
        asyncio.run(asyncio.wait_for(server.handle(ws), timeout=10))
        slog.close()
        logtxt = lp.read_text(encoding="utf-8")
    assert len(ws.sent) == 1, "expected one unlock message, got %d" % len(ws.sent)
    obj = json.loads(ws.sent[0])
    assert obj.get("iv") == "" and obj.get("type") == wss_auth.TYPE_SERVER_UNLOCK, obj.keys()
    inner = obj["data"]["a"]
    plain = wss_auth.decrypt_envelope(session_key, inner)
    assert plain == payload, "inner payload mismatch"
    assert "auth ok step=direct_unlock conn=1" in logtxt, logtxt
    assert "direct_unlock=1" in logtxt, logtxt
    print("DIRECT UNLOCK TEST OK")


if __name__ == "__main__":
    main()
