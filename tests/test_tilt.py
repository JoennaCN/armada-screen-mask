import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlay"))
import overlay
import tilt


class TiltTest(unittest.TestCase):
    def test_four_contacts_and_perpendicular_edges(self):
        for w, h in ((1920, 1080), (1080, 1920), (800, 800), (4000, 2)):
            for ticks in (-2000, -10, 1, 2000):
                c, s, a, b = tilt.frame(w, h, tilt.slope(ticks))
                self.assertGreater(min(a, b), 0)
                pts = [(w/2+c*x-s*y, h/2+s*x+c*y)
                       for x,y in ((-a,-b),(a,-b),(a,b),(-a,b))]
                for dim, size in enumerate((w, h)):
                    coords = [p[dim] for p in pts]
                    self.assertAlmostEqual(min(coords), 0)
                    self.assertAlmostEqual(max(coords), size)
                edges = [(pts[(i+1)%4][0]-x, pts[(i+1)%4][1]-y)
                         for i,(x,y) in enumerate(pts)]
                for i,(dx,dy) in enumerate(edges):
                    ex,ey = edges[(i+1)%4]
                    self.assertAlmostEqual(dx*ex+dy*ey, 0, places=6)
                if min(w,h)>2:
                    self.assertAlmostEqual(math.degrees(math.atan2(edges[0][1], edges[0][0])), ticks/1000)

    def test_subpixel_steps_and_reversal(self):
        def top_row(ticks):
            config = dict(overlay.DEFAULT_CONFIG, tiltMilliDegrees=ticks)
            pixels, stride = overlay.render(1920, 480, config)
            return pixels[3:stride:4]
        fine, coarse = top_row(1), top_row(10)
        self.assertLess(0, fine[-1])
        self.assertLess(fine[-1], coarse[-1])
        self.assertLess(coarse[-1], 255)
        self.assertLess(fine[0], fine[-1])
        self.assertEqual(top_row(-10), coarse[::-1])

    def test_guides_follow_sloped_edge_with_existing_margins(self):
        cfg = dict(overlay.DEFAULT_CONFIG, tiltMilliDegrees=2000, guides=True, top=4, left=8)
        pixels,stride = overlay.render(200,100,cfg)
        def brightest(x):
            return max(range(25), key=lambda y: pixels[y*stride+4*x])
        self.assertGreater(brightest(175)-brightest(25), 4)
        self.assertEqual(pixels[50*stride+100*4+3], 0)
        self.assertFalse(overlay.config_is_empty(dict(overlay.DEFAULT_CONFIG, tiltMilliDegrees=-1)))

    def test_rounded_corner_rotates_with_its_edges(self):
        cfg = dict(overlay.DEFAULT_CONFIG, tiltMilliDegrees=2000)
        square,stride = overlay.render(100,80,cfg)
        rounded,_ = overlay.render(100,80,dict(cfg,radiusTopLeft=20))
        self.assertGreater(rounded[3*stride+5*4+3], square[3*stride+5*4+3])
        self.assertEqual(rounded[40*stride:], square[40*stride:])

    def test_shader_uses_signed_subpixel_slope_and_unmodified_scene_uv(self):
        for ticks in (-1, 1):
            source = overlay.generate_reshade_shader(dict(overlay.DEFAULT_CONFIG, tiltMilliDegrees=ticks, guides=True))
            self.assertIn(f"sign({tilt.slope(ticks):.12f})", source)
            self.assertIn("saturate(g + guideWidth + 0.5) - saturate(g + 0.5)", source)
            self.assertIn("tex2Dlod(colorSamplerLinear, float4(texcoord, 0.0, 0.0))", source)

    def test_mode_switch_ignores_inactive_bank_and_matches_linked_geometry(self):
        cfg = dict(overlay.DEFAULT_CONFIG, tiltMilliDegrees=-10, radiusTopLeft=9, guides=True)
        mixed = dict(top=320, right=-42, bottom=7, left=123)
        expected = overlay.render(150, 90, cfg)
        self.assertEqual(overlay.render(150, 90, dict(cfg, edgeTilts=mixed)), expected)
        same = dict(cfg, individualTilt=True, edgeTilts=dict.fromkeys(tilt.SIDES, -10))
        self.assertEqual(overlay.render(150, 90, same), expected)
        self.assertEqual(overlay.generate_reshade_shader(same), overlay.generate_reshade_shader(cfg))
        zero = dict(cfg, individualTilt=True, edgeTilts=dict.fromkeys(tilt.SIDES, 0),
                    radiusTopLeft=0, guides=False)
        self.assertTrue(overlay.config_is_empty(zero))

    def test_each_edge_can_move_alone_in_either_direction(self):
        w, h = 220, 160
        for sign in (-1, 1):
            for edge in tilt.SIDES:
                cfg = dict(overlay.DEFAULT_CONFIG, individualTilt=True,
                           edgeTilts={edge: sign*1500})
                pixels, stride = overlay.render(w,h,cfg)
                def alpha(x,y):
                    return pixels[y*stride+4*x+3]
                pairs = dict(top=((30,0),(w-31,0)), right=((w-1,25),(w-1,h-26)),
                             bottom=((w-31,h-1),(30,h-1)), left=((0,h-26),(0,25)))
                for side, (first,last) in pairs.items():
                    if side != edge:
                        self.assertEqual((alpha(*first),alpha(*last)), (0,0))
                self.assertIn(tilt.SIDES.index(edge), [i for i,v in enumerate(tilt.angles(cfg)) if v])
                # Compare inward depth to distinguish slope signs (rather than just opacity).
                depths = [sum(alpha(x+(1 if edge=='left' else -1 if edge=='right' else 0)*j,
                                     y+(1 if edge=='top' else -1 if edge=='bottom' else 0)*j)
                              for j in range(8)) for x,y in pairs[edge]]
                self.assertGreater(sign*(depths[1]-depths[0]), 0)

    def test_individual_guides_and_corner_fillet(self):
        cfg = dict(overlay.DEFAULT_CONFIG, individualTilt=True,
                   edgeTilts=dict(top=1200,left=-130,right=500,bottom=-2000))
        rounded = dict(cfg, radiusTopLeft=20)
        square, stride = overlay.render(160,100,cfg)
        curve,_ = overlay.render(160,100,rounded)
        self.assertGreater(curve[4*stride+4*4+3],square[4*stride+4*4+3])
        guide,_ = overlay.render(160,100,dict(rounded,guides=True))
        self.assertGreater(max(guide[0::4]),0)
        shader = overlay.generate_reshade_shader(rounded)
        for angle in cfg['edgeTilts'].values():
            self.assertIn(f'{tilt.slope(angle):.12f}',shader)
