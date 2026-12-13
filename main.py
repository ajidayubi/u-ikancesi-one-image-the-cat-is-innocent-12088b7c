#!/usr/bin/env python3
"""One Image: The Cat Is Innocent.

A flat-shape picture drawn with nothing but the standard library: an orange
cat sits prim and serene under a golden halo, eyes closed, paws folded --
while its own shadow on the wall behind it tells the truth. The shadow is a
horned cat in profile, mid-prowl, with a fish dangling from its mouth.

The program renders the scene at twice the final size into an RGB pixel
buffer (scanline-filled ellipses and polygons, stamped circles for thick
strokes), box-downsamples it for smooth edges, and writes a 1024x1024 PNG
to /output/entry.png using zlib for compression.
"""

import math
import os
import struct
import zlib

SIZE = 1024
SS = 2  # supersampling factor
W = H = SIZE * SS

# Palette: warm cream room, indigo shadow, orange cat.
WALL = (246, 227, 188)
SPOT = (251, 239, 210)
SPOT_CORE = (253, 245, 222)
BASEBOARD = (232, 211, 168)
FLOOR = (185, 122, 78)
FLOOR_LINE = (166, 106, 64)
SHADOW = (58, 54, 102)
CAT = (245, 154, 60)
CAT_DARK = (217, 122, 38)
CAT_LIGHT = (250, 176, 96)
CREAM = (255, 243, 220)
PINK = (242, 160, 167)
NOSE = (229, 107, 122)
BLUSH = (246, 169, 124)
INK = (58, 42, 32)
HALO = (255, 201, 60)
HALO_GLOW = (255, 230, 163)
RUG = (46, 125, 123)
RUG_RING = (242, 193, 78)
RUG_DOT = (255, 243, 220)

buf = bytearray(W * H * 3)


def put_span(y, x0, x1, color):
    """Fill one horizontal span of pixels on row y (supersampled coords)."""
    if y < 0 or y >= H:
        return
    x0 = max(0, x0)
    x1 = min(W - 1, x1)
    if x1 < x0:
        return
    start = (y * W + x0) * 3
    buf[start:start + (x1 - x0 + 1) * 3] = bytes(color) * (x1 - x0 + 1)


def rect(x, y, w, h, color):
    for row in range(int(y * SS), int((y + h) * SS)):
        put_span(row, int(x * SS), int((x + w) * SS) - 1, color)


def ellipse(cx, cy, rx, ry, color):
    """Filled axis-aligned ellipse via scanline spans."""
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    for row in range(int(cy - ry), int(cy + ry) + 1):
        t = (row - cy) / ry
        if abs(t) > 1:
            continue
        half = rx * math.sqrt(1 - t * t)
        put_span(row, int(cx - half), int(cx + half), color)


def ellipse_rot(cx, cy, rx, ry, deg, color):
    """Filled rotated ellipse; per-pixel test inside its bounding box."""
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    reach = math.hypot(rx, ry)
    x_lo, x_hi = int((cx - reach) * SS), int((cx + reach) * SS)
    y_lo, y_hi = int((cy - reach) * SS), int((cy + reach) * SS)
    for row in range(y_lo, y_hi + 1):
        py = row / SS - cy
        run_start = None
        for col in range(x_lo, x_hi + 1):
            px = col / SS - cx
            u = (px * ca + py * sa) / rx
            v = (-px * sa + py * ca) / ry
            inside = u * u + v * v <= 1
            if inside and run_start is None:
                run_start = col
            elif not inside and run_start is not None:
                put_span(row, run_start, col - 1, color)
                run_start = None
        if run_start is not None:
            put_span(row, run_start, x_hi, color)


def polygon(points, color):
    """Filled polygon via scanline edge intersections."""
    pts = [(x * SS, y * SS) for x, y in points]
    y_lo = int(min(p[1] for p in pts))
    y_hi = int(max(p[1] for p in pts))
    n = len(pts)
    for row in range(y_lo, y_hi + 1):
        xs = []
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            if (y1 <= row < y2) or (y2 <= row < y1):
                xs.append(x1 + (row - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            put_span(row, int(xs[i]), int(xs[i + 1]), color)


def stamp(cx, cy, r, color):
    ellipse(cx, cy, r, r, color)


def stroke(points, radius, color, taper_to=None):
    """Thick polyline with round caps: stamp circles along every segment."""
    total = 0.0
    segs = []
    for i in range(len(points) - 1):
        (x1, y1), (x2, y2) = points[i], points[i + 1]
        length = math.hypot(x2 - x1, y2 - y1)
        segs.append((x1, y1, x2, y2, length))
        total += length
    done = 0.0
    for x1, y1, x2, y2, length in segs:
        steps = max(1, int(length / max(2.0, radius * 0.35)))
        for s in range(steps + 1):
            t = s / steps
            frac = (done + length * t) / total if total else 0
            r = radius if taper_to is None else radius + (taper_to - radius) * frac
            stamp(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, color)
        done += length


def bezier(p0, p1, p2, p3, radius, color, taper_to=None):
    """Thick cubic bezier stroke, sampled and stamped."""
    pts = []
    for i in range(61):
        t = i / 60
        mt = 1 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    stroke(pts, radius, color, taper_to=taper_to)


def arc(cx, cy, rx, ry, start_deg, end_deg, radius, color):
    """Elliptical arc stroke. Angles in degrees, 0 = right, 90 = down."""
    pts = []
    steps = max(8, int(abs(end_deg - start_deg) / 3))
    for i in range(steps + 1):
        a = math.radians(start_deg + (end_deg - start_deg) * i / steps)
        pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    stroke(pts, radius, color)


def draw_room():
    rect(0, 0, SIZE, 768, WALL)
    ellipse(600, 520, 400, 400, SPOT)
    ellipse(600, 520, 325, 325, SPOT_CORE)
    rect(0, 738, SIZE, 30, BASEBOARD)
    rect(0, 768, SIZE, SIZE - 768, FLOOR)
    for y in (838, 908, 978):
        rect(0, y, SIZE, 5, FLOOR_LINE)
    for x, y in ((180, 768), (560, 838), (880, 768), (320, 908),
                 (720, 908), (120, 978), (520, 978), (920, 978)):
        rect(x, y, 5, 70, FLOOR_LINE)


FISH = (75, 71, 133)  # a shade lighter than the shadow, so it reads as prey


def draw_shadow():
    """The truth-teller: a horned cat in profile, fish dangling from its jaws."""
    # Tail curling high on the left.
    bezier((185, 395), (95, 380), (82, 225), (150, 138),
           27, SHADOW, taper_to=13)
    # Arched prowling body with a raised haunch.
    ellipse_rot(272, 308, 185, 96, -11, SHADOW)
    ellipse(165, 330, 82, 92, SHADOW)
    # Hind leg planted, front leg reaching forward.
    stroke([(168, 398), (142, 495)], 31, SHADOW)
    ellipse(142, 501, 42, 20, SHADOW)
    stroke([(392, 368), (440, 462)], 27, SHADOW)
    ellipse(448, 468, 42, 20, SHADOW)
    # Head with muzzle and one ear.
    ellipse(428, 218, 79, 75, SHADOW)
    ellipse(490, 248, 49, 36, SHADOW)
    polygon([(376, 172), (360, 92), (430, 150)], SHADOW)    # ear
    # Two curved devil horns, swept up and out -- not ears.
    bezier((415, 160), (395, 105), (365, 82), (322, 78),
           17, SHADOW, taper_to=3)
    bezier((478, 152), (478, 95), (500, 66), (540, 58),
           17, SHADOW, taper_to=3)
    # A sly half-lidded eye and a guilty grin, picked out in wall cream.
    ellipse(452, 212, 15, 11, WALL)
    ellipse(452, 204, 16, 10, SHADOW)
    arc(488, 246, 30, 20, 25, 130, 6, WALL)
    # The stolen fish, tail in the shadow's mouth, body dangling in open air.
    polygon([(492, 274), (552, 258), (518, 320)], FISH)     # tail fin
    ellipse_rot(516, 398, 40, 84, 7, FISH)                   # fish body
    polygon([(482, 372), (444, 404), (484, 420)], FISH)     # side fin
    ellipse(500, 448, 9, 9, WALL)                            # fish eye
    ellipse(500, 448, 4, 4, INK)                             # pupil
    arc(516, 428, 26, 32, 100, 235, 4, WALL)                 # gill line
    arc(512, 472, 14, 9, 15, 165, 4, WALL)                   # fish mouth


def draw_rug():
    ellipse(690, 928, 305, 72, RUG)
    ellipse(690, 928, 262, 56, RUG_RING)
    ellipse(690, 928, 228, 44, RUG)
    for i in range(14):
        a = math.radians(i * 360 / 14)
        ellipse(690 + 245 * math.cos(a), 928 + 50 * math.sin(a), 9, 6, RUG_DOT)


def draw_cat():
    cx = 690
    # Haunches and sitting body.
    ellipse_rot(cx - 128, 838, 96, 122, 14, CAT)
    ellipse_rot(cx + 128, 838, 96, 122, -14, CAT)
    ellipse(cx, 758, 178, 208, CAT)
    ellipse(cx, 798, 96, 142, CREAM)  # chest
    # Tail curling around the right side and across the front, striped.
    bezier((cx + 150, 862), (cx + 262, 918), (cx + 90, 1008), (cx - 118, 986),
           34, CAT, taper_to=26)
    for x, y, ang in ((cx + 218, 906, 55), (cx + 148, 954, 80),
                      (cx + 56, 970, 95), (cx - 36, 974, 100)):
        a = math.radians(ang)
        stroke([(x - 16 * math.cos(a), y - 16 * math.sin(a)),
                (x + 16 * math.cos(a), y + 16 * math.sin(a))], 10, CAT_DARK)
    # Short stripes low on each haunch.
    for sx, flip in ((cx - 168, 1), (cx + 168, -1)):
        for dy in (0, 44):
            stroke([(sx, 812 + dy), (sx + flip * 44, 826 + dy)], 9, CAT_DARK)
    # Ears, then the big round head.
    polygon([(cx - 112, 402), (cx - 88, 288), (cx - 12, 348)], CAT)
    polygon([(cx + 112, 402), (cx + 88, 288), (cx + 12, 348)], CAT)
    polygon([(cx - 90, 382), (cx - 76, 318), (cx - 34, 352)], PINK)
    polygon([(cx + 90, 382), (cx + 76, 318), (cx + 34, 352)], PINK)
    ellipse(cx, 488, 160, 152, CAT)
    # Forehead stripes.
    for dx in (-46, 0, 46):
        stroke([(cx + dx, 356), (cx + dx, 392)], 9, CAT_DARK)
    # Muzzle, nose, and a tiny satisfied mouth.
    ellipse(cx, 548, 80, 54, CREAM)
    polygon([(631, 524), (669, 524), (650, 546)], NOSE)
    arc(cx - 17, 548, 18, 14, 15, 165, 5, INK)
    arc(cx + 17, 548, 18, 14, 15, 165, 5, INK)
    # Serenely closed eyes: contented arcs, far too calm.
    arc(cx - 68, 492, 36, 26, 185, 355, 8, INK)
    arc(cx + 68, 492, 36, 26, 185, 355, 8, INK)
    # Blush and whiskers.
    ellipse(cx - 108, 548, 30, 16, BLUSH)
    ellipse(cx + 108, 548, 30, 16, BLUSH)
    for side in (-1, 1):
        for dy, tilt in ((-16, -12), (2, 0), (20, 12)):
            stroke([(cx + side * 72, 538 + dy),
                    (cx + side * 158, 538 + dy + tilt)], 4, INK)
    # Front legs folded primly together, paws side by side.
    ellipse(cx - 46, 878, 43, 98, CAT_LIGHT)
    ellipse(cx + 46, 878, 43, 98, CAT_LIGHT)
    ellipse(cx - 46, 962, 50, 27, CAT)
    ellipse(cx + 46, 962, 50, 27, CAT)
    for px in (cx - 46, cx + 46):
        for dx in (-16, 16):
            stroke([(px + dx, 946), (px + dx, 968)], 4, CAT_DARK)
    # The halo: Exhibit A for the defence.
    arc(cx, 262, 138, 40, 0, 360, 7, HALO_GLOW)
    arc(cx, 262, 124, 34, 0, 360, 13, HALO)


def draw_evidence():
    """Exhibit B, on the floorboards: what is left of the fish."""
    bone = (255, 248, 230)
    # Spine running left to right, head at the right end.
    stroke([(212, 952), (392, 940)], 7, bone)
    polygon([(388, 912), (452, 938), (390, 968)], bone)      # skull
    ellipse(416, 936, 8, 8, FLOOR)                           # eye socket
    polygon([(216, 952), (168, 916), (176, 952), (168, 988)], bone)  # tail
    # Ribs slanting back from the spine, classic fishbone style.
    for i, x in enumerate((258, 292, 326, 358)):
        reach = 36 - i * 3
        y = 950 - i * 2
        stroke([(x, y), (x - 20, y - reach)], 6, bone)
        stroke([(x, y), (x - 20, y + reach)], 6, bone)


def downsample():
    """Box-average the supersampled buffer down to SIZE x SIZE."""
    out = bytearray(SIZE * SIZE * 3)
    row_bytes = W * 3
    for y in range(SIZE):
        top = (2 * y) * row_bytes
        bot = top + row_bytes
        dst = y * SIZE * 3
        for x in range(SIZE):
            i = top + 6 * x
            j = bot + 6 * x
            o = dst + 3 * x
            out[o] = (buf[i] + buf[i + 3] + buf[j] + buf[j + 3]) >> 2
            out[o + 1] = (buf[i + 1] + buf[i + 4] + buf[j + 1] + buf[j + 4]) >> 2
            out[o + 2] = (buf[i + 2] + buf[i + 5] + buf[j + 2] + buf[j + 5]) >> 2
    return out


def png_bytes(pixels):
    raw = bytearray()
    stride = SIZE * 3
    for y in range(SIZE):
        raw.append(0)
        raw += pixels[y * stride:(y + 1) * stride]

    def chunk(kind, data):
        body = kind + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def main():
    draw_room()
    draw_shadow()
    draw_rug()
    draw_evidence()
    draw_cat()
    data = png_bytes(downsample())
    assert len(data) <= 1024 * 1024, "entry exceeds the 1 MiB gate"
    os.makedirs("/output", exist_ok=True)
    with open("/output/entry.png", "wb") as fh:
        fh.write(data)


if __name__ == "__main__":
    main()
