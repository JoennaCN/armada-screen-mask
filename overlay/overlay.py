"""armada-screen-mask overlay daemon.

A tiny Wayland client that puts one fullscreen `zwlr_layer_shell_v1` surface on
the overlay layer, fills it with the black bezel mask (independent edge widths,
independent top/bottom corner radii) and leaves the interior transparent.

Design notes:
  * stdlib only - Fedora 44's libwayland-client no longer exports the generated
    request wrappers, so requests are marshalled with wl_proxy_marshal_flags.
  * the surface takes no input (empty input region, no keyboard interactivity)
    and no exclusive zone, so it never steals touches, clicks or controller
    input and never resizes anything.
  * event driven: it blocks on the compositor socket and only wakes up to
    redraw when the settings file changes. Idle CPU is zero.
  * buffers are recycled through wl_buffer.release, so a slider drag does not
    leak shared memory.
"""

import ctypes
import hashlib
import json
import math
import os
import re
import select
import signal
import subprocess
import sys
import time

import tilt

SETTINGS_PATH = os.environ.get(
    "ARMADA_SCREEN_MASK_SETTINGS",
    os.path.join(
        os.path.expanduser("~"), "homebrew", "settings", "armada-screen-mask", "settings.json"
    ),
)
POLL_SECONDS = 0.2
STATUS_PATH = os.environ.get(
    "ARMADA_SCREEN_MASK_STATUS",
    os.path.join(
        os.environ.get("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid()),
        "armada-screen-mask-status.json",
    ),
)
DEFAULT_CONFIG = {
    "tiltMilliDegrees": 0,
    "individualTilt": False,
    "edgeTilts": None,
    "enabled": True,
    "adaptive": True,
    "referenceWidth": 0,
    "referenceHeight": 0,
    "guides": False,
    "guideInsets": None,
    "top": 0,
    "right": 0,
    "bottom": 0,
    "left": 0,
    "radiusTopLeft": 0,
    "radiusTopRight": 0,
    "radiusBottomLeft": 0,
    "radiusBottomRight": 0,
}
SURFACE_VERSION = 4
# zwlr_layer_shell_v1 layer 3 is the protocol's highest global layer. Keep it
# fixed so a stale environment variable can never place the mask below games.
LAYER_OVERLAY = 3

try:
    wl = ctypes.CDLL("libwayland-client.so.0")
except OSError:  # importable on non-Linux hosts for the renderer unit tests
    wl = None
libc = ctypes.CDLL(None)


class WlInterface(ctypes.Structure):
    pass


class WlMessage(ctypes.Structure):
    pass


WlMessage._fields_ = [
    ("name", ctypes.c_char_p),
    ("signature", ctypes.c_char_p),
    ("types", ctypes.POINTER(ctypes.POINTER(WlInterface))),
]
WlInterface._fields_ = [
    ("name", ctypes.c_char_p),
    ("version", ctypes.c_int),
    ("method_count", ctypes.c_int),
    ("methods", ctypes.POINTER(WlMessage)),
    ("event_count", ctypes.c_int),
    ("events", ctypes.POINTER(WlMessage)),
]


def messages(specs):
    array = (WlMessage * max(1, len(specs)))()
    for index, (name, signature) in enumerate(specs):
        array[index] = WlMessage(name.encode(), signature.encode(), None)
    return array


LAYER_SHELL = WlInterface(
    b"zwlr_layer_shell_v1", 4, 2,
    messages([("get_layer_surface", "no?ous"), ("destroy", "")]),
    0, messages([]),
)
LAYER_SURFACE = WlInterface(
    b"zwlr_layer_surface_v1", 4, 8,
    messages([
        ("set_size", "uu"), ("set_anchor", "u"), ("set_exclusive_zone", "i"),
        ("set_margin", "iiii"), ("set_keyboard_interactivity", "u"),
        ("get_popup", "o"), ("ack_configure", "u"), ("destroy", ""),
    ]),
    2, messages([("configure", "uuu"), ("closed", "")]),
)

if wl is not None:
    wl.wl_display_connect.restype = ctypes.c_void_p
    wl.wl_display_connect.argtypes = [ctypes.c_char_p]
    wl.wl_display_disconnect.restype = None
    wl.wl_display_disconnect.argtypes = [ctypes.c_void_p]
    wl.wl_display_roundtrip.restype = ctypes.c_int
    wl.wl_display_roundtrip.argtypes = [ctypes.c_void_p]
    wl.wl_display_dispatch_pending.restype = ctypes.c_int
    wl.wl_display_dispatch_pending.argtypes = [ctypes.c_void_p]
    wl.wl_display_prepare_read.restype = ctypes.c_int
    wl.wl_display_prepare_read.argtypes = [ctypes.c_void_p]
    wl.wl_display_read_events.restype = ctypes.c_int
    wl.wl_display_read_events.argtypes = [ctypes.c_void_p]
    wl.wl_display_cancel_read.restype = None
    wl.wl_display_cancel_read.argtypes = [ctypes.c_void_p]
    wl.wl_display_flush.restype = ctypes.c_int
    wl.wl_display_flush.argtypes = [ctypes.c_void_p]
    wl.wl_display_get_error.restype = ctypes.c_int
    wl.wl_display_get_error.argtypes = [ctypes.c_void_p]
    wl.wl_display_dispatch.restype = ctypes.c_int
    wl.wl_display_dispatch.argtypes = [ctypes.c_void_p]
    wl.wl_display_get_fd.restype = ctypes.c_int
    wl.wl_display_get_fd.argtypes = [ctypes.c_void_p]
    wl.wl_proxy_add_listener.restype = ctypes.c_int
    wl.wl_proxy_add_listener.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    wl.wl_proxy_marshal_flags.restype = ctypes.c_void_p
    wl.wl_proxy_marshal_flags.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(WlInterface), ctypes.c_uint32, ctypes.c_uint32,
    ]
    wl.wl_proxy_destroy.restype = None
    wl.wl_proxy_destroy.argtypes = [ctypes.c_void_p]


libc.mmap.restype = ctypes.c_void_p
libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
libc.munmap.restype = ctypes.c_int
libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]


def iface(name):
    return ctypes.cast(ctypes.addressof(WlInterface.in_dll(wl, name)), ctypes.POINTER(WlInterface))


def marshal(proxy, opcode, interface=None, version=SURFACE_VERSION, *args):
    return wl.wl_proxy_marshal_flags(
        ctypes.c_void_p(proxy), ctypes.c_uint32(opcode),
        interface, ctypes.c_uint32(version), ctypes.c_uint32(0), *args,
    )


def log(message):
    sys.stderr.write("armada-screen-mask: " + message + "\n")
    sys.stderr.flush()


def read_config():
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return dict(DEFAULT_CONFIG)
    if not isinstance(raw, dict):
        return dict(DEFAULT_CONFIG)

    def size(name, fallback=0, maximum=4096):
        value = raw.get(name, fallback)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
            return 0
        return max(0, min(maximum, int(value)))

    # Older builds stored one radius for the top pair and one for the bottom
    # pair; keep honouring that so existing settings survive the upgrade.
    legacy_top = raw.get("topRadius", 0)
    legacy_bottom = raw.get("bottomRadius", 0)
    # Legacy builds stored fixed pixels and ran on more than one handheld.
    # A zero reference means "this current visual surface", preserving an
    # in-place upgrade exactly. The backend records that surface on next save.
    return {
        "individualTilt": raw.get("individualTilt") is True,
        "edgeTilts": ({side: tilt.ticks(raw["edgeTilts"].get(side)) for side in tilt.SIDES}
                      if isinstance(raw.get("edgeTilts"), dict) else None),
        "tiltMilliDegrees": tilt.ticks(raw.get("tiltMilliDegrees", 0)),
        "enabled": raw.get("enabled", True) is not False,
        "adaptive": raw.get("adaptive", True) is not False,
        "referenceWidth": size("referenceWidth", 0, 16384),
        "referenceHeight": size("referenceHeight", 0, 16384),
        "guides": raw.get("guides", False) is True,
        "guideInsets": dict(zip(tilt.SIDES, tilt.guide_insets(raw))),
        "top": size("top"),
        "right": size("right"),
        "bottom": size("bottom"),
        "left": size("left"),
        "radiusTopLeft": size("radiusTopLeft", legacy_top),
        "radiusTopRight": size("radiusTopRight", legacy_top),
        "radiusBottomLeft": size("radiusBottomLeft", legacy_bottom),
        "radiusBottomRight": size("radiusBottomRight", legacy_bottom),
    }


def resolve_geometry(width, height, config):
    """Resolve saved geometry for the current visual Wayland surface.

    Horizontal and vertical edges scale independently so the inset preserves
    its proportions on any aspect ratio. Corner radii use the smaller axis
    scale so circles remain circles rather than becoming ellipses.
    """
    resolved = dict(config)
    if not config.get("adaptive", True):
        return resolved

    reference_width = config.get("referenceWidth", 0) or width
    reference_height = config.get("referenceHeight", 0) or height
    if reference_width <= 0 or reference_height <= 0:
        return resolved

    scale_x = width / reference_width
    scale_y = height / reference_height
    radius_scale = min(scale_x, scale_y)
    for key in ("left", "right"):
        resolved[key] = max(0, int(round(config[key] * scale_x)))
    for key in ("top", "bottom"):
        resolved[key] = max(0, int(round(config[key] * scale_y)))
    for key in (
        "radiusTopLeft", "radiusTopRight", "radiusBottomLeft", "radiusBottomRight",
    ):
        resolved[key] = max(0, int(round(config[key] * radius_scale)))
    return resolved


def config_is_empty(config):
    return not any(tilt.angles(config)) and not any(
        config[key]
        for key in (
            "top", "right", "bottom", "left",
            "radiusTopLeft", "radiusTopRight", "radiusBottomLeft", "radiusBottomRight",
        )
    )


def visible_geometry(config):
    # Turning off the mask exposes the whole screen, including any saved insets.
    # A separately enabled guide follows that visible opening.
    if config.get("enabled", True) is False and config.get("guides"):
        return dict(DEFAULT_CONFIG, guides=True, guideInsets=config.get("guideInsets"))
    return config


def generate_reshade_shader(config):
    """Generate a gamescope-native final-composition mask.

    BUFFER_WIDTH/HEIGHT are supplied by gamescope, so the same shader follows
    output resolution changes. Saved pixels are scaled from their reference
    dimensions exactly like the Wayland renderer.
    """
    config = visible_geometry({**DEFAULT_CONFIG, **config})
    adaptive = config.get("adaptive", True) is not False
    reference_width = int(config.get("referenceWidth") or 0)
    reference_height = int(config.get("referenceHeight") or 0)

    def number(name):
        value = config.get(name, 0)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return 0.0
        return float(max(0, min(4096, value)))

    scale_x = "(BUFFER_WIDTH / %.1f)" % reference_width if adaptive and reference_width > 0 else "1.0"
    scale_y = "(BUFFER_HEIGHT / %.1f)" % reference_height if adaptive and reference_height > 0 else "1.0"
    radius_scale = "min(SCALE_X, SCALE_Y)"
    enabled = "true" if config.get("enabled", True) is not False else "false"
    values = {name: number(name) for name in (
        "top", "right", "bottom", "left", "radiusTopLeft", "radiusTopRight",
        "radiusBottomLeft", "radiusBottomRight",
    )}
    if config.get("guides") or any(tilt.angles(config)):
        geometry = tilt.shader_body(config)
    else:
        geometry = f"""    float limit = max(0.0, min(innerWidth * 0.5, innerHeight * 0.5));
    float rTL = min({values['radiusTopLeft']:.6f} * radiusScale, limit);
    float rTR = min({values['radiusTopRight']:.6f} * radiusScale, limit);
    float rBL = min({values['radiusBottomLeft']:.6f} * radiusScale, limit);
    float rBR = min({values['radiusBottomRight']:.6f} * radiusScale, limit);
    float x = pos.x;
    float y = pos.y;
    float mask = 0.0;

    if (innerWidth <= 0.0 || innerHeight <= 0.0)
    {{
        mask = 1.0;
    }}
    else if (y < top || y >= height - bottom)
    {{
        mask = 1.0;
    }}
    else
    {{
        float offsetLeft = 0.0;
        float offsetRight = 0.0;
        if (rTL > 0.0 && y < top + rTL)
        {{
            float dy = top + rTL - y;
            offsetLeft = rTL - sqrt(max(0.0, rTL * rTL - dy * dy));
        }}
        if (rTR > 0.0 && y < top + rTR)
        {{
            float dy = top + rTR - y;
            offsetRight = rTR - sqrt(max(0.0, rTR * rTR - dy * dy));
        }}
        if (rBL > 0.0 && y >= height - bottom - rBL)
        {{
            float dy = y - (height - bottom - rBL);
            offsetLeft = max(offsetLeft, rBL - sqrt(max(0.0, rBL * rBL - dy * dy)));
        }}
        if (rBR > 0.0 && y >= height - bottom - rBR)
        {{
            float dy = y - (height - bottom - rBR);
            offsetRight = max(offsetRight, rBR - sqrt(max(0.0, rBR * rBR - dy * dy)));
        }}
        float xLeft = left + offsetLeft;
        float xRight = width - right - offsetRight;
        mask = max(1.0 - smoothstep(xLeft - 0.5, xLeft + 0.5, x),
                   smoothstep(xRight - 0.5, xRight + 0.5, x));
    }}
    color.rgb *= (1.0 - saturate(mask));"""
    return f"""// Generated by Armada Screen Mask. Do not edit.
#define SCALE_X {scale_x}
#define SCALE_Y {scale_y}

void PostProcessVS(in uint id : SV_VertexID, out float4 position : SV_Position, out float2 texcoord : TEXCOORD)
{{
    texcoord.x = (id == 2) ? 2.0 : 0.0;
    texcoord.y = (id == 1) ? 2.0 : 0.0;
    position = float4(texcoord * float2(2.0, -2.0) + float2(-1.0, 1.0), 0.0, 1.0);
}}

texture texColorBuffer : COLOR;
sampler colorSamplerLinear {{ Texture = texColorBuffer; }};

// Older gamescope builds cannot allocate an empty uniform buffer.
uniform float ArmadaScreenMaskKeepalive = 1.0;

void ArmadaScreenMaskPS(in float4 pos : SV_Position, in float2 texcoord : TEXCOORD, out float4 color : SV_Target)
{{
    color = tex2Dlod(colorSamplerLinear, float4(texcoord, 0.0, 0.0));
    if (!{enabled}) return;

    float width = BUFFER_WIDTH;
    float height = BUFFER_HEIGHT;
    float top = min({values['top']:.6f} * SCALE_Y, height);
    float right = min({values['right']:.6f} * SCALE_X, width);
    float bottom = min({values['bottom']:.6f} * SCALE_Y, height);
    float left = min({values['left']:.6f} * SCALE_X, width);
    float radiusScale = {radius_scale};
    float innerWidth = width - left - right;
    float innerHeight = height - top - bottom;
{geometry}
}}

technique ArmadaScreenMask
{{
    pass
    {{
        VertexShader = PostProcessVS;
        PixelShader = ArmadaScreenMaskPS;
    }}
}}
"""


class GamescopeOverlay:
    """Apply the mask after gamescope's final composition via ReShade."""

    PREFIX = "ArmadaScreenMask-"

    def __init__(self, display=":0"):
        self.display = display
        self.shader_dir = os.path.join(
            os.path.expanduser("~"), ".local", "share", "gamescope", "reshade", "Shaders"
        )
        self.current_effect = ""
        self.closed = False
        self.width = 0
        self.height = 0

    def _command(self, *args):
        environment = os.environ.copy()
        environment["DISPLAY"] = self.display
        return subprocess.run(args, env=environment, capture_output=True, text=True, timeout=5)

    def available(self):
        try:
            result = self._command("xprop", "-root", "GAMESCOPE_RESHADE_EFFECT")
        except (OSError, subprocess.SubprocessError):
            return False
        return result.returncode == 0 and "GAMESCOPE_RESHADE_EFFECT" in result.stdout

    def screen_size(self):
        try:
            result = self._command("xrandr", "--current")
            match = re.search(r"current\s+(\d+)\s+x\s+(\d+)", result.stdout)
            if match:
                self.width, self.height = map(int, match.groups())
        except (OSError, subprocess.SubprocessError):
            pass
        return self.width, self.height

    def _set_string(self, name, value):
        self._command("xprop", "-root", "-f", name, "8s", "-set", name, value)

    def _set_cardinal(self, name, value):
        self._command("xprop", "-root", "-f", name, "32c", "-set", name, str(int(value)))

    def write_status(self, configured=True):
        self.screen_size()
        payload = {
            "socket": "gamescope-final-composition",
            "backend": "gamescope-reshade",
            "surface": [self.width, self.height],
            "output": {"width": self.width, "height": self.height, "scale": 1, "transform": 0},
            "configured": configured,
        }
        try:
            os.makedirs(os.path.dirname(STATUS_PATH), exist_ok=True)
            temporary = STATUS_PATH + ".tmp"
            with open(temporary, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
            os.replace(temporary, STATUS_PATH)
        except OSError:
            pass

    def clear(self):
        # This daemon owns the effect while it is active. Clearing both values
        # restores direct scanout and removes the extra composition cost.
        self._set_string("GAMESCOPE_RESHADE_EFFECT", "")
        self._set_cardinal("GAMESCOPE_COMPOSITE_FORCE", 0)
        self.current_effect = ""

    def apply(self, config):
        self.screen_size()
        if self.width <= 0 or self.height <= 0:
            return
        config = visible_geometry(config)
        if config.get("enabled", True) is False or (config_is_empty(config) and not config.get("guides")):
            self.clear()
            self.write_status(True)
            return

        shader = generate_reshade_shader(config)
        digest = hashlib.sha256(shader.encode()).hexdigest()[:16]
        effect = self.PREFIX + digest + ".fx"
        os.makedirs(self.shader_dir, exist_ok=True)
        path = os.path.join(self.shader_dir, effect)
        temporary = path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            handle.write(shader)
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)

        self._set_cardinal("GAMESCOPE_RESHADE_TECHNIQUE_IDX", 0)
        self._set_string("GAMESCOPE_RESHADE_EFFECT", effect)
        self._set_cardinal("GAMESCOPE_COMPOSITE_FORCE", 1)
        self.current_effect = effect
        self.write_status(True)
        for name in os.listdir(self.shader_dir):
            if name.startswith(self.PREFIX) and name.endswith(".fx") and name != effect:
                try:
                    os.unlink(os.path.join(self.shader_dir, name))
                except OSError:
                    pass

    def run(self):
        last_signature = object()
        try:
            while not self.closed:
                try:
                    stat = os.stat(SETTINGS_PATH)
                    signature = (stat.st_mtime_ns, stat.st_size)
                except OSError:
                    signature = None
                if signature != last_signature:
                    last_signature = signature
                    self.apply(read_config())
                time.sleep(POLL_SECONDS)
        finally:
            self.clear()
        return 0


def render(width, height, config):
    """Rasterise the mask into an ARGB8888 buffer (little endian).

    Every corner carries its own radius, so a corner is rounded exactly when
    that corner's radius is non-zero - no other corner is affected.
    """
    stride = width * 4
    if width <= 0 or height <= 0:
        return bytearray(), 0

    config = resolve_geometry(width, height, visible_geometry(config))
    # Reference guides remain useful before any mask width is configured.
    if not config["enabled"] or (config_is_empty(config) and not config.get("guides")):
        return bytearray(stride * height), stride

    top = min(config["top"], height)
    bottom = min(config["bottom"], height)
    left = min(config["left"], width)
    right = min(config["right"], width)

    inner_width = width - left - right
    inner_height = height - top - bottom
    if inner_width <= 0 or inner_height <= 0:
        return bytearray(b"\x00\x00\x00\xff" * (width * height)), stride

    if config.get("guides") or any(tilt.angles(config)):
        return tilt.render(width, height, left, top, inner_width, inner_height, config)

    limit = min(inner_width / 2, inner_height / 2)
    r_tl = min(config["radiusTopLeft"], limit)
    r_tr = min(config["radiusTopRight"], limit)
    r_bl = min(config["radiusBottomLeft"], limit)
    r_br = min(config["radiusBottomRight"], limit)

    # Every corner rounds on its own: the arc centre is offset by the two
    # adjacent edge widths, so the rounded head follows the margins even when
    # the neighbouring edge has no mask at all.
    round_tl = r_tl > 0
    round_tr = r_tr > 0
    round_bl = r_bl > 0
    round_br = r_br > 0

    black_row = b"\x00\x00\x00\xff" * width
    buffer = bytearray(stride * height)

    for y in range(height):
        start = y * stride
        if y < top or y >= height - bottom:
            buffer[start:start + stride] = black_row
            continue

        offset_left = 0.0
        offset_right = 0.0
        if round_tl and y < top + r_tl:
            dy = top + r_tl - y
            offset_left = r_tl - math.sqrt(max(0.0, r_tl * r_tl - dy * dy))
        if round_tr and y < top + r_tr:
            dy = top + r_tr - y
            offset_right = r_tr - math.sqrt(max(0.0, r_tr * r_tr - dy * dy))
        if round_bl and y >= height - bottom - r_bl:
            dy = y - (height - bottom - r_bl)
            offset_left = max(offset_left, r_bl - math.sqrt(max(0.0, r_bl * r_bl - dy * dy)))
        if round_br and y >= height - bottom - r_br:
            dy = y - (height - bottom - r_br)
            offset_right = max(offset_right, r_br - math.sqrt(max(0.0, r_br * r_br - dy * dy)))

        x_left = left + offset_left
        x_right = width - right - offset_right
        if x_right <= x_left:
            buffer[start:start + stride] = black_row
            continue

        row = bytearray(black_row)
        first_hole = max(0, math.ceil(x_left))
        last_hole = min(width - 1, math.ceil(x_right) - 1)
        if last_hole >= first_hole:
            hole_start = first_hole * 4
            hole_end = (last_hole + 1) * 4
            row[hole_start:hole_end] = b"\x00" * (hole_end - hole_start)

        # Anti-alias the two vertical boundaries.
        left_pixel = math.floor(x_left)
        left_fraction = x_left - left_pixel
        if 0.0 < left_fraction < 1.0 and 0 <= left_pixel < width:
            alpha = int(round(left_fraction * 255))
            row[left_pixel * 4:left_pixel * 4 + 4] = bytes((0, 0, 0, alpha))
        right_pixel = math.floor(x_right)
        right_fraction = x_right - right_pixel
        if 0.0 < right_fraction < 1.0 and 0 <= right_pixel < width:
            alpha = int(round(right_fraction * 255))
            row[right_pixel * 4:right_pixel * 4 + 4] = bytes((0, 0, 0, alpha))

        buffer[start:start + stride] = row

    return buffer, stride


GLOBAL_LISTENER = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32
)
# wl_output has four events with different signatures; each needs its own
# ctypes type, otherwise the missing arguments of the shorter events get read as
# pointers and crash inside strlen.
# make/model are passed as raw pointers: converting them to bytes makes ctypes
# call strlen on them, which crashed on this compositor.
OUTPUT_GEOMETRY_LISTENER = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
)
OUTPUT_MODE_LISTENER = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_int, ctypes.c_int,
)
OUTPUT_DONE_LISTENER = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)
OUTPUT_SCALE_LISTENER = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int)

LAYER_LISTENER = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32
)
BUFFER_LISTENER = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)


class Overlay:
    def __init__(self, socket_name):
        self.socket_name = socket_name
        self.display = None
        self.compositor = None
        self.shm = None
        self.layer_shell = None
        self.surface = None
        self.layer_surface = None
        self.width = 0
        self.height = 0
        self.closed = False
        self.configured = False
        self.current = None
        self.busy = False
        self.pending = False
        self.frames = {}
        self.output = {"width": 0, "height": 0, "refresh": 0, "scale": 1, "transform": 0}

    # --- protocol -----------------------------------------------------------
    def connect(self):
        self.display = wl.wl_display_connect(self.socket_name.encode())
        if not self.display:
            raise RuntimeError("connect failed")
        registry = marshal(self.display, 1, iface("wl_registry_interface"), 1, None)
        self._registry_callbacks = (GLOBAL_LISTENER * 2)(
            GLOBAL_LISTENER(self._global), GLOBAL_LISTENER(self._global_remove)
        )
        wl.wl_proxy_add_listener(
            ctypes.c_void_p(registry), ctypes.cast(self._registry_callbacks, ctypes.c_void_p), None
        )
        wl.wl_display_roundtrip(ctypes.c_void_p(self.display))
        if not (self.compositor and self.shm and self.layer_shell):
            raise RuntimeError("compositor lacks wl_shm or zwlr_layer_shell_v1")

    def _global(self, data, registry, name, interface, version):
        if not interface:
            return
        protocol = interface.decode()
        if protocol == "wl_compositor":
            bound = min(version, SURFACE_VERSION)
            self.compositor = marshal(registry, 0, iface("wl_compositor_interface"), bound,
                                      ctypes.c_uint32(name), b"wl_compositor", ctypes.c_uint32(bound), None)
        elif protocol == "wl_shm":
            self.shm = marshal(registry, 0, iface("wl_shm_interface"), 1,
                               ctypes.c_uint32(name), b"wl_shm", ctypes.c_uint32(1), None)
        elif protocol == "wl_output":
            bound = min(version, 2)
            self.output_proxy = marshal(
                registry, 0, iface("wl_output_interface"), bound,
                ctypes.c_uint32(name), b"wl_output", ctypes.c_uint32(bound), None,
            )
            self._output_callbacks = (
                OUTPUT_GEOMETRY_LISTENER(self._output_geometry),
                OUTPUT_MODE_LISTENER(self._output_mode),
                OUTPUT_DONE_LISTENER(self._output_done),
                OUTPUT_SCALE_LISTENER(self._output_scale),
            )
            # libwayland wants a plain array of function pointers and keeps only
            # the pointer, so the array must stay referenced for the proxy's life.
            self._output_pointers = (ctypes.c_void_p * 4)(
                *(ctypes.cast(callback, ctypes.c_void_p) for callback in self._output_callbacks)
            )
            wl.wl_proxy_add_listener(
                ctypes.c_void_p(self.output_proxy),
                ctypes.cast(self._output_pointers, ctypes.c_void_p), None,
            )
        elif protocol == "zwlr_layer_shell_v1":
            bound = min(version, 4)
            self.layer_shell = marshal(registry, 0, ctypes.pointer(LAYER_SHELL), bound,
                                       ctypes.c_uint32(name), b"zwlr_layer_shell_v1",
                                       ctypes.c_uint32(bound), None)

    def _global_remove(self, data, registry, name):
        pass

    def _output_geometry(self, data, output, x, y, phys_w, phys_h, subpixel,
                         make, model, transform):
        self.output["transform"] = int(transform or 0)
        self.output["physical_mm"] = [int(phys_w or 0), int(phys_h or 0)]

    def _output_mode(self, data, output, flags, width, height, refresh):
        if int(flags) & 0x1:  # WL_OUTPUT_MODE_CURRENT
            self.output["width"] = int(width)
            self.output["height"] = int(height)
            self.output["refresh"] = int(refresh)

    def _output_done(self, data, output):
        self.write_status()

    def _output_scale(self, data, output, factor):
        self.output["scale"] = int(factor or 1)

    def write_status(self):
        """Publish what we detected so the plugin panel can show it."""
        payload = {
            "socket": self.socket_name,
            "surface": [self.width, self.height],
            "output": self.output,
            "configured": self.configured,
        }
        try:
            directory = os.path.dirname(STATUS_PATH)
            if directory:
                os.makedirs(directory, exist_ok=True)
            temporary = STATUS_PATH + ".tmp"
            with open(temporary, "w") as handle:
                json.dump(payload, handle)
            os.replace(temporary, STATUS_PATH)
        except OSError:
            pass

    def create_surface(self):
        self.surface = marshal(self.compositor, 0, iface("wl_surface_interface"), SURFACE_VERSION, None)
        log("surface created")
        region = marshal(self.compositor, 1, iface("wl_region_interface"), 1, None)
        log(f"region created: {hex(region or 0)}")
        marshal(self.surface, 5, None, SURFACE_VERSION, ctypes.c_void_p(region))
        log("input region set")
        wl.wl_proxy_destroy(ctypes.c_void_p(region))
        log("region destroyed")

        self.layer_surface = marshal(
            self.layer_shell, 0, ctypes.pointer(LAYER_SURFACE), 4,
            None, ctypes.c_void_p(self.surface), None, ctypes.c_uint32(LAYER_OVERLAY), b"armada-screen-mask",
        )
        log(f"layer surface created: {hex(self.layer_surface or 0)}")
        self._layer_callbacks = (LAYER_LISTENER * 2)(
            LAYER_LISTENER(self._configure), LAYER_LISTENER(self._closed)
        )
        wl.wl_proxy_add_listener(
            ctypes.c_void_p(self.layer_surface), ctypes.cast(self._layer_callbacks, ctypes.c_void_p), None
        )
        marshal(self.layer_surface, 0, None, 4, ctypes.c_uint32(0), ctypes.c_uint32(0))   # set_size
        marshal(self.layer_surface, 1, None, 4, ctypes.c_uint32(15))                     # anchor all
        marshal(self.layer_surface, 2, None, 4, ctypes.c_int32(-1))                      # exclusive zone
        marshal(self.layer_surface, 4, None, 4, ctypes.c_uint32(0))                      # keyboard none
        marshal(self.surface, 6, None, SURFACE_VERSION)                                  # commit
        wl.wl_display_flush(ctypes.c_void_p(self.display))

    def _configure(self, data, layer_surface, serial, width, height):
        self.width = width or self.width
        self.height = height or self.height
        if self.width <= 0 or self.height <= 0:
            return
        self.configured = True
        marshal(self.layer_surface, 6, None, 4, ctypes.c_uint32(serial))
        log("surface configured %dx%d (output %sx%s transform=%s scale=%s)" % (
            self.width, self.height,
            self.output.get("width"), self.output.get("height"),
            self.output.get("transform"), self.output.get("scale")))
        self.write_status()
        self.redraw(force=True)

    def _closed(self, data, layer_surface, *rest):
        self.closed = True

    def _release(self, data, buffer):
        key = int(buffer or 0)
        frame = self.frames.pop(key, None)
        if frame is None:
            return
        libc.munmap(frame["address"], frame["size"])
        if key == self.current:
            self.busy = False
            self.current = None
            if self.pending:
                self.redraw(force=True)
        else:
            wl.wl_proxy_destroy(ctypes.c_void_p(key))

    # --- drawing ------------------------------------------------------------
    def redraw(self, force=False):
        if not self.configured:
            return
        if self.busy:
            self.pending = True
            if not force:
                return
        self.pending = False

        config = read_config()
        data, stride = render(self.width, self.height, config)
        size = len(data)
        if size == 0:
            return

        fd = os.memfd_create("armada-screen-mask", os.MFD_CLOEXEC)
        os.ftruncate(fd, size)
        address = libc.mmap(None, size, 0x1 | 0x2, 0x1, fd, 0)
        if not address or address == ctypes.c_void_p(-1).value:
            os.close(fd)
            log("mmap failed")
            return
        ctypes.memmove(address, bytes(data), size)

        pool = marshal(self.shm, 0, iface("wl_shm_pool_interface"), 1,
                       None, ctypes.c_int(fd), ctypes.c_int(size))
        buffer = marshal(pool, 0, iface("wl_buffer_interface"), 1,
                         None, ctypes.c_int(0), ctypes.c_int(self.width), ctypes.c_int(self.height),
                         ctypes.c_int(stride), ctypes.c_uint32(0))
        wl.wl_proxy_destroy(ctypes.c_void_p(pool))
        os.close(fd)

        callbacks = (BUFFER_LISTENER * 1)(BUFFER_LISTENER(self._release))
        self.frames[int(buffer)] = {"address": address, "size": size, "callbacks": callbacks}
        wl.wl_proxy_add_listener(ctypes.c_void_p(buffer), ctypes.cast(callbacks, ctypes.c_void_p), None)

        log(f"frame {self.width}x{self.height} stride={stride} bytes={size}")
        self.current = int(buffer)
        self.busy = True
        marshal(self.surface, 1, None, SURFACE_VERSION, ctypes.c_void_p(buffer),
                ctypes.c_int(0), ctypes.c_int(0))
        marshal(self.surface, 2, None, SURFACE_VERSION, ctypes.c_int(0), ctypes.c_int(0),
                ctypes.c_int(self.width), ctypes.c_int(self.height))
        marshal(self.surface, 9, None, SURFACE_VERSION, ctypes.c_int(0), ctypes.c_int(0),
                ctypes.c_int(self.width), ctypes.c_int(self.height))
        marshal(self.surface, 6, None, SURFACE_VERSION)
        wl.wl_display_flush(ctypes.c_void_p(self.display))

    # --- loop ---------------------------------------------------------------
    def run(self):
        fd = wl.wl_display_get_fd(ctypes.c_void_p(self.display))
        last_signature = None
        while not self.closed:
            ready, _, _ = select.select([fd], [], [], POLL_SECONDS)
            if ready:
                if wl.wl_display_dispatch(ctypes.c_void_p(self.display)) < 0:
                    log(f"dispatch failed errno={wl.wl_display_get_error(ctypes.c_void_p(self.display))}")
                    return 1
            try:
                stat = os.stat(SETTINGS_PATH)
                signature = (stat.st_mtime_ns, stat.st_size)
            except OSError:
                signature = None
            if signature != last_signature:
                last_signature = signature
                if self.configured:
                    self.redraw(force=True)
        return 0


def find_sockets():
    runtime = os.environ.get("XDG_RUNTIME_DIR", "/run/user/1000")
    try:
        names = os.listdir(runtime)
    except OSError:
        return []
    candidates = []
    for name in names:
        if name.endswith(".lock") or "-ei" in name or name.endswith("-stats") or name == "gamescope-primary":
            continue
        if not (name.startswith("gamescope-") or name.startswith("wayland-")):
            continue
        try:
            mtime = os.stat(os.path.join(runtime, name)).st_mtime
        except OSError:
            mtime = 0
        candidates.append((mtime, name))
    # The most recently created socket belongs to the compositor that is
    # actually running right now (Plasma uses wayland-N, gamescope gamescope-0).
    candidates.sort(reverse=True)
    return [name for _, name in candidates]


def main():
    if wl is None:
        log("libwayland-client not available")
        return 1
    # Gamescope may accept a layer-shell surface but omit it from the physical
    # scanout plane. Its native final-composition effect is therefore the only
    # backend that is guaranteed to remain visible over Steam and every game.
    gamescope = GamescopeOverlay(os.environ.get("DISPLAY", ":0"))
    if gamescope.available():
        log("using gamescope final-composition backend")
        return gamescope.run()
    sockets = find_sockets()
    if not sockets:
        log("no wayland sockets")
        return 1
    for name in sockets:
        overlay = Overlay(name)
        try:
            overlay.connect()
            overlay.create_surface()
        except Exception as error:  # noqa: BLE001
            log(f"{name}: {error}")
            if overlay.display:
                wl.wl_display_disconnect(ctypes.c_void_p(overlay.display))
            continue
        log(f"connected to {name}")
        try:
            return overlay.run()
        finally:
            if overlay.display:
                wl.wl_display_disconnect(ctypes.c_void_p(overlay.display))
    log("no usable compositor")
    return 1


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    sys.exit(main())
