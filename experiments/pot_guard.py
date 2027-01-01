#!/usr/bin/env python3
"""Potassium 2.7.6 unlock experiment: patch Potassium.dll in Roblox memory and hand the
session AES key to the local auth server.

Hidden helper (pythonw or CREATE_NO_WINDOW). Waits for RobloxPlayerBeta.exe, attaches as a
debugger, waits for Potassium.dll to load and then:
  1. patches the FNV-1a 64 helper at base+0x114a10 to `mov rax, 0x81fb71ef71f28e79; ret`
     (the VM compares FNV1a64(type) with the unlock constant, so any type string reaches the
     unlock branch);
  2. writes 1000.0 into the latency gate at base+0x4dd638 (gate needs > 12.0);
  3. reads g_SessionAesKey (SecByteBlock at base+0x4cba00: ptr, base+0x4cba08: size) and
     writes the 32 key bytes to --out so wss_auth.py --direct-unlock-key-file can encrypt
     the unlock message with it;
  4. detaches (patches stay in memory).

Usage:
  pythonw pot_guard.py --out "%LOCALAPPDATA%\\Potassium\\Crack\\direct_key.bin" --timeout 90
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import os
import struct
import sys
import threading
import time

FNV_RVA = 0x114A10
GATE_RVA = 0x4DD638
KEY_PTR_RVA = 0x4CBA00
KEY_SIZE_RVA = 0x4CBA08
UNLOCK_FNV = 0x81FB71EF71F28E79
GATE_VALUE = 1000.0


def log(msg):
    try:
        p = os.path.join(os.environ.get("LOCALAPPDATA", "."), "Potassium", "Crack", "pot_guard.log")
        with open(p, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + str(msg) + "\n")
    except Exception:
        pass


k32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
HANDLE = ctypes.c_void_p
k32.CreateToolhelp32Snapshot.restype = HANDLE
k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
k32.OpenProcess.restype = HANDLE
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.DebugActiveProcess.argtypes = [wt.DWORD]
k32.DebugActiveProcessStop.argtypes = [wt.DWORD]
k32.DebugSetProcessKillOnExit.argtypes = [wt.BOOL]
k32.WaitForDebugEvent.argtypes = [ctypes.c_void_p, wt.DWORD]
k32.ContinueDebugEvent.argtypes = [wt.DWORD, wt.DWORD, wt.DWORD]
k32.VirtualProtectEx.argtypes = [HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, ctypes.POINTER(wt.DWORD)]
k32.WriteProcessMemory.argtypes = [HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.ReadProcessMemory.argtypes = [HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.K32GetMappedFileNameW.argtypes = [HANDLE, ctypes.c_void_p, wt.LPWSTR, wt.DWORD]
k32.K32GetMappedFileNameW.restype = wt.DWORD
k32.CloseHandle.argtypes = [HANDLE]
psapi.EnumProcessModules.argtypes = [HANDLE, ctypes.POINTER(ctypes.c_void_p), wt.DWORD, ctypes.POINTER(wt.DWORD)]
psapi.GetModuleBaseNameW.argtypes = [HANDLE, ctypes.c_void_p, wt.LPWSTR, wt.DWORD]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wt.DWORD),
                ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", wt.WCHAR * 260)]


def find_pids(name):
    snap = k32.CreateToolhelp32Snapshot(2, 0)
    if not snap or snap == HANDLE(-1).value:
        return []
    out = []
    try:
        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if k32.Process32FirstW(HANDLE(snap), ctypes.byref(pe)):
            while True:
                if pe.szExeFile.lower() == name.lower():
                    out.append(pe.th32ProcessID)
                if not k32.Process32NextW(HANDLE(snap), ctypes.byref(pe)):
                    break
    finally:
        k32.CloseHandle(HANDLE(snap))
    return out


def rd(hproc, addr, n):
    buf = ctypes.create_string_buffer(n)
    got = ctypes.c_size_t()
    if k32.ReadProcessMemory(hproc, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)) and got.value == n:
        return buf.raw
    return None


def wr(hproc, addr, data):
    old = wt.DWORD()
    if not k32.VirtualProtectEx(hproc, ctypes.c_void_p(addr), len(data), 0x40, ctypes.byref(old)):
        return False
    w = ctypes.c_size_t()
    ok = k32.WriteProcessMemory(hproc, ctypes.c_void_p(addr), data, len(data), ctypes.byref(w))
    old2 = wt.DWORD()
    k32.VirtualProtectEx(hproc, ctypes.c_void_p(addr), len(data), old.value, ctypes.byref(old2))
    return bool(ok and w.value == len(data))


def mapped_name(hproc, base):
    buf = ctypes.create_unicode_buffer(520)
    n = k32.K32GetMappedFileNameW(hproc, ctypes.c_void_p(base), buf, 520)
    return buf.value if n else ""


def find_module(hproc, exe_name):
    arr = (ctypes.c_void_p * 1024)()
    need = wt.DWORD()
    if not psapi.EnumProcessModules(hproc, arr, ctypes.sizeof(arr), ctypes.byref(need)):
        return 0
    n = min(need.value // ctypes.sizeof(ctypes.c_void_p), 1024)
    buf = ctypes.create_unicode_buffer(260)
    for i in range(n):
        psapi.GetModuleBaseNameW(hproc, arr[i], buf, 260)
        if buf.value.lower() == exe_name.lower():
            return arr[i] or 0
    return 0


class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                ("AllocationProtect", wt.DWORD), ("PartitionId", wt.WORD), ("pad0", wt.WORD),
                ("RegionSize", ctypes.c_size_t), ("State", wt.DWORD), ("Protect", wt.DWORD),
                ("Type", wt.DWORD), ("pad1", wt.DWORD)]


k32.VirtualQueryEx.argtypes = [HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
k32.VirtualQueryEx.restype = ctypes.c_size_t

CA_BLOCK_LEN = 969
CA_BEGIN = b"-----BEGIN CERTIFICATE-----"
CA_END = b"-----END CERTIFICATE-----"


def patch_ca(hproc, ca_pem):
    """Find the 969-byte embedded WE1 root CA PEM in the DLL heap and replace it with ca_pem."""
    body = ca_pem.strip() + b"\n"
    if len(body) > CA_BLOCK_LEN:
        return False
    fill = body + b"\n" * (CA_BLOCK_LEN - len(body))
    addr = 0
    max_addr = 0x7FFFFFFEFFFF
    while addr < max_addr:
        mbi = MBI()
        n = k32.VirtualQueryEx(hproc, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(MBI))
        if not n:
            break
        base = mbi.BaseAddress or 0
        size = mbi.RegionSize or 0
        if size == 0:
            break
        if mbi.State == 0x1000 and mbi.Type == 0x20000 and (mbi.Protect & 0xFF) in (0x04, 0x08, 0x40, 0x80):
            pos = base
            end = base + size
            chunk = 2 << 20
            while pos < end:
                nread = min(chunk, end - pos)
                data = rd(hproc, pos, nread)
                if data:
                    i = data.find(CA_BEGIN)
                    while i >= 0:
                        j = data.find(CA_END, i)
                        if j >= 0:
                            block_end = j + len(CA_END)
                            plen = block_end - i
                            if plen <= CA_BLOCK_LEN:
                                tail = data[block_end:i + CA_BLOCK_LEN]
                                if tail.strip(b"\r\n") == b"" and plen + len(tail) >= CA_BLOCK_LEN - 2:
                                    ok = wr(hproc, pos + i, fill)
                                    log("ca block at %#x len=%d patched=%s" % (pos + i, plen, ok))
                                    if ok:
                                        return True
                        i = data.find(CA_BEGIN, i + 1)
                pos += nread
        addr = base + size
    return False


def _ca_worker(hproc, ca_pem, deadline):
    tries = 0
    while time.time() < deadline:
        tries += 1
        if patch_ca(hproc, ca_pem):
            log("ca patched after %d tries" % tries)
            return
        time.sleep(0.15)
    log("ca not patched after %d tries" % tries)


def write_key(path, key):
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(key)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="session key file for wss_auth.py --direct-unlock-key-file")
    ap.add_argument("--timeout", type=float, default=90.0)
    ap.add_argument("--pid", type=int, default=0)
    ap.add_argument("--ca", default=os.path.join(os.environ.get("LOCALAPPDATA", "."), "Potassium", "Crack", "ca.crt"))
    args = ap.parse_args()
    ca_pem = b""
    try:
        ca_pem = open(args.ca, "rb").read()
    except OSError:
        log("ca.crt not found: %s" % args.ca)
    DBG_CONTINUE = 0x00010002
    DBG_EXCEPTION_NOT_HANDLED = 0x80010001
    deadline = time.time() + args.timeout
    pid = args.pid
    while not pid and time.time() < deadline:
        pids = find_pids("RobloxPlayerBeta.exe")
        pid = pids[0] if pids else 0
        if not pid:
            time.sleep(0.05)
    if not pid:
        log("no RobloxPlayerBeta.exe found")
        return 1
    log("attaching pid %d" % pid)
    if not k32.DebugActiveProcess(pid):
        log("DebugActiveProcess failed err=%d" % ctypes.get_last_error())
        return 1
    k32.DebugSetProcessKillOnExit(False)
    hproc = k32.OpenProcess(0x1F0FFF, False, pid)
    ev = (ctypes.c_byte * 176)()
    base = 0
    patched = False
    key_written = False
    ca_thread = None
    try:
        while time.time() < deadline and not key_written:
            if k32.WaitForDebugEvent(ctypes.byref(ev), 50):
                raw = bytes(ev)
                code = struct.unpack_from("<I", raw, 0)[0]
                tid = struct.unpack_from("<I", raw, 8)[0]
                cont = DBG_CONTINUE
                if code == 6:
                    dbase = struct.unpack_from("<Q", raw, 24)[0]
                    name = mapped_name(hproc, dbase) if hproc else ""
                    if name.lower().endswith("\\potassium.dll"):
                        base = dbase
                        log("Potassium.dll base=%#x" % base)
                elif code == 1:
                    ecode = struct.unpack_from("<I", raw, 16)[0]
                    if ecode != 0x80000003:
                        cont = DBG_EXCEPTION_NOT_HANDLED
                elif code == 5:
                    k32.ContinueDebugEvent(pid, tid, DBG_CONTINUE)
                    log("process exited")
                    break
                k32.ContinueDebugEvent(pid, tid, cont)
            if not hproc:
                hproc = k32.OpenProcess(0x1F0FFF, False, pid)
                if not hproc:
                    continue
            if not base:
                base = find_module(hproc, "Potassium.dll")
                if base:
                    log("Potassium.dll base=%#x (enum)" % base)
            if base and not patched:
                orig = rd(hproc, base + FNV_RVA, 12)
                patch = b"\x48\xb8" + struct.pack("<Q", UNLOCK_FNV) + b"\xc3"
                ok1 = wr(hproc, base + FNV_RVA, patch)
                ok2 = wr(hproc, base + GATE_RVA, struct.pack("<d", GATE_VALUE))
                patched = bool(ok1 and ok2)
                log("patched fnv=%s gate=%s orig=%s" % (ok1, ok2, orig.hex() if orig else "?"))
            if patched and ca_pem and ca_thread is None:
                ca_thread = threading.Thread(target=_ca_worker, args=(hproc, ca_pem, deadline), daemon=True)
                ca_thread.start()
            if patched:
                hdr = rd(hproc, base + KEY_PTR_RVA, 16)
                if hdr:
                    ptr, size = struct.unpack("<QQ", hdr)
                    if 0 < size <= 64 and ptr > 0x10000:
                        key = rd(hproc, ptr, 32)
                        if key and any(key):
                            write_key(args.out, key)
                            key_written = True
                            log("session key written (%d bytes, size=%d)" % (len(key), size))
                            break
    except Exception as exc:
        log("error %r" % (exc,))
    try:
        k32.DebugActiveProcessStop(pid)
    except Exception:
        pass
    if hproc:
        k32.CloseHandle(hproc)
    log("done key_written=%s" % key_written)
    return 0 if key_written else 1


if __name__ == "__main__":
    sys.exit(main())
