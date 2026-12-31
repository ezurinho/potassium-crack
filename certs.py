"""Generate a local ECDSA P-256 root CA and an RSA 2048 server certificate for
the Potassium local HTTPS API and WSS auth.

Writes four PEM files next to this script (or into --out DIR):
  ca.crt, ca.key, server.crt, server.key

The root CA is ECDSA P-256 (prime256v1). Its PEM is 664 bytes, so it fits in the
969-byte embedded root CA slot that the live 2.7.6 executor DLL builds in memory
at init (see notes_v0.2.2.md). The server certificate is RSA 2048, signed by this
EC CA, and carries SANs for:
  api.potassium.pro, files.potassium.pro, auth-3430394859384.potassium.pro,
  chat.potassium.pro, telemetry.potassium.pro, localhost, 127.0.0.1

Uses the 'cryptography' package when installed, otherwise falls back to
openssl.exe (Git for Windows or PATH). Runs without any visible window.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import ipaddress
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

DNS_NAMES = [
    "api.potassium.pro",
    "files.potassium.pro",
    "auth-3430394859384.potassium.pro",
    "chat.potassium.pro",
    "telemetry.potassium.pro",
    "localhost",
]
IP_ADDRESSES = ["127.0.0.1"]

CA_COMMON_NAME = "Potassium Local Root CA"
CA_ORG = "Potassium Local"
SERVER_COMMON_NAME = "api.potassium.pro"
VALID_DAYS = 3650

FILE_NAMES = ("ca.crt", "ca.key", "server.crt", "server.key")
CREATE_NO_WINDOW = 0x08000000


def _have_all(out_dir: Path) -> bool:
    return all((out_dir / name).is_file() and (out_dir / name).stat().st_size > 0 for name in FILE_NAMES)


def _write_private(path: Path, data: bytes) -> None:
    path.write_bytes(data)
    if os.name != "nt":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def _generate_with_cryptography(out_dir: Path) -> None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec, rsa
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    now = dt.datetime.now(dt.timezone.utc)
    not_before = now - dt.timedelta(days=1)
    not_after = now + dt.timedelta(days=VALID_DAYS)

    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, CA_ORG),
            x509.NameAttribute(NameOID.COMMON_NAME, CA_COMMON_NAME),
        ]
    )
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before)
        .not_valid_after(not_after)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    server_name = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, CA_ORG),
            x509.NameAttribute(NameOID.COMMON_NAME, SERVER_COMMON_NAME),
        ]
    )
    san_entries = [x509.DNSName(name) for name in DNS_NAMES]
    san_entries += [x509.IPAddress(ipaddress.ip_address(addr)) for addr in IP_ADDRESSES]
    server_cert = (
        x509.CertificateBuilder()
        .subject_name(server_name)
        .issuer_name(ca_name)
        .public_key(server_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before)
        .not_valid_after(not_after)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=True,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(server_key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    cert_pem = serialization.Encoding.PEM
    key_pem = serialization.PrivateFormat.PKCS8
    no_enc = serialization.NoEncryption()

    (out_dir / "ca.crt").write_bytes(ca_cert.public_bytes(cert_pem))
    _write_private(
        out_dir / "ca.key",
        ca_key.private_bytes(encoding=serialization.Encoding.PEM, format=key_pem, encryption_algorithm=no_enc),
    )
    (out_dir / "server.crt").write_bytes(server_cert.public_bytes(cert_pem))
    _write_private(
        out_dir / "server.key",
        server_key.private_bytes(encoding=serialization.Encoding.PEM, format=key_pem, encryption_algorithm=no_enc),
    )


def _find_openssl() -> str | None:
    found = shutil.which("openssl")
    if found:
        return found
    candidates = [
        r"C:\Program Files\Git\usr\bin\openssl.exe",
        r"C:\Program Files\Git\mingw64\bin\openssl.exe",
        r"C:\Program Files (x86)\Git\usr\bin\openssl.exe",
        r"C:\Program Files (x86)\Git\mingw64\bin\openssl.exe",
    ]
    for cand in candidates:
        if Path(cand).is_file():
            return cand
    return None


def _run(cmd: list[str]) -> None:
    flags = CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(cmd, capture_output=True, text=True, creationflags=flags)
    if proc.returncode != 0:
        raise RuntimeError(f"command failed ({proc.returncode}): {cmd[0]} {cmd[1]}\n{proc.stderr.strip()}")


def _generate_with_openssl(out_dir: Path) -> None:
    openssl = _find_openssl()
    if not openssl:
        raise RuntimeError(
            "Neither the 'cryptography' package nor openssl.exe was found. "
            "Install cryptography (pip install cryptography) or Git for Windows."
        )
    with tempfile.TemporaryDirectory(prefix="pot_certs_") as tmp:
        tmp_dir = Path(tmp)
        cnf = tmp_dir / "openssl.cnf"
        alt_lines = "\n".join(f"DNS.{i + 1} = {name}" for i, name in enumerate(DNS_NAMES))
        alt_lines += "\n" + "\n".join(f"IP.{i + 1} = {addr}" for i, addr in enumerate(IP_ADDRESSES))
        cnf.write_text(
            "[req]\n"
            "distinguished_name = dn\n"
            "prompt = no\n"
            "[dn]\n"
            "[v3_ca]\n"
            "basicConstraints = critical,CA:TRUE\n"
            "keyUsage = critical,keyCertSign,cRLSign,digitalSignature\n"
            "subjectKeyIdentifier = hash\n"
            "authorityKeyIdentifier = keyid:always\n"
            "[v3_server]\n"
            "basicConstraints = critical,CA:FALSE\n"
            "keyUsage = critical,digitalSignature,keyEncipherment\n"
            "extendedKeyUsage = serverAuth\n"
            "subjectAltName = @alt_names\n"
            "[alt_names]\n"
            f"{alt_lines}\n",
            encoding="utf-8",
        )
        ca_key = tmp_dir / "ca.key"
        ca_crt = tmp_dir / "ca.crt"
        srv_key = tmp_dir / "server.key"
        srv_csr = tmp_dir / "server.csr"
        srv_crt = tmp_dir / "server.crt"

        _run([openssl, "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(ca_key)])
        _run(
            [
                openssl,
                "req",
                "-x509",
                "-new",
                "-key",
                str(ca_key),
                "-sha256",
                "-days",
                str(VALID_DAYS),
                "-out",
                str(ca_crt),
                "-subj",
                f"/O={CA_ORG}/CN={CA_COMMON_NAME}",
                "-config",
                str(cnf),
                "-extensions",
                "v3_ca",
            ]
        )
        _run(
            [
                openssl,
                "req",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-sha256",
                "-keyout",
                str(srv_key),
                "-out",
                str(srv_csr),
                "-subj",
                f"/O={CA_ORG}/CN={SERVER_COMMON_NAME}",
                "-config",
                str(cnf),
            ]
        )
        _run(
            [
                openssl,
                "x509",
                "-req",
                "-sha256",
                "-days",
                str(VALID_DAYS),
                "-in",
                str(srv_csr),
                "-CA",
                str(ca_crt),
                "-CAkey",
                str(ca_key),
                "-CAcreateserial",
                "-out",
                str(srv_crt),
                "-extfile",
                str(cnf),
                "-extensions",
                "v3_server",
            ]
        )
        (out_dir / "ca.crt").write_bytes(ca_crt.read_bytes())
        _write_private(out_dir / "ca.key", ca_key.read_bytes())
        (out_dir / "server.crt").write_bytes(srv_crt.read_bytes())
        _write_private(out_dir / "server.key", srv_key.read_bytes())


def ca_thumbprint(ca_crt_path: Path | str) -> str:
    """Return the SHA-1 thumbprint of the CA certificate (uppercase hex)."""
    import ssl

    pem = Path(ca_crt_path).read_text(encoding="ascii")
    der = ssl.PEM_cert_to_DER_cert(pem)
    return hashlib.sha1(der).hexdigest().upper()


def ensure(out_dir: Path | str | None = None, force: bool = False, verbose: bool = True) -> dict[str, Path]:
    """Create the CA and server certificate if missing. Returns the four file paths."""
    out = Path(out_dir) if out_dir else BASE_DIR
    out.mkdir(parents=True, exist_ok=True)
    paths = {name: out / name for name in FILE_NAMES}

    if not force and _have_all(out):
        if verbose:
            print(f"certs: using existing files in {out}")
            print(f"certs: CA SHA-1 thumbprint {ca_thumbprint(paths['ca.crt'])}")
        return paths

    for path in paths.values():
        try:
            path.unlink()
        except FileNotFoundError:
            pass

    try:
        import cryptography  # noqa: F401

        backend = "cryptography"
        _generate_with_cryptography(out)
    except ImportError:
        backend = "openssl"
        _generate_with_openssl(out)

    if verbose:
        print(f"certs: generated with {backend} in {out}")
        print(f"certs: CA SHA-1 thumbprint {ca_thumbprint(paths['ca.crt'])}")
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate local EC P-256 root CA and RSA 2048 server certificate for Potassium HTTPS API."
    )
    parser.add_argument("--out", default=str(BASE_DIR), help="output folder (default: folder of this script)")
    parser.add_argument("--force", action="store_true", help="replace existing certificate files")
    args = parser.parse_args(argv)

    try:
        paths = ensure(args.out, force=args.force, verbose=True)
    except Exception as exc:
        print(f"certs: error: {exc}", file=sys.stderr)
        return 1

    out = Path(args.out)
    thumb = ca_thumbprint(paths["ca.crt"])
    print("")
    print("Files:")
    print(f"  CA cert:     {paths['ca.crt']}  (EC P-256, compact PEM)")
    print(f"  CA key:      {paths['ca.key']}  (EC P-256, keep private)")
    print(f"  Server cert: {paths['server.crt']}  (RSA 2048, signed by the EC CA)")
    print(f"  Server key:  {paths['server.key']}  (RSA 2048, keep private)")
    print(f"SANs: {', '.join(DNS_NAMES)}, {', '.join(IP_ADDRESSES)}")
    print("")
    print("Trust the CA (installer, run hidden):")
    print(f'  certutil -addstore -f Root "{paths["ca.crt"]}"')
    print(f'  certutil -user -addstore -f Root "{paths["ca.crt"]}"')
    print("")
    print("Remove the CA on uninstall:")
    print(f"  certutil -delstore Root {thumb}")
    print(f"  certutil -user -delstore Root {thumb}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
