#!/usr/bin/env python3
"""Local TLS WebSocket auth server for the Potassium executor handshake.

Implements the server side of the protocol documented in
pot/web/PROTOCOL.md section 6.3 (OpenPotassium 1.8.0 reconstruction).

The server never logs key material, tokens, identifiers, nonces, or payload
contents. Log lines carry timestamps, connection ids, message type ids,
encrypted/decrypted flags, and byte sizes only.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import secrets
import signal
import ssl
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
except ImportError as exc:  # pragma: no cover
    raise SystemExit("cryptography package is required: pip install cryptography") from exc

try:
    from websockets.asyncio.server import serve
    from websockets.exceptions import ConnectionClosed
except ImportError as exc:  # pragma: no cover
    raise SystemExit("websockets package is required: pip install websockets") from exc


SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_CERT = SCRIPT_DIR / "certs" / "server.crt"
DEFAULT_KEY = SCRIPT_DIR / "certs" / "server.key"
DEFAULT_STATIC_KEY_FILE = SCRIPT_DIR / "static_key.json"
DEFAULT_LOG_FILE = SCRIPT_DIR / "wss.log"

AUTH_HOSTNAME = "auth-3430394859384.potassium.pro"

# Wire message type ids (OpenPotassium 1.8.0, rs_auth_client.cpp).
TYPE_SERVER_RSA = "9f4c2a8d3b7e1f05"
TYPE_CLIENT_RSA = "7a6d3e9b1c2f4a08"
TYPE_SERVER_KEEPALIVE = "e5b8c4d1f9a2e307"
TYPE_CLIENT_KEEPALIVE_ACK = "3f1a6d9c8b7e2f04"
TYPE_SERVER_NONCE = "a9e4b7c1d3f6e205"
TYPE_CLIENT_IDENTIFIER = "f3b1e6d8a9c2f507"
TYPE_SERVER_CHALLENGE = "2d9f6b4a1c8e3f05"
TYPE_CLIENT_ANSWER = "b7c2a9e5f1d4b308"
TYPE_SERVER_UNLOCK = "15b53ac15e2ecee0"
TYPE_SERVER_ERROR = "7dfa34b818e3bda7"

# Arithmetic challenge op ids.
OP_ADD = "8e3f1c6d7b9a2e05"  # result = rhs + lhs
OP_SUB = "c4f7d1a9e5b2c307"  # result = lhs - rhs
OP_MUL = "1a6b9e3d4f2c7a08"  # result = rhs * lhs
OPS = (OP_ADD, OP_SUB, OP_MUL)

# Client-side error dialog table (show_auth_error_dialog).
try:
    from potassium_core import AUTH_ERROR_TEXT
except Exception:
    AUTH_ERROR_TEXT = {
        0: "Expired token",
        1: "Unauthorized",
        2: "Invalid token",
        3: "Invalid user",
        4: "HWID Mismatch! Use the /reset_hwid command to reset your HWID",
        5: "Ratelimited",
        6: "SESSION_INVALIDATED",
        7: "Unknown error",
        8: "Timed out",
        9: "Internal Error 1",
        10: "Internal Error 3",
        11: "Internal Error 2",
        12: "Internal Error 4",
    }

MASK64 = (1 << 64) - 1


def b64e(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def b64d(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"), validate=False)


def encode_json(obj: object) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


def encrypt_envelope(key: bytes, plaintext: bytes) -> dict:
    """AES-256-GCM envelope: 12-byte IV, 16-byte tag appended to ciphertext."""
    iv = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(iv, plaintext, None)
    return {"iv": b64e(iv), "message": b64e(ciphertext)}


def decrypt_envelope(key: bytes, envelope: dict) -> bytes:
    iv = b64d(envelope["iv"])
    ciphertext = b64d(envelope["message"])
    return AESGCM(key).decrypt(iv, ciphertext, None)


def load_static_key(path: Path) -> bytes:
    data = json.loads(path.read_text(encoding="utf-8"))
    b64 = data.get("static_key_b64") or data.get("static_key") or data.get("key")
    if not isinstance(b64, str):
        raise ValueError("static key file must contain static_key_b64")
    key = base64.b64decode(b64, validate=True)
    if len(key) != 32:
        raise ValueError("static key must decode to 32 bytes")
    return key


def default_payload() -> bytes:
    """Local session token used as the decrypted unlock payload.

    The reconstruction treats this payload as an opaque token string, so a
    JWT-shaped local token is sent by default. Use --payload / --payload-file
    to override it.
    """

    def b64url(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    header = b64url(b'{"alg":"HS256","typ":"JWT"}')
    body = b64url(
        encode_json(
            {"sub": "local", "username": "local", "exp": 4071619885}
        ).encode("utf-8")
    )
    return f"{header}.{body}.local".encode("ascii")


def make_challenge() -> tuple[str, int, int, int, int]:
    """Build a packed arithmetic challenge and its expected uint64 result."""
    op = secrets.choice(OPS)
    divisor = secrets.randbelow(16) + 1  # 1..16, never 0
    xor_mask = secrets.randbelow(0x400)  # 0..1023
    offset = secrets.randbelow(0x400)  # 0..1023
    b = secrets.randbelow(9_000_000) + 1_000_000
    c = secrets.randbelow(9_000_000) + 1_000_000
    packed = divisor | (xor_mask << 11) | (offset << 21)

    lhs = (((b // divisor) - xor_mask) ^ offset) & MASK64
    rhs = (((c // divisor) ^ xor_mask) - offset) & MASK64
    if op == OP_ADD:
        result = (rhs + lhs) & MASK64
    elif op == OP_SUB:
        result = (lhs - rhs) & MASK64
    else:
        result = (rhs * lhs) & MASK64
    return op, b, c, packed, result


def generate_self_signed_cert(
    cert_path: Path,
    key_path: Path,
    hostname: str = AUTH_HOSTNAME,
    extra_dns: tuple[str, ...] = ("localhost",),
    extra_ips: tuple[str, ...] = ("127.0.0.1",),
    days: int = 3650,
) -> None:
    """Create a self-signed test certificate with SANs for the auth host."""
    import ipaddress

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, hostname),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Potassium Local Test"),
        ]
    )
    now = datetime.now(timezone.utc)
    san = (
        [x509.DNSName(hostname)]
        + [x509.DNSName(dns) for dns in extra_dns]
        + [x509.IPAddress(ipaddress.ip_address(ip)) for ip in extra_ips]
    )
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=days))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=True,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
        )
        .add_extension(x509.SubjectAlternativeName(san), critical=False)
        .sign(key, hashes.SHA256())
    )
    cert_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )


class StepLog:
    def __init__(self, path: Path, echo: bool = True) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = path.open("a", encoding="utf-8", newline="\n")
        self._echo = echo

    def write(self, conn_id: int | None, message: str) -> None:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        label = str(conn_id) if conn_id is not None else "-"
        line = f"{ts} [{label}] {message}"
        self._fh.write(line + "\n")
        self._fh.flush()
        if self._echo:
            print(line, file=sys.stderr, flush=True)

    def close(self) -> None:
        self._fh.close()


class HandshakeError(Exception):
    def __init__(self, code: int, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


class AuthServer:
    def __init__(
        self,
        private_key: rsa.RSAPrivateKey,
        static_key: bytes,
        payload: bytes,
        log: StepLog,
        keepalive_interval: float,
        handshake_timeout: float,
        direct_key_file: Path | None = None,
    ) -> None:
        self.direct_key_file = direct_key_file
        self.private_key = private_key
        self.spki_der = private_key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        self.spki_b64 = b64e(self.spki_der)
        self.static_key = static_key
        self.payload = payload
        self.log = log
        self.keepalive_interval = keepalive_interval
        self.handshake_timeout = handshake_timeout
        self._next_conn_id = 1

    async def handle(self, ws) -> None:
        conn_id = self._next_conn_id
        self._next_conn_id += 1
        log = self.log

        peer = getattr(ws, "remote_address", None)
        peer_s = f"{peer[0]}:{peer[1]}" if peer and len(peer) >= 2 else "unknown"
        request = getattr(ws, "request", None)
        auth_header = None
        path = "-"
        if request is not None:
            auth_header = request.headers.get("Authorization")
            path = request.path or "-"
        if auth_header is None:
            log.write(conn_id, f"accept peer={peer_s} path={path} auth_header=missing token_len=0")
        else:
            stripped = auth_header.strip()
            if stripped[:7].lower() == "bearer ":
                mode = "bearer"
                token_len = len(stripped) - 7
            else:
                mode = "raw"
                token_len = len(stripped)
            log.write(
                conn_id,
                f"accept peer={peer_s} path={path} auth_header=present mode={mode} token_len={token_len}",
            )

        session_key: bytes | None = None
        conn_state: dict = {"session_key": None}
        try:
            if self.direct_key_file is not None:
                await self._direct_unlock(ws, conn_id, log)
                return
            session_key = await self._run_handshake(ws, conn_id, log, conn_state)
            await self._post_auth_loop(ws, conn_id, log, session_key)
        except HandshakeError as err:
            log.write(conn_id, f"error code={err.code} error_code={err.code} reason={err.reason}")
            await self._send_error(ws, conn_id, log, conn_state["session_key"], err.code)
            await self._close_ws(ws, conn_id, log, 1000, "auth error")
        except ConnectionClosed as exc:
            log.write(conn_id, f"close code={getattr(exc, 'code', 'unknown')}")
        except Exception as exc:  # never log exception text: it may embed payload bytes
            log.write(conn_id, f"exception type={type(exc).__name__} error_code=9")
            await self._send_error(ws, conn_id, log, conn_state["session_key"], 9)
            await self._close_ws(ws, conn_id, log, 1000, "auth error")

    async def _wait_direct_key(self, conn_id: int, log: StepLog) -> bytes | None:
        deadline = asyncio.get_running_loop().time() + self.handshake_timeout
        log.write(conn_id, "direct_unlock=1 waiting_key=1")
        while asyncio.get_running_loop().time() < deadline:
            try:
                if self.direct_key_file.exists():
                    raw = self.direct_key_file.read_bytes()
                    if len(raw) >= 32 and any(raw[:32]):
                        return raw[:32]
            except OSError:
                pass
            await asyncio.sleep(0.05)
        return None

    async def _direct_unlock(self, ws, conn_id: int, log: StepLog) -> None:
        key = await self._wait_direct_key(conn_id, log)
        if key is None:
            log.write(conn_id, "direct_unlock=0 reason=no_key")
            raise HandshakeError(8, "no_direct_key")
        inner = encrypt_envelope(key, self.payload)
        obj = {"iv": "", "type": TYPE_SERVER_UNLOCK, "data": {"a": inner}}
        wire = encode_json(obj)
        await ws.send(wire)
        log.write(
            conn_id,
            "send step=1 type=%s plaintext=1 dummy_iv=1 direct=1 inner_key=session "
            "payload_bytes=%d inner_cipher_bytes=%d bytes=%d"
            % (TYPE_SERVER_UNLOCK, len(self.payload), len(inner["message"]), len(wire)),
        )
        log.write(conn_id, "auth_complete=1")
        log.write(conn_id, f"auth ok step=direct_unlock conn={conn_id}")
        while True:
            try:
                raw = await ws.recv()
            except ConnectionClosed:
                log.write(conn_id, "close code=unknown")
                return
            except Exception:
                return
            log.write(conn_id, f"recv after_direct_unlock bytes={len(raw) if hasattr(raw, '__len__') else 0}")

    async def _run_handshake(self, ws, conn_id: int, log: StepLog, conn_state: dict) -> bytes:
        # Step 1: plaintext JSON with a dummy iv key, carrying the RSA SPKI key.
        first = {"iv": "", "type": TYPE_SERVER_RSA, "data": {"g": self.spki_b64}}
        first_text = encode_json(first)
        await ws.send(first_text)
        log.write(
            conn_id,
            f"send step=1 type={TYPE_SERVER_RSA} plaintext=1 dummy_iv=1 bytes={len(first_text)}",
        )

        # Step 2: plaintext client reply with RSA-OAEP-SHA256(session_key).
        msg = await self._recv_message(
            ws, conn_id, log, step=2, session_key=None, timeout=self.handshake_timeout
        )
        if msg.get("type") != TYPE_CLIENT_RSA:
            raise HandshakeError(7, "unexpected_type")
        data = msg.get("data")
        g = data.get("g") if isinstance(data, dict) else None
        if not isinstance(g, str):
            raise HandshakeError(2, "missing_rsa_ciphertext")
        try:
            ciphertext = b64d(g)
            session_key = self.private_key.decrypt(
                ciphertext,
                padding.OAEP(
                    mgf=padding.MGF1(algorithm=hashes.SHA256()),
                    algorithm=hashes.SHA256(),
                    label=None,
                ),
            )
        except Exception:
            log.write(conn_id, f"rsa_decrypt step=2 ok=0 cipher_b64_len={len(g)}")
            raise HandshakeError(1, "rsa_decrypt_failed")
        if len(session_key) != 32:
            log.write(conn_id, f"rsa_decrypt step=2 ok=0 session_key_len={len(session_key)}")
            raise HandshakeError(1, "bad_session_key_length")
        log.write(
            conn_id,
            f"rsa_decrypt step=2 ok=1 cipher_bytes={len(ciphertext)} session_key_len={len(session_key)}",
        )
        conn_state["session_key"] = session_key

        # Step 3: nonce challenge, encrypted under the session key.
        nonce = secrets.token_hex(16)
        await self._send_encrypted(
            ws,
            conn_id,
            log,
            step=3,
            session_key=session_key,
            obj={"type": TYPE_SERVER_NONCE, "data": {"n": nonce}},
            extra=f"nonce_len={len(nonce)}",
        )

        # Step 4: client identifier + nonce echo.
        msg = await self._recv_message(
            ws, conn_id, log, step=4, session_key=session_key, timeout=self.handshake_timeout
        )
        if msg.get("type") != TYPE_CLIENT_IDENTIFIER:
            raise HandshakeError(7, "unexpected_type")
        data = msg.get("data")
        data = data if isinstance(data, dict) else {}
        identifier = data.get("identifier")
        client_nonce = data.get("nonce")
        id_ok = (
            isinstance(identifier, str)
            and len(identifier) == 30
            and all(ch in "0123456789ABCDEF" for ch in identifier)
        )
        nonce_match = isinstance(client_nonce, str) and client_nonce == nonce
        log.write(
            conn_id,
            "identifier step=4 len=%d hex_upper_30=%d nonce_match=%d"
            % (len(identifier) if isinstance(identifier, str) else -1, int(id_ok), int(nonce_match)),
        )

        # Step 5: packed arithmetic challenge.
        op, b, c, packed, expected = make_challenge()
        await self._send_encrypted(
            ws,
            conn_id,
            log,
            step=5,
            session_key=session_key,
            obj={
                "type": TYPE_SERVER_CHALLENGE,
                "data": {"a": op, "b": b, "c": c, "d": packed},
            },
            extra=f"op={op}",
        )

        # Step 6: client arithmetic answer.
        msg = await self._recv_message(
            ws, conn_id, log, step=6, session_key=session_key, timeout=self.handshake_timeout
        )
        if msg.get("type") != TYPE_CLIENT_ANSWER:
            raise HandshakeError(7, "unexpected_type")
        data = msg.get("data")
        data = data if isinstance(data, dict) else {}
        answer = data.get("a")
        if isinstance(answer, bool) or not isinstance(answer, int):
            log.write(conn_id, "answer step=6 ok=0 valid_int=0")
            raise HandshakeError(1, "bad_answer")
        got = int(answer) & MASK64
        ok = got == expected
        log.write(conn_id, f"answer step=6 ok={int(ok)}")
        if not ok:
            raise HandshakeError(1, "wrong_answer")

        # Step 7: keepalive, expect client ACK.
        await self._send_encrypted(
            ws,
            conn_id,
            log,
            step=7,
            session_key=session_key,
            obj={"type": TYPE_SERVER_KEEPALIVE, "data": {}},
            extra="keepalive=1",
        )
        msg = await self._recv_message(
            ws, conn_id, log, step=8, session_key=session_key, timeout=self.handshake_timeout
        )
        ack_ok = msg.get("type") == TYPE_CLIENT_KEEPALIVE_ACK
        log.write(conn_id, f"keepalive_ack step=8 ok={int(ack_ok)}")

        # Step 9: final unlock. Inner envelope uses the static key; outer uses session key.
        inner_envelope = encrypt_envelope(self.static_key, self.payload)
        outer_obj = {"type": TYPE_SERVER_UNLOCK, "data": {"a": inner_envelope}}
        plain = encode_json(outer_obj).encode("utf-8")
        outer_envelope = encrypt_envelope(session_key, plain)
        wire = encode_json(outer_envelope)
        await ws.send(wire)
        log.write(
            conn_id,
            "send step=9 type=%s encrypted=1 outer_key=session inner_key=static "
            "payload_bytes=%d inner_cipher_bytes=%d plaintext_bytes=%d wire_bytes=%d"
            % (
                TYPE_SERVER_UNLOCK,
                len(self.payload),
                len(inner_envelope["message"]),
                len(plain),
                len(wire),
            ),
        )
        log.write(conn_id, "auth_complete=1")
        log.write(conn_id, f"auth ok step=unlock conn={conn_id}")
        return session_key

    async def _post_auth_loop(self, ws, conn_id: int, log: StepLog, session_key: bytes) -> None:
        step = 10
        while True:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=self.keepalive_interval)
            except asyncio.TimeoutError:
                await self._send_encrypted(
                    ws,
                    conn_id,
                    log,
                    step=step,
                    session_key=session_key,
                    obj={"type": TYPE_SERVER_KEEPALIVE, "data": {}},
                    extra="keepalive=1",
                )
                step += 1
                continue
            except ConnectionClosed as exc:
                log.write(conn_id, f"close code={getattr(exc, 'code', 'unknown')}")
                return

            try:
                msg = self._decode_incoming(raw, conn_id, log, step, session_key)
            except HandshakeError as err:
                log.write(conn_id, f"post_auth_error code={err.code} error_code={err.code} reason={err.reason}")
                await self._send_error(ws, conn_id, log, session_key, err.code)
                await self._close_ws(ws, conn_id, log, 1000, "auth error")
                return
            if msg is None:
                step += 1
                continue
            msg_type = msg.get("type")
            if msg_type == TYPE_CLIENT_KEEPALIVE_ACK:
                log.write(conn_id, f"keepalive_ack step={step} ok=1")
            else:
                log.write(conn_id, f"unexpected step={step} type={msg_type if isinstance(msg_type, str) else '?'}")
            step += 1

    async def _recv_message(
        self,
        ws,
        conn_id: int,
        log: StepLog,
        step: int,
        session_key: bytes | None,
        timeout: float,
    ) -> dict:
        try:
            raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
        except asyncio.TimeoutError:
            log.write(conn_id, f"recv step={step} timeout=1 timeout_s={timeout:g}")
            raise HandshakeError(8, "recv_timeout")
        msg = self._decode_incoming(raw, conn_id, log, step, session_key)
        if msg is None:
            raise HandshakeError(7, "not_object")
        return msg

    def _decode_incoming(
        self,
        raw,
        conn_id: int,
        log: StepLog,
        step: int,
        session_key: bytes | None,
    ) -> dict | None:
        if not isinstance(raw, str):
            log.write(conn_id, f"recv step={step} binary=1 bytes={len(raw)}")
            raise HandshakeError(7, "binary_frame")
        try:
            outer = json.loads(raw)
        except Exception:
            log.write(conn_id, f"recv step={step} json=0 bytes={len(raw)}")
            raise HandshakeError(7, "bad_json")
        if not isinstance(outer, dict):
            log.write(conn_id, f"recv step={step} json_object=0 bytes={len(raw)}")
            raise HandshakeError(7, "not_object")

        has_message = "message" in outer
        has_iv = "iv" in outer
        if not has_message:
            msg_type = outer.get("type")
            msg_type = msg_type if isinstance(msg_type, str) else "?"
            log.write(
                conn_id,
                f"recv step={step} type={msg_type} encrypted=0 decrypted=0 bytes={len(raw)} iv_present={int(has_iv)}",
            )
            return outer

        if session_key is None:
            log.write(
                conn_id,
                f"recv step={step} encrypted=1 bytes={len(raw)} decrypted=0 reason=no_session_key",
            )
            raise HandshakeError(1, "encrypted_before_key")
        try:
            plain = decrypt_envelope(session_key, outer)
        except Exception:
            log.write(conn_id, f"recv step={step} encrypted=1 bytes={len(raw)} decrypted=0")
            raise HandshakeError(2, "decrypt_failed")
        try:
            msg = json.loads(plain.decode("utf-8"))
        except Exception:
            log.write(
                conn_id,
                f"recv step={step} encrypted=1 bytes={len(raw)} decrypted=1 plaintext_bytes={len(plain)} json=0",
            )
            raise HandshakeError(7, "bad_plaintext_json")
        if not isinstance(msg, dict):
            log.write(
                conn_id,
                f"recv step={step} encrypted=1 bytes={len(raw)} decrypted=1 plaintext_bytes={len(plain)} json_object=0",
            )
            raise HandshakeError(7, "plaintext_not_object")
        msg_type = msg.get("type")
        msg_type = msg_type if isinstance(msg_type, str) else "?"
        log.write(
            conn_id,
            f"recv step={step} type={msg_type} encrypted=1 decrypted=1 bytes={len(raw)} plaintext_bytes={len(plain)}",
        )
        return msg

    async def _send_encrypted(
        self,
        ws,
        conn_id: int,
        log: StepLog,
        step: int,
        session_key: bytes,
        obj: dict,
        extra: str = "",
    ) -> None:
        plain = encode_json(obj).encode("utf-8")
        envelope = encrypt_envelope(session_key, plain)
        wire = encode_json(envelope)
        await ws.send(wire)
        tail = f" {extra}" if extra else ""
        log.write(
            conn_id,
            f"send step={step} type={obj['type']} encrypted=1 plaintext_bytes={len(plain)} wire_bytes={len(wire)}{tail}",
        )

    async def _close_ws(
        self,
        ws,
        conn_id: int,
        log: StepLog,
        code: int,
        reason: str = "",
    ) -> None:
        try:
            await ws.close(code=code, reason=reason)
            log.write(conn_id, f"close code={code}")
        except Exception:
            log.write(conn_id, f"close_failed code={code}")

    async def _send_error(
        self,
        ws,
        conn_id: int,
        log: StepLog,
        session_key: bytes | None,
        code: int,
    ) -> None:
        obj = {"type": TYPE_SERVER_ERROR, "data": {"0": int(code)}}
        try:
            if session_key is not None:
                plain = encode_json(obj).encode("utf-8")
                wire = encode_json(encrypt_envelope(session_key, plain))
                await ws.send(wire)
                log.write(
                    conn_id,
                    f"send type={TYPE_SERVER_ERROR} encrypted=1 error_code={code} plaintext_bytes={len(plain)} wire_bytes={len(wire)}",
                )
            else:
                wire = encode_json({"iv": "", **obj})
                await ws.send(wire)
                log.write(
                    conn_id,
                    f"send type={TYPE_SERVER_ERROR} plaintext=1 dummy_iv=1 error_code={code} wire_bytes={len(wire)}",
                )
        except Exception:
            log.write(conn_id, f"send_error_failed error_code={code}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Local TLS WebSocket auth server for the Potassium executor handshake."
    )
    parser.add_argument("--host", default="127.0.0.1", help="bind address (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=18444, help="bind port (default 18444; use 443 for hosts mapping)")
    parser.add_argument("--cert", type=Path, default=DEFAULT_CERT, help="TLS certificate PEM")
    parser.add_argument("--key", type=Path, default=DEFAULT_KEY, help="TLS private key PEM")
    parser.add_argument("--static-key-file", type=Path, default=DEFAULT_STATIC_KEY_FILE, help="static_key.json path")
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG_FILE, help="step log file path")
    parser.add_argument("--payload", default=None, help="unlock payload string (default: local JWT-like token)")
    parser.add_argument("--payload-file", type=Path, default=None, help="read unlock payload bytes from a file")
    parser.add_argument("--keepalive-interval", type=float, default=20.0, help="seconds between keepalives (must be < 65)")
    parser.add_argument("--handshake-timeout", type=float, default=15.0, help="seconds to wait for each client step")
    parser.add_argument("--rsa-bits", type=int, default=2048, help="RSA key size for the handshake (default 2048)")
    direct_env = os.environ.get("POTASSIUM_CRACK_DIRECT_KEY") or ""
    if not direct_env and (SCRIPT_DIR / "direct_mode.flag").exists():
        direct_env = str(SCRIPT_DIR / "direct_key.bin")
    parser.add_argument("--direct-unlock-key-file", type=Path, default=(Path(direct_env) if direct_env else None), help="2.7.6 experiment: send the unlock with this session key file instead of the 1.8.0 handshake (or env POTASSIUM_CRACK_DIRECT_KEY, or direct_mode.flag next to this file)")
    parser.add_argument("--self-signed", action="store_true", help="create a self-signed test cert if missing")
    parser.add_argument("--quiet", action="store_true", help="write only to the log file, not stderr")
    args = parser.parse_args(argv)
    if not (0 < args.keepalive_interval < 65):
        parser.error("--keepalive-interval must be > 0 and < 65 seconds")
    if args.handshake_timeout <= 0:
        parser.error("--handshake-timeout must be > 0")
    if args.rsa_bits < 2048:
        parser.error("--rsa-bits must be >= 2048")
    if args.payload is not None and args.payload_file is not None:
        parser.error("use either --payload or --payload-file")
    return args


async def run_server(args: argparse.Namespace) -> None:
    if not args.cert.exists() or not args.key.exists():
        if args.self_signed:
            generate_self_signed_cert(args.cert, args.key)
        else:
            raise SystemExit(
                f"cert/key not found: {args.cert} / {args.key} (pass --self-signed to create a test cert)"
            )

    static_key = load_static_key(args.static_key_file)
    if args.payload_file is not None:
        payload = args.payload_file.read_bytes()
    elif args.payload is not None:
        payload = args.payload.encode("utf-8")
    else:
        payload = default_payload()

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=args.rsa_bits)
    log = StepLog(args.log, echo=not args.quiet)

    ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ssl_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        ssl_ctx.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20:!aNULL:!eNULL:!MD5:!RC4:!3DES")
    except ssl.SSLError:
        pass
    ssl_ctx.load_cert_chain(certfile=str(args.cert), keyfile=str(args.key))

    server = AuthServer(
        private_key=private_key,
        static_key=static_key,
        payload=payload,
        log=log,
        keepalive_interval=args.keepalive_interval,
        handshake_timeout=args.handshake_timeout,
        direct_key_file=args.direct_unlock_key_file,
    )

    async with serve(
        server.handle,
        args.host,
        args.port,
        ssl=ssl_ctx,
        compression=None,
        ping_interval=20,
        ping_timeout=20,
        max_size=1 << 20,
    ):
        log.write(
            None,
            "listening host=%s port=%d tls=1 cert_bytes=%d rsa_bits=%d spki_der_bytes=%d "
            "static_key_len=%d payload_bytes=%d keepalive_interval_s=%g"
            % (
                args.host,
                args.port,
                args.cert.stat().st_size,
                args.rsa_bits,
                len(server.spki_der),
                len(static_key),
                len(payload),
                args.keepalive_interval,
            ),
        )
        stop: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        for sig in (getattr(signal, "SIGINT", None), getattr(signal, "SIGTERM", None)):
            if sig is None:
                continue
            try:
                asyncio.get_running_loop().add_signal_handler(
                    sig, lambda: None if stop.done() else stop.set_result(None)
                )
            except (NotImplementedError, RuntimeError):
                pass
        await stop

    log.write(None, "stopped")
    log.close()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        asyncio.run(run_server(args))
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
