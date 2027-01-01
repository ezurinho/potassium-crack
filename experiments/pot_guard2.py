#!/usr/bin/env python3
"""Potassium 2.7.6 unlock helper (no debugger): patch Potassium.dll in Roblox memory and
hand the session AES key to the local auth server.

Hidden helper (pythonw or CREATE_NO_WINDOW). Waits for RobloxPlayerBeta.exe, opens the
process (no DebugActiveProcess, so Roblox anti-debug never sees a debugger), waits for
Potassium.dll to show up in the module list and then:
  1. patches the FNV-1a 64 helper at base+0x114a10 to `mov rax, 0x81fb71ef71f28e79; ret`;
  2. writes 1000.0 into the latency gate at base+0x4dd638 (gate needs > 12.0);
  3. replaces the 969-byte embedded WE1 root CA block in the heap with our ca.crt;
  4. reads g_SessionAesKey (base+0x4cba00 ptr, base+0x4cba08 size) and writes the 32 key
     bytes to --out so wss_auth.py can send the direct unlock.

Usage:
  pythonw pot_guard2.py --out "%LOCALAPPDATA%\\Potassium\\Crack\\direct_key.bin" --timeout 10800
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
CA_BLOCK_LEN = 969
CA_BEGIN = b"-----BEGIN CERTIFICATE-----"
CA_END = b"-----END CERTIFICATE-----"
SCAN_THREADS = 3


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
k32.VirtualProtectEx.argtypes = [HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, ctypes.POINTER(wt.DWORD)]
k32.WriteProcessMemory.argtypes = [HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.ReadProcessMemory.argtypes = [HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.CloseHandle.argtypes = [HANDLE]
psapi.EnumProcessModules.argtypes = [HANDLE, ctypes.POINTER(ctypes.c_void_p), wt.DWORD, ctypes.POINTER(wt.DWORD)]
psapi.GetModuleBaseNameW.argtypes = [HANDLE, ctypes.c_void_p, wt.LPWSTR, wt.DWORD]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wt.DWORD),
                ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", wt.WCHAR * 260)]


class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                ("AllocationProtect", wt.DWORD), ("PartitionId", wt.WORD), ("pad0", wt.WORD),
                ("RegionSize", ctypes.c_size_t), ("State", wt.DWORD), ("Protect", wt.DWORD),
                ("Type", wt.DWORD), ("pad1", wt.DWORD)]


k32.VirtualQueryEx.argtypes = [HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
k32.VirtualQueryEx.restype = ctypes.c_size_t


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


def collect_regions(hproc):
    """List of (base, size) for private RW/RWX/writecopy regions (heap candidates)."""
    out = []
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
            out.append((base, size))
        addr = base + size
    return out


def scan_region_list(hproc, regions, fill, stop, state, stats):
    """Scan regions for the 969-byte CA block; patch it and return True when found."""
    chunk = 1 << 20
    lock = state["lock"]
    for base, size in regions:
        if stop.is_set():
            return False
        pos = base
        end = base + size
        while pos < end:
            if stop.is_set():
                return False
            nread = min(chunk, end - pos)
            data = rd(hproc, pos, nread)
            if data:
                stats[0] += len(data)
                i = data.find(CA_BEGIN)
                while i >= 0:
                    j = data.find(CA_END, i)
                    if j >= 0:
                        block_end = j + len(CA_END)
                        plen = block_end - i
                        if plen <= CA_BLOCK_LEN:
                            tail = data[block_end:i + CA_BLOCK_LEN]
                            if tail.strip(b"\r\n") == b"" and plen + len(tail) >= CA_BLOCK_LEN - 2:
                                with lock:
                                    if state.get("ca_done"):
                                        return True
                                    ok = wr(hproc, pos + i, fill)
                                    if ok:
                                        state["ca_done"] = True
                                        stop.set()
                                log("ca block at %#x len=%d patched=%s" % (pos + i, plen, ok))
                                if ok:
                                    return True
                    i = data.find(CA_BEGIN, i + 1)
            pos += nread
    return False


def patch_ca_pass(hproc, ca_pem, priority, state):
    """One full pass: priority regions first, then all regions across SCAN_THREADS threads."""
    body = ca_pem.strip() + b"\n"
    if len(body) > CA_BLOCK_LEN:
        return False
    fill = body + b"\n" * (CA_BLOCK_LEN - len(body))
    stop = state["stop"]
    if priority and scan_region_list(hproc, priority, fill, stop, state, [0]):
        return True
    regions = collect_regions(hproc)
    if not regions:
        return False
    if len(regions) < 64:
        return scan_region_list(hproc, regions, fill, stop, state, [0])
    nthreads = min(SCAN_THREADS, len(regions))
    buckets = [[] for _ in range(nthreads)]
    for idx, r in enumerate(regions):
        buckets[idx % nthreads].append(r)
    stats = [[0] for _ in range(nthreads)]
    threads = []
    for b in buckets:
        t = threading.Thread(target=scan_region_list, args=(hproc, b, fill, stop, state, stats[0]), daemon=True)
        t.start()
        threads.append(t)
    for t in threads:
        t.join()
    state["last_scanned_mb"] = sum(s[0] for s in stats) // 1048576
    return bool(state.get("ca_done"))


def _ca_worker(hproc, ca_pem, deadline, priority, state):
    tries = 0
    while time.time() < deadline and not state.get("ca_done"):
        tries += 1
        t0 = time.time()
        if patch_ca_pass(hproc, ca_pem, priority if tries == 1 else [], state):
            log("ca patched after %d tries" % tries)
            return
        if tries <= 2 or tries % 10 == 0:
            log("ca scan pass %d: %.2fs (%d MB) not found yet" % (tries, time.time() - t0, state.get("last_scanned_mb", 0)))
        time.sleep(0.05)
    if not state.get("ca_done"):
        log("ca not patched after %d tries" % tries)


def write_key(path, key):
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(key)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="session key file for wss_auth.py direct unlock")
    ap.add_argument("--timeout", type=float, default=90.0)
    ap.add_argument("--pid", type=int, default=0)
    ap.add_argument("--ca", default=os.path.join(os.environ.get("LOCALAPPDATA", "."), "Potassium", "Crack", "ca.crt"))
    args = ap.parse_args()
    ca_pem = b""
    try:
        ca_pem = open(args.ca, "rb").read()
    except OSError:
        log("ca.crt not found: %s" % args.ca)
    deadline = time.time() + args.timeout
    log("watching pid=%s timeout=%ss (no debugger)" % (args.pid or "auto", int(args.timeout)))
    procs = {}
    key_written = False
    patch = b"\x48\xb8" + struct.pack("<Q", UNLOCK_FNV) + b"\xc3"
    while time.time() < deadline and not key_written:
        pids = [args.pid] if args.pid else find_pids("RobloxPlayerBeta.exe")
        for pid in list(procs):
            if pid not in pids:
                try:
                    k32.CloseHandle(procs[pid]["h"])
                except Exception:
                    pass
                procs.pop(pid, None)
        if not pids:
            time.sleep(0.1)
            continue
        for pid in pids:
            p = procs.get(pid)
            if p is None:
                h = k32.OpenProcess(0x1F0FFF, False, pid)
                if not h:
                    continue
                p = {"h": h, "base": 0, "patched": False, "ca_thread": None,
                     "state": {"ca_done": False, "stop": threading.Event(), "lock": threading.Lock()},
                     "regions": [], "regions_ts": 0.0}
                procs[pid] = p
                log("opened pid %d (no debugger)" % pid)
            h = p["h"]
            base = p["base"]
            if not base:
                base = find_module(h, "Potassium.dll")
                if base:
                    p["base"] = base
                    now = time.time()
                    cur = collect_regions(h)
                    snap = set(p["regions"])
                    priority = [r for r in cur if r not in snap] if p["regions"] else []
                    p["priority"] = priority
                    log("Potassium.dll base=%#x in pid %d (new regions=%d)" % (base, pid, len(priority)))
                else:
                    now = time.time()
                    if now - p["regions_ts"] > 0.25:
                        p["regions"] = collect_regions(h)
                        p["regions_ts"] = now
            if base and not p["patched"]:
                orig = rd(h, base + FNV_RVA, 12)
                ok1 = wr(h, base + FNV_RVA, patch)
                ok2 = wr(h, base + GATE_RVA, struct.pack("<d", GATE_VALUE))
                p["patched"] = bool(ok1 and ok2)
                log("patched fnv=%s gate=%s orig=%s" % (ok1, ok2, orig.hex() if orig else "?"))
            if p["patched"] and ca_pem and p["ca_thread"] is None:
                p["ca_thread"] = threading.Thread(
                    target=_ca_worker,
                    args=(h, ca_pem, deadline, p.get("priority", []), p["state"]),
                    daemon=True)
                p["ca_thread"].start()
            if p["patched"]:
                hdr = rd(h, base + KEY_PTR_RVA, 16)
                if hdr:
                    ptr, size = struct.unpack("<QQ", hdr)
                    if 0 < size <= 64 and ptr > 0x10000:
                        key = rd(h, ptr, 32)
                        if key and any(key):
                            write_key(args.out, key)
                            key_written = True
                            log("session key written (32 bytes, size=%d) from pid %d" % (size, pid))
                            break
        if not key_written:
            time.sleep(0.05)
    for pid, p in list(procs.items()):
        try:
            k32.CloseHandle(p["h"])
        except Exception:
            pass
    log("done key_written=%s" % key_written)
    return 0 if key_written else 1


if __name__ == "__main__":
    sys.exit(main())
