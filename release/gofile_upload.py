#!/usr/bin/env python3
"""Upload Installer-Potassium.exe and Arreglar-Potassium.exe to Gofile and check md5.

Usage: python gofile_upload.py [FILE ...]
Logs to gofile_potassium.log in the repo folder.
"""
import hashlib
import json
import os
import sys
import time
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DIST = os.path.join(ROOT, "dist")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"
LOG = os.path.join(ROOT, "gofile_potassium.log")


def default_files():
    out = []
    for name in ("Installer-Potassium.exe", "Arreglar-Potassium.exe"):
        p = os.path.join(DIST, name)
        if not os.path.isfile(p):
            dl = os.path.join(os.path.expanduser("~"), "Downloads", name)
            if os.path.isfile(dl):
                p = dl
        out.append(p)
    return out


def log(msg):
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def get_server():
    req = urllib.request.Request("https://api.gofile.io/servers", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        j = json.loads(r.read())
    servers = j.get("data", {}).get("servers", [])
    if not servers:
        raise SystemExit("no servers: %s" % j)
    return servers[0]["name"]


def upload(server, path):
    boundary = "----WebKitFormBoundary" + uuid.uuid4().hex
    with open(path, "rb") as f:
        data = f.read()
    name = os.path.basename(path)
    body = b""
    body += ("--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"%s\"\r\nContent-Type: application/octet-stream\r\n\r\n" % (boundary, name)).encode()
    body += data
    body += ("\r\n--%s--\r\n" % boundary).encode()
    req = urllib.request.Request("https://%s.gofile.io/contents/uploadfile" % server, data=body, method="POST",
                                 headers={"User-Agent": UA, "Content-Type": "multipart/form-data; boundary=%s" % boundary})
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(r.read())


def main(argv=None):
    files = list(argv) if argv else default_files()
    summary = []
    for path in files:
        if not os.path.isfile(path):
            log("missing " + path)
            summary.append({"file": os.path.basename(path), "ok": False, "error": "missing"})
            continue
        local_md5 = md5(path)
        log("file " + os.path.basename(path) + " " + str(os.path.getsize(path)) + " md5 " + local_md5)
        for attempt in range(3):
            try:
                srv = get_server()
                log("attempt %d server %s" % (attempt, srv))
                res = upload(srv, path)
                log("result " + json.dumps(res)[:800])
                data = res.get("data", {})
                remote_md5 = (data.get("md5") or "").lower()
                ok = remote_md5 == local_md5
                log("md5 check: local %s remote %s -> %s" % (local_md5, remote_md5, "OK" if ok else "MISMATCH"))
                summary.append({"file": os.path.basename(path), "md5": local_md5, "remote_md5": remote_md5, "ok": ok,
                                "link": data.get("downloadPage") or data.get("parentFolderCode") or "", "raw": data})
                break
            except Exception as e:
                log("attempt %d error %r" % (attempt, e))
                time.sleep(5)
    log("SUMMARY " + json.dumps(summary))
    log("DONE")
    return 0 if summary and all(x.get("ok") for x in summary) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
