#!/usr/bin/env python3
"""Roblox FFlags presets for the Potassium crack.

Stdlib only. Finds every Roblox install on the PC (Roblox, Fishstrap,
Bloxstrap, Froststrap, Voidstrap, Hydroxide and any other bootstrapper that
has Versions\\version-*\\ClientSettings) and writes ClientAppSettings.json
there.

Rules:
  * also finds fresh installs: a version folder with RobloxPlayerBeta.exe or
    Madium.version counts even when ClientSettings does not exist yet;
  * keep the user keys that are already in the file (merge, never wipe);
  * save the original file once as ClientAppSettings.json.crack-orig;
  * write the JSON atomically (tmp + os.replace);
  * mark the file with "_CrackPreset": "<id>";
  * preset "default" restores the backup (or deletes the file when it only
    has our keys and there was no backup).
"""
import json
import os
import shutil
import time

PRESET_KEYS = ("fps", "ping", "low", "d3d11", "max", "default")
PRESET_LABELS = {
    "fps": "Max FPS",
    "ping": "Low ping",
    "low": "Low graphics",
    "d3d11": "D3D11",
    "max": "All",
    "default": "Restore",
}
PRESET_HINTS = {
    "fps": "FPS cap flags (Roblox may ignore them; the real cap is in Roblox Settings).",
    "ping": "Network flags (Roblox may ignore them; they never break the game).",
    "low": "Low graphics: LOD, grass, textures and MSAA.",
    "d3d11": "Use the DirectX 11 renderer.",
    "max": "Max FPS + low ping + low graphics + D3D11.",
    "default": "Restore the original ClientAppSettings.json.",
}

_FPS = {
    "DFIntTaskSchedulerTargetFps": 9999,
    "FFlagTaskSchedulerLimitTargetFpsTo2402": False,
    "FFlagGameBasicSettingsFramerateCap5": False,
    "FFlagHandleAltEnterFullscreenManually": False,
}
_PING = {
    "FFlagOptimizeNetwork": True,
    "FFlagOptimizeNetworkTransport": True,
    "FFlagOptimizeServerTickRate": True,
    "DFIntServerTickRate": 60,
    "DFIntServerPhysicsUpdateRate": 60,
    "FIntRakNetResendBufferArrayLength": 128,
    "DFIntRakNetResendRttMultiple": 1,
    "DFIntOptimizePingThreshold": 50,
    "FIntRenderShadowIntensity": 0,
}
_LOW = {
    "DFIntDebugFRMQualityLevelOverride": 1,
    "DFFlagTextureQualityOverrideEnabled": True,
    "DFIntTextureQualityOverride": 1,
    "FIntDebugForceMSAASamples": 0,
    "DFIntCSGLevelOfDetailSwitchingDistance": 50,
    "DFIntCSGLevelOfDetailSwitchingDistanceL12": 50,
    "DFIntCSGLevelOfDetailSwitchingDistanceL23": 50,
    "DFIntCSGLevelOfDetailSwitchingDistanceL34": 50,
    "FIntFRMMaxGrassDistance": 50,
    "FIntFRMMinGrassDistance": 20,
    "FFlagDebugSkyGray": True,
}
_D3D11 = {
    "FFlagDebugGraphicsPreferD3D11": True,
    "FFlagDebugGraphicsPreferVulkan": False,
    "FFlagDebugGraphicsPreferOpenGL": False,
}

PRESETS = {"fps": _FPS, "ping": _PING, "low": _LOW, "d3d11": _D3D11}
PRESETS["max"] = {}
for _part in ("fps", "ping", "low", "d3d11"):
    PRESETS["max"].update(PRESETS[_part])

BOOTSTRAPPERS = ("Roblox", "Fishstrap", "Bloxstrap", "Froststrap", "Voidstrap", "Hydroxide")
SETTINGS_NAME = "ClientAppSettings.json"
BACKUP_SUFFIX = ".crack-orig"
MARK_KEY = "_CrackPreset"


def _local_appdata():
    la = os.environ.get("LOCALAPPDATA")
    if la:
        return la
    return os.path.join(os.path.expanduser("~"), "AppData", "Local")


def _program_dirs():
    out = []
    for var, fallback in (("ProgramFiles", r"C:\Program Files"), ("ProgramFiles(x86)", r"C:\Program Files (x86)")):
        out.append(os.environ.get(var) or fallback)
    return out


VERSION_MARKERS = ("RobloxPlayerBeta.exe", "Madium.version")


def _has_version_marker(folder):
    for name in VERSION_MARKERS:
        if os.path.isfile(os.path.join(folder, name)):
            return True
    return False


def _version_dirs(root):
    out = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return out
    for name in names:
        vdir = os.path.join(root, name)
        if not os.path.isdir(vdir):
            continue
        d = os.path.join(vdir, "ClientSettings")
        if os.path.isdir(d) or _has_version_marker(vdir):
            out.append(d)
    return out


def detect_dirs():
    """Return every ClientSettings folder of every Roblox install.

    A version folder that has RobloxPlayerBeta.exe or Madium.version counts
    even when ClientSettings does not exist yet, so fresh installs work too.
    """
    dirs = []
    seen = set()

    def add(path):
        path = os.path.normpath(path)
        key = path.lower()
        if key in seen:
            return
        if os.path.isdir(path):
            seen.add(key)
            dirs.append(path)
            return
        parent = os.path.dirname(path)
        if os.path.basename(path) == "ClientSettings" and os.path.isdir(parent) and _has_version_marker(parent):
            seen.add(key)
            dirs.append(path)

    la = _local_appdata()
    for boot in BOOTSTRAPPERS:
        base = os.path.join(la, boot)
        add(os.path.join(base, "Modifications", "ClientSettings"))
        for d in _version_dirs(os.path.join(base, "Versions")):
            add(d)
    for pf in _program_dirs():
        for d in _version_dirs(os.path.join(pf, "Roblox", "Versions")):
            add(d)
    try:
        names = sorted(os.listdir(la))
    except OSError:
        names = []
    for name in names:
        vroot = os.path.join(la, name, "Versions")
        if not os.path.isdir(vroot):
            continue
        try:
            subs = sorted(os.listdir(vroot))
        except OSError:
            continue
        for sub in subs:
            if sub.lower().startswith("version-"):
                add(os.path.join(vroot, sub, "ClientSettings"))
    return dirs


def default_state_path(config_dir=None):
    env = os.environ.get("POTASSIUM_FFLAGS_STATE")
    if env:
        return env
    if config_dir:
        return os.path.join(config_dir, "fflags_state.json")
    return os.path.join(_local_appdata(), "Potassium", "Config", "fflags_state.json")


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def write_json_atomic(path, data, indent=2):
    folder = os.path.dirname(path)
    try:
        if folder:
            os.makedirs(folder, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=indent, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def load_state(state_file=None):
    data = read_json(state_file or default_state_path(), {})
    if not isinstance(data, dict):
        data = {}
    preset = str(data.get("preset") or "")
    return {"preset": preset if preset in PRESET_KEYS else "", "updated": float(data.get("updated") or 0)}


def save_state(preset, state_file=None, extra=None):
    data = {"preset": preset, "updated": time.time()}
    if extra:
        data.update(extra)
    write_json_atomic(state_file or default_state_path(), data)
    return data


def _load_settings(path):
    data = read_json(path, None)
    if not isinstance(data, dict):
        return None
    return data


def _apply_one(folder, preset):
    path = os.path.join(folder, SETTINGS_NAME)
    orig = path + BACKUP_SUFFIX
    res = {"dir": folder, "ok": False}
    if preset == "default":
        if not os.path.isdir(folder):
            res.update({"ok": True, "unchanged": True})
            return res
        if os.path.isfile(orig):
            tmp = path + ".tmp"
            shutil.copyfile(orig, tmp)
            os.replace(tmp, path)
            os.remove(orig)
            res.update({"ok": True, "restored": True})
            return res
        cur = _load_settings(path)
        if cur is not None and MARK_KEY in cur:
            os.remove(path)
            try:
                if not os.listdir(folder):
                    os.rmdir(folder)
            except OSError:
                pass
            res.update({"ok": True, "removed": True})
            return res
        res.update({"ok": True, "unchanged": True})
        return res
    if not os.path.isdir(folder):
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            res["error"] = str(e)
            return res
    cur = _load_settings(path)
    if (os.path.isfile(path) and not os.path.isfile(orig)
            and not (isinstance(cur, dict) and MARK_KEY in cur)):
        shutil.copyfile(path, orig)
    new = dict(cur) if isinstance(cur, dict) else {}
    keys = PRESETS[preset]
    for k, v in keys.items():
        new[k] = v
    new[MARK_KEY] = preset
    if not write_json_atomic(path, new):
        res["error"] = "cannot write file"
        return res
    res.update({"ok": True, "keys": len(keys)})
    return res


def apply_preset(preset, config_dir=None, state_file=None, dirs=None):
    """Apply a preset to every Roblox install. Returns a result dict."""
    preset = str(preset or "").strip().lower()
    if preset not in PRESETS and preset != "default":
        return {"ok": False, "error": "unknown preset", "presets": list(PRESET_KEYS)}
    targets = list(dirs) if dirs is not None else detect_dirs()
    results = []
    for folder in targets:
        try:
            results.append(_apply_one(folder, preset))
        except PermissionError:
            results.append({"dir": folder, "ok": False, "skipped": "no permission"})
        except OSError as e:
            results.append({"dir": folder, "ok": False, "error": str(e)})
    good = [r for r in results if r.get("ok")]
    bad = [r for r in results if not r.get("ok")]
    ok = bool(good) if targets else False
    if ok or not targets:
        save_state(preset, state_file=state_file or default_state_path(config_dir), extra={"dirs": len(good)})
    out = {
        "ok": ok,
        "preset": preset,
        "label": PRESET_LABELS.get(preset, preset),
        "count": len(good),
        "total": len(targets),
        "dirs": results,
        "state_file": state_file or default_state_path(config_dir),
    }
    if not targets:
        out["error"] = "no Roblox install found"
    elif not ok:
        out["error"] = "could not write any Roblox settings file"
    if bad and ok:
        out["skipped"] = len(bad)
    return out


def status(config_dir=None, state_file=None):
    st = load_state(state_file or default_state_path(config_dir))
    dirs = detect_dirs()
    return {
        "ok": True,
        "preset": st.get("preset") or "",
        "label": PRESET_LABELS.get(st.get("preset") or "", ""),
        "updated": st.get("updated") or 0,
        "presets": list(PRESET_KEYS),
        "labels": dict(PRESET_LABELS),
        "hints": dict(PRESET_HINTS),
        "dirs": len(dirs),
        "paths": dirs,
    }


def reapply_saved(config_dir=None, state_file=None, dirs=None):
    """Re-apply the saved preset (used by the watcher on start and new versions)."""
    st = load_state(state_file or default_state_path(config_dir))
    preset = st.get("preset") or ""
    if not preset or preset == "default":
        return {"ok": True, "skipped": "no saved preset"}
    return apply_preset(preset, config_dir=config_dir, state_file=state_file, dirs=dirs)
