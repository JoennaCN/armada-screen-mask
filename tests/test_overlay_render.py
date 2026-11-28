import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlay"))

import overlay  # noqa: E402

BASE = dict(overlay.DEFAULT_CONFIG)
BLACK = (0, 0, 0, 255)
CLEAR = (0, 0, 0, 0)


def pixel(buffer, stride, x, y):
    index = y * stride + x * 4
    return tuple(buffer[index:index + 4])


class RenderTest(unittest.TestCase):
    def render(self, width, height, **config):
        return overlay.render(width, height, dict(BASE, **config))

    def test_all_zero_is_transparent(self):
        buffer, stride = self.render(16, 9)
        self.assertTrue(all(value == 0 for value in buffer))
        self.assertEqual(stride, 16 * 4)

    def test_single_top_edge(self):
        buffer, stride = self.render(12, 8, top=3)
        for y in range(3):
            for x in range(12):
                self.assertEqual(pixel(buffer, stride, x, y), BLACK, (x, y))
        for y in range(3, 8):
            for x in range(12):
                self.assertEqual(pixel(buffer, stride, x, y), CLEAR, (x, y))

    def test_four_independent_edges(self):
        buffer, stride = self.render(40, 30, top=2, right=3, bottom=4, left=5)
        width, height = 40, 30
        for y in range(height):
            for x in range(width):
                masked = y < 2 or y >= height - 4 or x < 5 or x >= width - 3
                expected = BLACK if masked else CLEAR
                self.assertEqual(pixel(buffer, stride, x, y), expected, (x, y))

    def test_corners_are_independent(self):
        # Only the top-left radius is set: the top-right and bottom corners stay
        # perfectly square, so nothing shows up on the other side of the screen.
        buffer, stride = self.render(80, 60, top=10, left=10, radiusTopLeft=20)
        self.assertEqual(pixel(buffer, stride, 79, 0), BLACK)      # top bar
        self.assertEqual(pixel(buffer, stride, 79, 10), CLEAR)     # square top-right
        self.assertEqual(pixel(buffer, stride, 79, 59), CLEAR)     # square bottom-right
        self.assertEqual(pixel(buffer, stride, 5, 59), BLACK)      # left bar continues
        # the arc widens the bar below the top bar
        self.assertEqual(pixel(buffer, stride, 25, 10), BLACK)
        self.assertEqual(pixel(buffer, stride, 40, 10), CLEAR)

    def test_each_corner_can_have_a_different_radius(self):
        buffer, stride = self.render(
            120, 120, top=10, right=10, bottom=10, left=10,
            radiusTopLeft=30, radiusTopRight=5, radiusBottomLeft=15, radiusBottomRight=40,
        )
        # row below the top bar: left arc is wide (30), right arc is narrow (5)
        self.assertEqual(pixel(buffer, stride, 10, 10), BLACK)
        self.assertEqual(pixel(buffer, stride, 45, 10), CLEAR)
        self.assertEqual(pixel(buffer, stride, 100, 10), CLEAR)
        self.assertEqual(pixel(buffer, stride, 110, 10), BLACK)
        # row above the bottom bar: right arc is wide (40), left arc is narrow (15)
        self.assertEqual(pixel(buffer, stride, 110, 109), BLACK)
        self.assertEqual(pixel(buffer, stride, 90, 109), BLACK)
        self.assertEqual(pixel(buffer, stride, 60, 109), CLEAR)
        self.assertEqual(pixel(buffer, stride, 10, 109), BLACK)
        self.assertEqual(pixel(buffer, stride, 30, 109), CLEAR)

    def test_radius_only_rounds_its_own_corner(self):
        # No edges, only one radius: exactly one corner wedge exists.
        buffer, stride = self.render(40, 40, radiusTopLeft=8)
        self.assertEqual(pixel(buffer, stride, 0, 0), BLACK)
        self.assertEqual(pixel(buffer, stride, 39, 0), CLEAR)
        self.assertEqual(pixel(buffer, stride, 0, 39), CLEAR)
        self.assertEqual(pixel(buffer, stride, 39, 39), CLEAR)
        self.assertEqual(pixel(buffer, stride, 20, 20), CLEAR)

    def test_radius_forms_a_rounded_head_even_with_a_zero_neighbour(self):
        # left/right only (the reported case): each bar gets a rounded head whose
        # arc is offset by the 8 px margin.
        buffer, stride = self.render(
            120, 80, left=8, right=8, radiusTopLeft=30, radiusTopRight=30,
        )
        self.assertEqual(pixel(buffer, stride, 37, 0), BLACK)   # head reaches 8 + 30
        self.assertEqual(pixel(buffer, stride, 45, 0), CLEAR)
        self.assertEqual(pixel(buffer, stride, 111 - 8, 0), BLACK)
        self.assertEqual(pixel(buffer, stride, 5, 40), BLACK)   # plain bar below the head
        self.assertEqual(pixel(buffer, stride, 20, 40), CLEAR)

    def test_radius_applies_once_the_neighbour_edge_exists(self):
        # A 1 px top bar is enough for the corner to have something to join.
        buffer, stride = self.render(80, 60, top=1, left=8, radiusTopLeft=30)
        self.assertEqual(pixel(buffer, stride, 40, 0), BLACK)   # the 1 px bar itself
        self.assertEqual(pixel(buffer, stride, 30, 1), BLACK)   # arc below it
        self.assertEqual(pixel(buffer, stride, 45, 1), CLEAR)
        self.assertEqual(pixel(buffer, stride, 79, 1), CLEAR)   # right stays square

    def test_radius_is_clamped_to_half_the_inner_box(self):
        buffer, stride = self.render(20, 20, radiusTopLeft=500, radiusBottomRight=500)
        self.assertEqual(pixel(buffer, stride, 0, 0), BLACK)
        self.assertEqual(pixel(buffer, stride, 19, 19), BLACK)
        self.assertEqual(pixel(buffer, stride, 10, 10), CLEAR)

    def test_guides_draw_a_magenta_boundary_line(self):
        buffer, stride = self.render(40, 20, left=5, guides=True)
        row = 10
        self.assertEqual(pixel(buffer, stride, 5, row), (255, 0, 255, 255))
        self.assertEqual(pixel(buffer, stride, 4, row), BLACK)

    def test_guides_draw_all_four_edges_when_mask_is_zero(self):
        buffer, stride = self.render(8, 6, guides=True)
        magenta = (255, 0, 255, 255)
        for x in range(8):
            self.assertEqual(pixel(buffer, stride, x, 0), magenta)
            self.assertEqual(pixel(buffer, stride, x, 5), magenta)
        for y in range(6):
            self.assertEqual(pixel(buffer, stride, 0, y), magenta)
            self.assertEqual(pixel(buffer, stride, 7, y), magenta)
        self.assertEqual(pixel(buffer, stride, 3, 3), CLEAR)

    def test_disabled_config_is_transparent(self):
        buffer, _ = self.render(10, 10, enabled=False, top=4, left=4)
        self.assertTrue(all(value == 0 for value in buffer))

    def test_oversized_edges_mask_everything(self):
        buffer, stride = self.render(10, 10, top=10, bottom=10)
        for y in range(10):
            for x in range(10):
                self.assertEqual(pixel(buffer, stride, x, y), BLACK, (x, y))

    def test_adaptive_geometry_scales_each_axis(self):
        resolved = overlay.resolve_geometry(200, 100, dict(
            BASE,
            adaptive=True,
            referenceWidth=100,
            referenceHeight=100,
            left=5,
            right=7,
            top=3,
            bottom=9,
            radiusTopLeft=11,
        ))
        self.assertEqual(resolved["left"], 10)
        self.assertEqual(resolved["right"], 14)
        self.assertEqual(resolved["top"], 3)
        self.assertEqual(resolved["bottom"], 9)
        self.assertEqual(resolved["radiusTopLeft"], 11)

    def test_adaptive_geometry_keeps_corners_circular(self):
        resolved = overlay.resolve_geometry(50, 200, dict(
            BASE,
            adaptive=True,
            referenceWidth=100,
            referenceHeight=100,
            radiusTopLeft=20,
            radiusBottomRight=20,
        ))
        self.assertEqual(resolved["radiusTopLeft"], 10)
        self.assertEqual(resolved["radiusBottomRight"], 10)

    def test_fixed_geometry_does_not_scale(self):
        source = dict(BASE, adaptive=False, referenceWidth=100, referenceHeight=100, left=7)
        self.assertEqual(overlay.resolve_geometry(400, 300, source)["left"], 7)

    def test_reshade_shader_uses_gamescope_dimensions_and_all_corners(self):
        config = dict(
            BASE,
            referenceWidth=1920,
            referenceHeight=1080,
            left=11,
            right=12,
            top=13,
            bottom=14,
            radiusTopLeft=21,
            radiusTopRight=22,
            radiusBottomLeft=23,
            radiusBottomRight=24,
        )
        shader = overlay.generate_reshade_shader(config)
        self.assertIn("BUFFER_WIDTH / 1920.0", shader)
        self.assertIn("BUFFER_HEIGHT / 1080.0", shader)
        for value in (11, 12, 13, 14, 21, 22, 23, 24):
            self.assertIn(f"{value:.6f}", shader)
        self.assertIn("technique ArmadaScreenMask", shader)
        self.assertIn("SV_Position", shader)

    def test_reshade_shader_can_disable_adaptive_scaling(self):
        shader = overlay.generate_reshade_shader(dict(BASE, adaptive=False, left=4))
        self.assertIn("#define SCALE_X 1.0", shader)
        self.assertIn("#define SCALE_Y 1.0", shader)

    def test_guide_band_at_output_sizes_and_aspect_ratios(self):
        magenta = bytes((255, 0, 255, 255))
        clear = bytes(4)
        for w, h, gap, line in ((1, 1, 0, 1), (7, 1, 0, 1), (800, 480, 4, 1),
                               (720, 1280, 5, 1), (1080, 1080, 8, 1), (1920, 1080, 8, 1),
                               (1081, 1921, 8, 1), (2160, 3840, 16, 2)):
            with self.subTest(size=(w, h)):
                pixels, stride = self.render(w, h, guides=True)
                horizontal = clear * gap + magenta * (w - 2 * gap) + clear * gap
                middle = b"".join(magenta if gap <= min(x,w-1-x) < gap+line else clear for x in range(w))
                for y in range(h):
                    depth = min(y, h-1-y)
                    row = clear*w if depth < gap else horizontal if depth < gap+line else middle
                    self.assertEqual(pixels[y*stride:(y+1)*stride], row)

    def test_independent_guide_insets_only_change_the_lines(self):
        insets = dict(top=12, right=8, bottom=8, left=8)
        for w,h in ((1920,1080), (1080,1920)):
            cfg = dict(BASE, guides=True, guideInsets=insets, left=3, top=5, radiusTopLeft=40)
            data, stride = overlay.render(w, h, cfg)
            self.assertEqual(pixel(data,stride,w//2,4), BLACK)
            for x,y,dx,dy in ((w//2,17,0,1),(w//2,h-9,0,-1),(11,h//2,1,0),(w-9,h//2,-1,0)):
                self.assertEqual(pixel(data,stride,x,y),(255,0,255,255))
                self.assertEqual(pixel(data,stride,x+dx,y+dy),CLEAR)
                self.assertEqual(pixel(data,stride,x-dx,y-dy),CLEAR)
            off,_ = overlay.render(w,h,dict(cfg,enabled=False))
            self.assertEqual(pixel(off,stride,w//2,12),(255,0,255,255))
            self.assertEqual(pixel(off,stride,w//2,4),CLEAR)

    def test_tilted_guides_run_parallel_to_the_mask_with_distinct_insets(self):
        w,h = 1000,700
        base = dict(BASE, guides=True, individualTilt=True, edgeTilts=dict(top=1600,right=-800),
                    radiusTopRight=24)
        flat, stride = overlay.render(w,h,dict(base,guideInsets=dict.fromkeys(("top","right","bottom","left"),0)))
        shifted, _ = overlay.render(w,h,dict(base,guideInsets=dict(top=12,right=8,bottom=5,left=0)))
        for x in (100,350,500,800):
            def brightest(pixels):
                return max(range(60),key=lambda y:pixels[y*stride+4*x])
            self.assertEqual(brightest(shifted)-brightest(flat), 8)

    def test_guides_remain_visible_when_mask_is_off(self):
        saved = dict(BASE, enabled=False, guides=True, left=7, top=3, radiusTopLeft=12,
                     individualTilt=True, edgeTilts={"right": 300})
        flat = dict(BASE, guides=True)
        self.assertEqual(overlay.render(101, 77, saved), overlay.render(101, 77, flat))
        self.assertEqual(overlay.generate_reshade_shader(saved), overlay.generate_reshade_shader(flat))
        self.assertEqual(saved["left"], 7)

    def test_guide_is_inside_scaled_opening_on_all_sides(self):
        pixels, stride = self.render(125, 75, referenceWidth=100, referenceHeight=50,
                                     left=4, right=4, top=6, bottom=6, guides=True,
                                     guideInsets=dict.fromkeys(("top","right","bottom","left"),0))
        for x, y, dx, dy in ((5, 35, 1, 0), (119, 35, -1, 0),
                             (61, 9, 0, 1), (61, 65, 0, -1)):
            self.assertEqual(pixel(pixels, stride, x - dx, y - dy), BLACK)
            self.assertEqual(pixel(pixels, stride, x, y), (255, 0, 255, 255))
            self.assertEqual(pixel(pixels, stride, x + dx, y + dy), CLEAR)

    def test_reshade_guides_use_current_output_if_no_saved_reference(self):
        shader = overlay.generate_reshade_shader(dict(BASE, guides=True))
        self.assertIn("#define SCALE_X 1.0", shader)
        self.assertIn("#define SCALE_Y 1.0", shader)
        self.assertIn("min(width, height) / 1080.0", shader)


class ConfigTest(unittest.TestCase):
    def read(self, payload):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        try:
            json.dump(payload, handle)
            handle.close()
            original = overlay.SETTINGS_PATH
            overlay.SETTINGS_PATH = handle.name
            try:
                return overlay.read_config()
            finally:
                overlay.SETTINGS_PATH = original
        finally:
            os.unlink(handle.name)

    def test_missing_file_falls_back_to_defaults(self):
        original = overlay.SETTINGS_PATH
        overlay.SETTINGS_PATH = "/nonexistent/settings.json"
        try:
            self.assertEqual(overlay.read_config(), dict(overlay.DEFAULT_CONFIG))
        finally:
            overlay.SETTINGS_PATH = original

    def test_legacy_pair_radii_migrate_to_four_corners(self):
        config = self.read({"left": 5, "topRadius": 12, "bottomRadius": 6})
        self.assertEqual(config["radiusTopLeft"], 12)
        self.assertEqual(config["radiusTopRight"], 12)
        self.assertEqual(config["radiusBottomLeft"], 6)
        self.assertEqual(config["radiusBottomRight"], 6)
        self.assertEqual(config["left"], 5)

    def test_per_corner_values_win_over_legacy_keys(self):
        config = self.read({"topRadius": 99, "radiusTopLeft": 7})
        self.assertEqual(config["radiusTopLeft"], 7)
        self.assertEqual(config["radiusTopRight"], 99)

    def test_legacy_config_preserves_pixels_until_current_surface_is_stamped(self):
        config = self.read({"left": 5})
        self.assertTrue(config["adaptive"])
        self.assertEqual(config["referenceWidth"], 0)
        self.assertEqual(config["referenceHeight"], 0)
        self.assertEqual(overlay.resolve_geometry(1920, 1080, config)["left"], 5)

    def test_new_config_without_reference_uses_current_surface(self):
        config = self.read({"adaptive": True, "left": 5})
        self.assertEqual(config["referenceWidth"], 0)
        self.assertEqual(config["referenceHeight"], 0)


class ResilienceContractTest(unittest.TestCase):
    def test_overlay_uses_highest_layer_shell_layer(self):
        # zwlr_layer_shell_v1: background=0, bottom=1, top=2, overlay=3.
        self.assertEqual(overlay.LAYER_OVERLAY, 3)

    def test_user_service_recovers_without_resolution_memory_cap(self):
        unit = (Path(__file__).resolve().parents[1] / "overlay" /
                "armada-screen-mask.service").read_text()
        self.assertIn("Restart=always", unit)
        self.assertIn("RestartSec=250ms", unit)
        self.assertIn("StartLimitIntervalSec=0", unit)
        self.assertNotIn("MemoryMax=", unit)
        self.assertNotIn("User=", unit)


if __name__ == "__main__":
    unittest.main()
