"""Armada Screen Mask - Decky backend.

The mask is drawn by a small native daemon (overlay/overlay.py): gamescope's
final-composition path in game mode, with Wayland layer-shell as the desktop
fallback. It runs from the current session's systemd user manager. This backend owns
the settings file the daemon watches and the autostart switch for that unit, so the
overlay works in game mode (gamescope), desktop mode (KWin) and over games,
without Steam being involved.
"""

import json
import os
import subprocess
import threading

import decky

SETTINGS_FILE = "settings.json"
UNIT_NAME = "armada-screen-mask.service"
UNIT_PATH = os.path.join(os.path.expanduser("~"), ".config", "systemd", "user", UNIT_NAME)
_lock = threading.Lock()

UNIT_TEMPLATE = """[Unit]
Description=Armada screen mask (gamescope final composition / Wayland)
StartLimitIntervalSec=0

[Service]
Type=simple
Environment=XDG_RUNTIME_DIR=%t
Environment="ARMADA_SCREEN_MASK_SETTINGS={settings}"
Environment="ARMADA_SCREEN_MASK_STATUS=%t/armada-screen-mask-status.json"
ExecStart=/usr/bin/python3 {script}
Restart=always
RestartSec=250ms
TimeoutStopSec=2s

[Install]
WantedBy=default.target
"""


def _settings_dir():
    directory = getattr(decky, "DECKY_PLUGIN_SETTINGS_DIR", None)
    if not directory:
        directory = os.path.join(getattr(decky, "DECKY_PLUGIN_DIR", "."), "settings")
    os.makedirs(directory, exist_ok=True)
    return directory


def _load():
    path = os.path.join(_settings_dir(), SETTINGS_FILE)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    # Migrate legacy fixed-pixel settings without guessing which handheld they
    # came from. A zero reference preserves the current appearance; _store()
    # stamps the actual visual surface after the next adjustment.
    if data and "adaptive" not in data:
        data = dict(data)
        data["adaptive"] = True
        data["referenceWidth"] = 0
        data["referenceHeight"] = 0
    return data


def _store(settings):
    # Anchor new adaptive settings to the compositor's visual surface rather
    # than wl_output's native mode (which can be portrait and transformed).
    # This lets the overlay scale correctly across resolution, orientation and
    # aspect-ratio changes.
    if settings.get("adaptive") is not False:
        try:
            reference_width = int(settings.get("referenceWidth") or 0)
            reference_height = int(settings.get("referenceHeight") or 0)
        except (TypeError, ValueError):
            reference_width = reference_height = 0
        if reference_width <= 0 or reference_height <= 0:
            surface = _screen_info().get("surface") or []
            if len(surface) >= 2 and int(surface[0] or 0) > 0 and int(surface[1] or 0) > 0:
                settings = dict(settings)
                settings["referenceWidth"] = int(surface[0])
                settings["referenceHeight"] = int(surface[1])

    path = os.path.join(_settings_dir(), SETTINGS_FILE)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(settings, handle, ensure_ascii=False, indent=2)
    os.chmod(temporary, 0o644)
    os.replace(temporary, path)
    return settings


def _overlay_script():
    plugin_dir = getattr(decky, "DECKY_PLUGIN_DIR", ".")
    return os.path.join(plugin_dir, "overlay", "overlay.py")


def _run(*args):
    environment = os.environ.copy()
    environment.setdefault("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid())
    try:
        return subprocess.run(
            ["systemctl", "--user", *args],
            env=environment,
            capture_output=True, text=True, timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _ensure_unit():
    """Install the unit that runs the overlay daemon, if it is missing."""
    script = _overlay_script()
    settings = os.path.join(_settings_dir(), SETTINGS_FILE)
    if not os.path.exists(script):
        return False
    text = UNIT_TEMPLATE.format(script=script, settings=settings)
    try:
        with open(UNIT_PATH, "r", encoding="utf-8") as handle:
            existing = handle.read()
        if existing == text:
            return True
    except OSError:
        pass

    try:
        os.makedirs(os.path.dirname(UNIT_PATH), exist_ok=True)
        temporary = UNIT_PATH + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(temporary, 0o644)
        os.replace(temporary, UNIT_PATH)
    except OSError as error:
        decky.logger.warning("cannot write %s: %s", UNIT_PATH, error)
        return os.path.exists(UNIT_PATH)
    _run("daemon-reload")
    return True


STATUS_PATH = os.path.join(
    os.environ.get("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid()),
    "armada-screen-mask-status.json",
)


def _screen_info():
    """Screen parameters reported by the overlay daemon (wl_output detection)."""
    try:
        with open(STATUS_PATH) as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return {}
    output = payload.get("output") or {}
    return {
        "socket": payload.get("socket", ""),
        "surface": payload.get("surface", []),
        "output": output,
        "configured": bool(payload.get("configured")),
    }


def _status():
    installed = os.path.exists(UNIT_PATH)
    enabled = _run("is-enabled", UNIT_NAME)
    active = _run("is-active", UNIT_NAME)
    return {
        "installed": installed,
        "enabled": bool(enabled and enabled.stdout.strip() == "enabled"),
        "active": bool(active and active.stdout.strip() == "active"),
        "autostart": bool(enabled and enabled.stdout.strip() in ("enabled", "static")),
        "screen": _screen_info(),
    }


class Plugin:
    async def get_settings(self):
        with _lock:
            return _load()

    async def set_settings(self, settings):
        if not isinstance(settings, dict):
            return False
        with _lock:
            return _store(settings)

    async def get_overlay_status(self):
        return _status()

    async def set_overlay_autostart(self, enabled):
        if not _ensure_unit():
            return {"ok": False, "error": "overlay_script_missing"}
        if enabled:
            _run("enable", UNIT_NAME)
            _run("start", UNIT_NAME)
        else:
            _run("stop", UNIT_NAME)
            _run("disable", UNIT_NAME)
        return {"ok": True, "status": _status()}

    async def restart_overlay(self):
        if not _ensure_unit():
            return {"ok": False, "error": "overlay_script_missing"}
        _run("restart", UNIT_NAME)
        return {"ok": True, "status": _status()}

    async def _main(self):
        try:
            _ensure_unit()
        except Exception as error:  # noqa: BLE001 - never fail plugin load
            decky.logger.warning("ensure unit failed: %s", error)
        decky.logger.info("屏幕遮罩 ready, overlay=%s", _overlay_script())

    async def _unload(self):
        pass
