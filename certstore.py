#!/usr/bin/env python3
"""Silent Root store add/find/remove via CryptoAPI (CurrentUser and LocalMachine, no certutil UI)."""
import base64
import ctypes
import ctypes.wintypes as wt
import hashlib
import sys

crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)

CERT_STORE_PROV_SYSTEM_W = ctypes.c_void_p(10)
CERT_SYSTEM_STORE_CURRENT_USER = 0x00010000
CERT_SYSTEM_STORE_LOCAL_MACHINE = 0x00020000
CERT_STORE_READONLY_FLAG = 0x8000
CERT_STORE_OPEN_EXISTING_FLAG = 0x4000
X509_ASN_ENCODING = 0x00000001
PKCS_7_ASN_ENCODING = 0x00010000
CERT_STORE_ADD_REPLACE_EXISTING = 3
CERT_SHA1_HASH_PROP_ID = 20

STORES = {
    "user": (CERT_SYSTEM_STORE_CURRENT_USER, "CurrentUser\\Root"),
    "machine": (CERT_SYSTEM_STORE_LOCAL_MACHINE, "LocalMachine\\Root"),
}

crypt32.CertOpenStore.restype = wt.HANDLE
crypt32.CertOpenStore.argtypes = [ctypes.c_void_p, wt.DWORD, wt.HANDLE, wt.DWORD, ctypes.c_void_p]
crypt32.CertCloseStore.argtypes = [wt.HANDLE, wt.DWORD]
crypt32.CertEnumCertificatesInStore.restype = ctypes.c_void_p
crypt32.CertEnumCertificatesInStore.argtypes = [wt.HANDLE, ctypes.c_void_p]
crypt32.CertGetCertificateContextProperty.argtypes = [ctypes.c_void_p, wt.DWORD, ctypes.c_void_p, ctypes.POINTER(wt.DWORD)]
crypt32.CertAddEncodedCertificateToStore.restype = wt.BOOL
crypt32.CertAddEncodedCertificateToStore.argtypes = [
    wt.HANDLE, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.c_void_p,
]
crypt32.CertDeleteCertificateFromStore.restype = wt.BOOL
crypt32.CertDeleteCertificateFromStore.argtypes = [ctypes.c_void_p]
crypt32.CertFreeCertificateContext.argtypes = [ctypes.c_void_p]


class CERT_CONTEXT(ctypes.Structure):
    _fields_ = [
        ("dwCertEncodingType", wt.DWORD),
        ("pbCertEncoded", ctypes.POINTER(ctypes.c_ubyte)),
        ("cbCertEncoded", wt.DWORD),
        ("pCertInfo", ctypes.c_void_p),
        ("hCertStore", wt.HANDLE),
    ]


def pem_to_der(pem_bytes):
    text = pem_bytes.decode("ascii")
    lines = [l.strip() for l in text.splitlines() if l.strip() and not l.startswith("-----")]
    return base64.b64decode("".join(lines))


def _norm_thumb(thumbprint):
    return (thumbprint or "").replace(" ", "").strip().lower()


def _open_root(store="user", write=False):
    if store not in STORES:
        raise ValueError("unknown store: %r (use user or machine)" % (store,))
    base, label = STORES[store]
    flags = base | CERT_STORE_OPEN_EXISTING_FLAG
    if not write:
        flags |= CERT_STORE_READONLY_FLAG
    h = crypt32.CertOpenStore(CERT_STORE_PROV_SYSTEM_W, 0, None, flags, ctypes.c_wchar_p("Root"))
    if not h:
        raise OSError(ctypes.get_last_error(), "CertOpenStore(%s) failed" % label)
    return h


def _thumb(ctx):
    c = ctypes.cast(ctx, ctypes.POINTER(CERT_CONTEXT)).contents
    der = ctypes.string_at(c.pbCertEncoded, c.cbCertEncoded)
    return hashlib.sha1(der).hexdigest()


def _find(store, thumbprint):
    target = _norm_thumb(thumbprint)
    h = _open_root(store, write=False)
    hits = 0
    try:
        ctx = crypt32.CertEnumCertificatesInStore(h, None)
        while ctx:
            if _thumb(ctx) == target:
                hits += 1
            ctx = crypt32.CertEnumCertificatesInStore(h, ctx)
    finally:
        crypt32.CertCloseStore(h, 0)
    return hits


def _add(store, pem_bytes, expect_thumb=None):
    der = pem_to_der(pem_bytes)
    tp = hashlib.sha1(der).hexdigest()
    if expect_thumb and tp != _norm_thumb(expect_thumb):
        raise ValueError("thumbprint mismatch: got %s expected %s" % (tp, expect_thumb))
    h = _open_root(store, write=True)
    try:
        ok = crypt32.CertAddEncodedCertificateToStore(
            h,
            X509_ASN_ENCODING | PKCS_7_ASN_ENCODING,
            ctypes.c_char_p(der),
            len(der),
            CERT_STORE_ADD_REPLACE_EXISTING,
            None,
        )
        if not ok:
            raise OSError(ctypes.get_last_error(), "CertAddEncodedCertificateToStore(%s) failed" % store)
    finally:
        crypt32.CertCloseStore(h, 0)
    return tp


def _remove(store, thumbprint):
    target = _norm_thumb(thumbprint)
    h = _open_root(store, write=True)
    removed = 0
    try:
        while True:
            hit = None
            ctx = crypt32.CertEnumCertificatesInStore(h, None)
            while ctx:
                if _thumb(ctx) == target:
                    hit = ctx
                    break
                ctx = crypt32.CertEnumCertificatesInStore(h, ctx)
            if not hit:
                break
            if not crypt32.CertDeleteCertificateFromStore(hit):
                raise OSError(ctypes.get_last_error(), "CertDeleteCertificateFromStore(%s) failed" % store)
            removed += 1
    finally:
        crypt32.CertCloseStore(h, 0)
    return removed


def find_in_user_root(thumbprint):
    return _find("user", thumbprint)


def add_to_user_root(pem_bytes, expect_thumb=None):
    return _add("user", pem_bytes, expect_thumb)


def remove_from_user_root(thumbprint):
    return _remove("user", thumbprint)


def find_in_machine_root(thumbprint):
    return _find("machine", thumbprint)


def add_to_machine_root(pem_bytes, expect_thumb=None):
    return _add("machine", pem_bytes, expect_thumb)


def remove_from_machine_root(thumbprint):
    return _remove("machine", thumbprint)


if __name__ == "__main__":
    args = sys.argv[1:]
    machine = "--machine" in args
    args = [a for a in args if a != "--machine"]
    store = "machine" if machine else "user"
    if len(args) >= 2 and args[0] == "find":
        print(_find(store, args[1]))
    elif len(args) >= 2 and args[0] == "add":
        pem = open(args[1], "rb").read()
        expect = args[2] if len(args) > 2 else None
        print("added", _add(store, pem, expect))
    elif len(args) >= 2 and args[0] == "remove":
        print("removed", _remove(store, args[1]))
    else:
        print("usage: certstore.py find|add|remove [--machine] <thumbprint|ca.crt> [thumbprint]")
        raise SystemExit(2)
