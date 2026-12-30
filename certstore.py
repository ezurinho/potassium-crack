#!/usr/bin/env python3
"""Silent CurrentUser Root store add/find/remove via CryptoAPI (no certutil UI)."""
import ctypes
import ctypes.wintypes as wt
import base64

crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)

CERT_STORE_PROV_SYSTEM_W = ctypes.c_void_p(10)
CERT_SYSTEM_STORE_CURRENT_USER = 0x00010000
CERT_STORE_READONLY_FLAG = 0x8000
CERT_STORE_OPEN_EXISTING_FLAG = 0x4000
X509_ASN_ENCODING = 0x00000001
PKCS_7_ASN_ENCODING = 0x00010000
CERT_STORE_ADD_REPLACE_EXISTING = 3
CERT_SHA1_HASH_PROP_ID = 20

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


def _open_root(write=False):
    flags = CERT_SYSTEM_STORE_CURRENT_USER | CERT_STORE_OPEN_EXISTING_FLAG
    if not write:
        flags |= CERT_STORE_READONLY_FLAG
    h = crypt32.CertOpenStore(CERT_STORE_PROV_SYSTEM_W, 0, None, flags, ctypes.c_wchar_p("Root"))
    if not h:
        raise OSError(ctypes.get_last_error(), "CertOpenStore(CurrentUser\\Root) failed")
    return h


def _thumb(ctx):
    c = ctypes.cast(ctx, ctypes.POINTER(CERT_CONTEXT)).contents
    der = ctypes.string_at(c.pbCertEncoded, c.cbCertEncoded)
    import hashlib
    return hashlib.sha1(der).hexdigest()


def find_in_user_root(thumbprint):
    h = _open_root(write=False)
    hits = 0
    try:
        ctx = crypt32.CertEnumCertificatesInStore(h, None)
        while ctx:
            if _thumb(ctx) == thumbprint.lower():
                hits += 1
            ctx = crypt32.CertEnumCertificatesInStore(h, ctx)
    finally:
        crypt32.CertCloseStore(h, 0)
    return hits


def add_to_user_root(pem_bytes):
    der = pem_to_der(pem_bytes)
    h = _open_root(write=True)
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
            raise OSError(ctypes.get_last_error(), "CertAddEncodedCertificateToStore failed")
    finally:
        crypt32.CertCloseStore(h, 0)


def remove_from_user_root(thumbprint):
    target = thumbprint.lower()
    h = _open_root(write=True)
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
                raise OSError(ctypes.get_last_error(), "CertDeleteCertificateFromStore failed")
            removed += 1
    finally:
        crypt32.CertCloseStore(h, 0)
    return removed


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 3 and sys.argv[1] == "find":
        print(find_in_user_root(sys.argv[2]))
    elif len(sys.argv) >= 3 and sys.argv[1] == "add":
        add_to_user_root(open(sys.argv[2], "rb").read())
        print("added")
    elif len(sys.argv) >= 3 and sys.argv[1] == "remove":
        print("removed", remove_from_user_root(sys.argv[2]))
