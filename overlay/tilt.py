"""Four corner wedges inscribed in the calibrated opening (screen y points down)."""
import math


def ticks(value):
    if type(value) not in (float, int) or value != value:
        return 0
    return round(min(2000, max(-2000, value)))


SIDES = ("top", "right", "bottom", "left")
CORNERS = ("TopRight", "BottomRight", "BottomLeft", "TopLeft")


GUIDE_BASE = 1080
DEFAULT_GUIDE_INSET = 8
MAX_GUIDE_INSET = 32


def guide_insets(config):
    raw = config.get("guideInsets")
    raw = raw if isinstance(raw, dict) else {}
    def read(side):
        value = raw.get(side, DEFAULT_GUIDE_INSET)
        if type(value) not in (int, float) or not math.isfinite(value):
            return DEFAULT_GUIDE_INSET
        return math.floor(max(0, min(MAX_GUIDE_INSET, value)) + 0.5)
    return tuple(read(side) for side in SIDES)


def angles(config):
    edges = config.get("edgeTilts")
    if config.get("individualTilt") and isinstance(edges, dict):
        return tuple(ticks(edges.get(side)) for side in SIDES)
    return (ticks(config.get("tiltMilliDegrees")),) * 4


def slope(angle_ticks):
    return math.tan(math.radians(ticks(angle_ticks) / 1000))


def frame(width, height, tangent):
    # Project both pairs of sides onto the axes of the original opening:
    # 2*(a*c+b*abs(s))=width, 2*(a*abs(s)+b*c)=height.
    # On exceptionally narrow slivers limit the slope before a side collapses.
    t = math.copysign(min(abs(tangent), 0.99 * min(width, height) / max(width, height)), tangent)
    c = 1 / math.sqrt(1 + t*t)
    denom = 2 * c * (1 - t*t)
    return c, t*c, (width - abs(t)*height)/denom, (height - abs(t)*width)/denom


def opening_distance(left, top, inner_width, inner_height, config):
    values = angles(config)
    if len(set(values)) > 1:
        return individual_distance(left, top, inner_width, inner_height, values, config)
    c, s, a, b = frame(inner_width, inner_height, slope(values[0]))
    cx, cy = left + inner_width/2, top + inner_height/2
    limit = min(a, b)
    radii = [min(config["radius" + k], limit) for k in
             ("TopLeft", "TopRight", "BottomLeft", "BottomRight")]
    def distance(x, y):
        x, y = x - cx, y - cy
        u, v = c*x + s*y, c*y - s*x
        r = radii[(2 if v >= 0 else 0) + (1 if u >= 0 else 0)]
        dx, dy = abs(u) - a + r, abs(v) - b + r
        return min(max(dx, dy), 0) + math.hypot(max(dx, 0), max(dy, 0)) - r

    return distance


def individual_distance(left, top, width, height, values, config, insets=(0, 0, 0, 0)):
    # Each line uses its own calibrated inclination. Neighbouring lines meet
    # at their intersection; a circular fillet is tangent to both lines.
    planes = []
    for index, value in enumerate(values):
        c, s, a, b = frame(width, height, slope(value))
        planes.append(((s, -c, b), (c, s, a), (-s, c, b), (-c, -s, a))[index])
    limit = min(offset for _, _, offset in planes)
    planes = [(nx, ny, offset - inset) for (nx, ny, offset), inset in zip(planes, insets)]
    inner_limit = min(offset for _, _, offset in planes)
    arcs = []
    for i, name in enumerate(CORNERS):
        j = (i + 1) % 4
        radius = min(config["radius" + name], limit)
        radius = min(inner_limit, radius - min(insets[i], insets[j]))
        if radius > 0:
            nx, ny, _ = planes[i]
            mx, my, _ = planes[j]
            arcs.append((i, j, nx*mx + ny*my, radius))
    cx, cy = left + width/2, top + height/2

    def distance(x, y):
        px, py = x-cx, y-cy
        sides = [nx*px + ny*py - offset for nx, ny, offset in planes]
        d = max(max(sides), -py - height/2 + insets[0], px - width/2 + insets[1],
                py - height/2 + insets[2], -px - width/2 + insets[3])
        for i, j, k, radius in arcs:
            u, v = sides[i]+radius, sides[j]+radius
            if u >= k*v and v >= k*u:
                length = math.sqrt(max(0, (u*u + v*v - 2*k*u*v)/(1-k*k)))
                d = max(d, length-radius)
        return d
    return distance


def render(width, height, left, top, inner_width, inner_height, config):
    distance = opening_distance(left, top, inner_width, inner_height, config)
    scale = min(width, height) / GUIDE_BASE
    guide_width = max(1, math.floor(scale + 0.5)) if config.get("guides") else 0
    limit = math.floor(min(inner_width, inner_height) / 4)
    gaps = tuple(min(limit, math.floor(v * scale + 0.5)) for v in guide_insets(config))
    inset_distance = None
    if guide_width and len(set(gaps)) > 1:
        inset_distance = individual_distance(left, top, inner_width, inner_height, angles(config), config, gaps)
    stride = width * 4
    buffer = bytearray(height * stride)
    black = bytes((0, 0, 0, 255)) * width

    # Signed distance changes by at most one per pixel of travel. Skip whole
    # solid/transparent tiles and sample only the narrow band along the edge.
    def paint(x, y, w, h):
        d = distance(x+w/2, y+h/2)
        reach = math.hypot(w-1, h-1)/2
        if not guide_width and d + reach <= -0.5:
            return
        if guide_width:
            guide_d = inset_distance(x+w/2, y+h/2) if inset_distance else d + gaps[0]
            if d + reach <= -0.5 and (guide_d + reach <= -guide_width - 0.5 or guide_d - reach >= 0.5):
                return
        if d - reach >= 0.5:
            row = black[:4*w]
            for j in range(y, y+h):
                start = j*stride + x*4
                buffer[start:start+4*w] = row
            return
        if w <= 4 and h <= 4:
            for j in range(y, y+h):
                for i in range(x, x+w):
                    d = distance(i+.5, j+.5)
                    mask = min(1, max(0, d+.5))
                    line = 0
                    if guide_width:
                        g = inset_distance(i+.5, j+.5) if inset_distance else d + gaps[0]
                        line = min(1, max(0, g + guide_width + .5)) - min(1, max(0, g + .5))
                        line = min(1 - mask, line)
                    ink = round(255*line)
                    start = j*stride + i*4
                    buffer[start:start+4] = bytes((ink, 0, ink, round(255*(mask+line))))
            return
        if w >= h:
            mid = w//2
            paint(x, y, mid, h)
            paint(x+mid, y, w-mid, h)
        else:
            mid = h//2
            paint(x, y, w, mid)
            paint(x, y+mid, w, h-mid)

    paint(0, 0, width, height)
    return buffer, stride


def shader_body(config):
    values = angles(config)
    tangent = slope(values[0])
    radii = [float(config.get("radius" + k, 0)) for k in
             ("TopLeft", "TopRight", "BottomLeft", "BottomRight")]
    geometry = f"""
    if (min(innerWidth, innerHeight) <= 0.0) {{ color.rgb = 0.0; return; }}
    float t = sign({tangent:.12f}) * min(abs({tangent:.12f}), 0.99 * min(innerWidth, innerHeight) / max(innerWidth, innerHeight));
    float c = rsqrt(1.0 + t*t);
    float s = t*c;
    float2 extent = (float2(innerWidth,innerHeight) - abs(t)*float2(innerHeight,innerWidth)) / (2.0*c*(1.0-t*t));
    float2 p = pos.xy - float2(left + innerWidth*0.5, top + innerHeight*0.5);
    float2 local = float2(c*p.x + s*p.y, c*p.y - s*p.x);
    float radius = local.y < 0.0 ? (local.x < 0.0 ? {radii[0]:.6f} : {radii[1]:.6f})
                                 : (local.x < 0.0 ? {radii[2]:.6f} : {radii[3]:.6f});
    radius = min(radius * radiusScale, min(extent.x, extent.y));
    float2 q = abs(local) - extent + radius;
    float d = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - radius;
"""
    if len(set(values)) > 1:
        geometry = individual_shader(values, config)
    guide = "0.0"
    if config.get("guides"):
        offsets = guide_insets(config)
        geometry += f"""
    float guideScale = min(width, height) / {GUIDE_BASE}.0;
    float guideWidth = max(1.0, floor(guideScale + 0.5));
    float guideLimit = floor(min(innerWidth, innerHeight) * 0.25);
"""
        if len(set(offsets)) == 1:
            geometry += f"    float g = d + min(guideLimit, floor({offsets[0]}.0 * guideScale + 0.5));\n"
        else:
            levels = ", ".join(f"{n}.0" for n in offsets)
            geometry += f"    float4 gaps = min(guideLimit, floor(float4({levels}) * guideScale + 0.5));\n"
            geometry += "    float g;\n    {\n" + individual_shader(values, config, inset=True) + "    }\n"
        guide = "min(1.0-mask, saturate(g + guideWidth + 0.5) - saturate(g + 0.5))"
    return geometry + f"""
    float mask = saturate(d + 0.5);
    float line = {guide};
    color.rgb = color.rgb * (1.0-mask-line) + float3(line, 0.0, line);
"""

def individual_shader(values, config, inset=False):
    tangents = ", ".join(f"{slope(value):.12f}" for value in values)
    code = f"""
    if (min(innerWidth, innerHeight) <= 0.0) {{ color.rgb = 0.0; return; }}
    float2 halfSize = float2(innerWidth, innerHeight) * 0.5;
    float2 p = pos.xy - float2(left, top) - halfSize;
    float4 t = float4({tangents});
    t = sign(t) * min(abs(t), 0.99 * min(innerWidth, innerHeight) / max(innerWidth, innerHeight));
    float4 c = rsqrt(1.0 + t*t);
    float4 s = c*t;
    float4 extent = (halfSize.yxyx - abs(t)*halfSize.xyxy) / (c*(1.0-t*t));
    float4 nx = float4(s.x, c.y, -s.z, -c.w);
    float4 ny = float4(-c.x, s.y, c.z, -s.w);
    float limit = min(min(extent.x,extent.y),min(extent.z,extent.w));
"""
    bounds = "float4(-p.y,p.x,p.y,-p.x) - halfSize.yxyx"
    result = "g" if inset else "d"
    if inset:
        code += "    extent -= gaps;\n"
        bounds += " + gaps"
    code += f"""
    float4 sides = nx*p.x + ny*p.y - extent;
    float4 clipped = max(sides, {bounds});
    {"" if inset else "float "}{result} = max(max(clipped.x,clipped.y), max(clipped.z,clipped.w));
"""
    for i, name in enumerate(CORNERS):
        radius = config.get("radius" + name, 0)
        if radius:
            a, b = "xyzw"[i], "yzwx"[i]
            radius_expr = f"min({radius:.6f} * radiusScale, limit)"
            if inset:
                radius_expr = f"min(min(min(extent.x,extent.y),min(extent.z,extent.w)), {radius_expr}-min(gaps.{a},gaps.{b}))"
            code += f"""
    {{
        float r = {radius_expr};
        float k = nx.{a} * nx.{b} + ny.{a} * ny.{b};
        float u = sides.{a} + r, v = sides.{b} + r;
        if (r > 0.0 && u >= k*v && v >= k*u)
            {result} = max({result}, sqrt(max(0.0, (u*u+v*v-2.0*k*u*v)/(1.0-k*k))) - r);
    }}
"""
    return code
