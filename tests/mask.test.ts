import assert from "node:assert/strict";
import test from "node:test";
import {
  DEFAULT_CONFIG,
  EDGE_MAX,
  RADIUS_MAX,
  isMaskEmpty,
  normalizeConfig,
  snapNumber,
  type MaskConfig,
} from "../src/mask.ts";

const config = (patch: Partial<MaskConfig> = {}): MaskConfig => ({ ...DEFAULT_CONFIG, ...patch });

test("stored values are clamped and rounded", () => {
  const normalized = normalizeConfig({
    top: -5,
    right: 999,
    bottom: 12.6,
    left: Number.NaN,
    radiusTopLeft: 1000,
    radiusBottomRight: undefined,
  });
  assert.equal(normalized.enabled, true);
  assert.equal(normalized.adaptive, true);
  assert.equal(normalized.referenceWidth, 0);
  assert.equal(normalized.referenceHeight, 0);
  assert.equal(normalized.top, 0);
  assert.equal(normalized.right, EDGE_MAX);
  assert.equal(normalized.bottom, 13);
  assert.equal(normalized.left, 0);
  assert.equal(normalized.radiusTopLeft, RADIUS_MAX);
  assert.equal(normalized.radiusBottomRight, 0);
});

test("each corner keeps its own radius", () => {
  const normalized = normalizeConfig({
    radiusTopLeft: 10,
    radiusTopRight: 20,
    radiusBottomLeft: 30,
    radiusBottomRight: 40,
  });
  assert.equal(normalized.radiusTopLeft, 10);
  assert.equal(normalized.radiusTopRight, 20);
  assert.equal(normalized.radiusBottomLeft, 30);
  assert.equal(normalized.radiusBottomRight, 40);
});

test("old paired radii migrate to the matching corners", () => {
  const normalized = normalizeConfig({ topRadius: 12, bottomRadius: 6 });
  assert.equal(normalized.radiusTopLeft, 12);
  assert.equal(normalized.radiusTopRight, 12);
  assert.equal(normalized.radiusBottomLeft, 6);
  assert.equal(normalized.radiusBottomRight, 6);

  const mixed = normalizeConfig({ topRadius: 99, radiusTopLeft: 7 });
  assert.equal(mixed.radiusTopLeft, 7);
  assert.equal(mixed.radiusTopRight, 99);
});

test("enabled flag survives normalization", () => {
  assert.equal(normalizeConfig({ enabled: false }).enabled, false);
  assert.equal(normalizeConfig(null).enabled, true);
  assert.equal(normalizeConfig({}).enabled, true);
});

test("adaptive metadata is normalized", () => {
  const normalized = normalizeConfig({
    adaptive: false,
    referenceWidth: 1620.4,
    referenceHeight: 1080.2,
  });
  assert.equal(normalized.adaptive, false);
  assert.equal(normalized.referenceWidth, 1620);
  assert.equal(normalized.referenceHeight, 1080);
});

test("step buttons snap to integers inside the range", () => {
  assert.equal(snapNumber(5.4, 240), 5);
  assert.equal(snapNumber(-3, 240), 0);
  assert.equal(snapNumber(999, 240), 240);
  assert.equal(snapNumber(Number.NaN, 240), 0);
});

test("an all-zero mask counts as empty", () => {
  assert.equal(isMaskEmpty(config()), true);
  assert.equal(isMaskEmpty(config({ top: 1 })), false);
  assert.equal(isMaskEmpty(config({ radiusTopLeft: 1 })), false);
  assert.equal(isMaskEmpty(config({ radiusBottomRight: 1 })), false);
});

test("tilt persists signed thousandths independently of the pixel controls", () => {
  assert.equal(normalizeConfig({}).tiltMilliDegrees, 0);
  for (const ticks of [-10, -1, 1, 10]) {
    const c = normalizeConfig({ tiltMilliDegrees: ticks });
    assert.equal(c.tiltMilliDegrees, ticks);
    assert.equal(isMaskEmpty(c), false);
  }
  assert.equal(normalizeConfig({ tiltMilliDegrees: -3000 }).tiltMilliDegrees, -2000);
});

test("independent angles round-trip, clamp and ignore the inactive bank", () => {
  const c = normalizeConfig({ individualTilt: true, tiltMilliDegrees: 729,
    edgeTilts: { top: 0, right: 3000, bottom: -23, left: -9999 } });
  assert.deepEqual(c.edgeTilts, { top: 0, right: 2000, bottom: -23, left: -2000 });
  assert.deepEqual(normalizeConfig(JSON.parse(JSON.stringify(c))), c);
  assert.equal(isMaskEmpty(normalizeConfig({ ...c, individualTilt: false, tiltMilliDegrees: 0 })), true);
  assert.equal(isMaskEmpty(normalizeConfig({ ...c, edgeTilts: {top:0,right:0,bottom:0,left:0} })), true);
});

test("guide insets default per edge, preserve zero and clamp each side", () => {
  assert.deepEqual(normalizeConfig({}).guideInsets, { top: 8, right: 8, bottom: 8, left: 8 });
  assert.deepEqual(normalizeConfig({guideInsets:{top:12,left:0,right:80}}).guideInsets,
    {top:12,right:32,bottom:8,left:0});
});
