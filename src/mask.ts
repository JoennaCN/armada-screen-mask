/**
 * Mask configuration shared by the panel and the native overlay daemon.
 *
 * Geometry rules (implemented by overlay/overlay.py):
 *  - four independent edge widths, in CSS pixels of the compositor;
 *  - every corner has its own radius, so a corner is rounded exactly when its
 *    own value is non-zero and no other corner changes;
 *  - the mask is the exterior of the inset rounded rectangle, so a corner arc
 *    is always a true circle tangent to both adjacent mask edges and can never
 *    be flattened by the edge bars.
 */

export const EDGES = ["top", "right", "bottom", "left"] as const;
export type Edge = typeof EDGES[number];
export type EdgeTilts = Record<Edge, number>;

export type Language = "zh" | "en";

export interface MaskConfig {
  language: Language | null;
  individualTilt: boolean;
  edgeTilts: EdgeTilts | null;
  tiltMilliDegrees: number;
  enabled: boolean;
  /** Scale the calibrated geometry when the compositor surface changes size. */
  adaptive: boolean;
  /** Visual surface size on which the current values were calibrated. */
  referenceWidth: number;
  referenceHeight: number;
  /** Draw a magenta outline on the mask's inner boundary for calibration. */
  guides: boolean;
  guideInsets: Record<Edge, number>;
  top: number;
  right: number;
  bottom: number;
  left: number;
  radiusTopLeft: number;
  radiusTopRight: number;
  radiusBottomLeft: number;
  radiusBottomRight: number;
}

export const TILT_LIMIT = 2000; // thousandths of one degree
export const EDGE_MAX = 240;
export const RADIUS_MAX = 240;
export const STEP = 1;
export const BIG_STEP = 5;

export const DEFAULT_CONFIG: MaskConfig = {
  language: null,
  tiltMilliDegrees: 0,
  individualTilt: false,
  edgeTilts: null,
  enabled: true,
  adaptive: true,
  referenceWidth: 0,
  referenceHeight: 0,
  guides: false,
  guideInsets: { top: 8, right: 8, bottom: 8, left: 8 },
  top: 0,
  right: 0,
  bottom: 0,
  left: 0,
  radiusTopLeft: 0,
  radiusTopRight: 0,
  radiusBottomLeft: 0,
  radiusBottomRight: 0,
};

export function clampNumber(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) {
    return min;
  }
  return Math.min(max, Math.max(min, value));
}

export function snapNumber(value: number, max: number): number {
  return Math.round(clampNumber(value, 0, max));
}

function readSize(value: unknown, max: number, fallback: number): number {
  const parsed = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(parsed)) {
    return fallback;
  }
  return snapNumber(parsed, max);
}

function angle(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value)
    ? Math.round(clampNumber(value, -TILT_LIMIT, TILT_LIMIT)) : 0;
}

export function edgeValues(config: MaskConfig): EdgeTilts {
  const v = config.tiltMilliDegrees;
  return config.edgeTilts ?? { top: v, right: v, bottom: v, left: v };
}

/** Keep stored/remote settings inside the supported range. */
export function normalizeConfig(
  input: Partial<MaskConfig> | Record<string, unknown> | null | undefined,
): MaskConfig {
  const source = (input ?? {}) as Record<string, unknown>;
  // Older builds had one radius for the top pair and one for the bottom pair.
  const legacyTop = source["topRadius"];
  const legacyBottom = source["bottomRadius"];

  const rawInsets = source.guideInsets as Partial<Record<Edge, unknown>> | null;
  function inset(side: Edge): number {
    const value = rawInsets?.[side];
    return typeof value === "number" && Number.isFinite(value)
      ? snapNumber(value, 32) : DEFAULT_CONFIG.guideInsets[side];
  }
  const edges = source.edgeTilts as Partial<EdgeTilts> | undefined;
  return {
    language: source.language === "zh" || source.language === "en" ? source.language : null,
    individualTilt: source.individualTilt === true,
    tiltMilliDegrees: angle(source.tiltMilliDegrees),
    edgeTilts: edges && typeof edges === "object"
      ? { top: angle(edges.top), right: angle(edges.right), bottom: angle(edges.bottom), left: angle(edges.left) }
      : null,
    enabled: typeof source.enabled === "boolean" ? source.enabled : DEFAULT_CONFIG.enabled,
    adaptive: source.adaptive !== false,
    referenceWidth: readSize(source.referenceWidth, 16384, 0),
    referenceHeight: readSize(source.referenceHeight, 16384, 0),
    guides: source.guides === true,
    guideInsets: { top: inset("top"), right: inset("right"), bottom: inset("bottom"), left: inset("left") },
    top: readSize(source.top, EDGE_MAX, 0),
    right: readSize(source.right, EDGE_MAX, 0),
    bottom: readSize(source.bottom, EDGE_MAX, 0),
    left: readSize(source.left, EDGE_MAX, 0),
    radiusTopLeft: readSize(source.radiusTopLeft ?? legacyTop, RADIUS_MAX, 0),
    radiusTopRight: readSize(source.radiusTopRight ?? legacyTop, RADIUS_MAX, 0),
    radiusBottomLeft: readSize(source.radiusBottomLeft ?? legacyBottom, RADIUS_MAX, 0),
    radiusBottomRight: readSize(source.radiusBottomRight ?? legacyBottom, RADIUS_MAX, 0),
  };
}

export function isMaskEmpty(config: MaskConfig): boolean {
  return (
    (config.individualTilt ? Object.values(edgeValues(config)).every(v => v === 0) : config.tiltMilliDegrees === 0) &&
    config.top === 0 &&
    config.right === 0 &&
    config.bottom === 0 &&
    config.left === 0 &&
    config.radiusTopLeft === 0 &&
    config.radiusTopRight === 0 &&
    config.radiusBottomLeft === 0 &&
    config.radiusBottomRight === 0
  );
}
