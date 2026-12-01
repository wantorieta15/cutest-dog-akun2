#!/usr/bin/env python3
"""Cutest Dog Picture Showdown -- entry for @wantorieta15 (account 2).

The picture is painted entirely by this program, from nothing but the
Python standard library: a cartoon golden puppy with big glossy eyes,
floppy ears, a pink tongue and a red polka-dot bandana, on a warm
cream-to-peach backdrop with faint hearts and bokeh dots.

Rendering happens on a 2048x2048 canvas (2x supersampling) that is
averaged down to 1024x1024 and written out as a plain PNG (zlib
compression, also stdlib only).

Output: <MAKEFUN_OUTPUT_DIR or /output>/entry.png (1024x1024, <= 1 MiB).
"""

import binascii
import math
import os
import struct
import zlib

SCALE = 2                    # supersampling factor
SIDE = 1024                  # final picture side, in pixels
BIG = SIDE * SCALE           # internal canvas side (2048)

# ------------------------------------------------------------------ palette
# Every colour used by the scene, collected in one table. Values are
# (red, green, blue) triples; helpers turn them into bytes as needed.
PALETTE = {
    "sky_top":     (255, 243, 224),
    "sky_bottom":  (255, 217, 190),
    "bokeh":       (255, 224, 194),
    "fur":         (239, 180, 92),
    "ear":         (185, 123, 63),
    "ear_inner":   (232, 165, 107),
    "cream":       (251, 231, 192),
    "dark":        (58, 36, 21),
    "nose":        (74, 44, 23),
    "white":       (255, 255, 255),
    "soft_white":  (255, 242, 224),
    "blush":       (245, 168, 184),
    "tongue":      (247, 143, 167),
    "tongue_line": (229, 107, 138),
    "bandana":     (228, 87, 75),
    "mouth":       (138, 90, 48),
    "brow":        (201, 138, 69),
    "heart":       (247, 143, 167),
    "heart_light": (249, 168, 187),
    "flower_core": (255, 214, 90),
    "paw":         (242, 196, 155),
}

# Concentric glow rings behind the puppy: (radius, colour) pairs, drawn
# largest first so each smaller ring paints over the previous one.
HALO = [
    (470, (255, 235, 214)),
    (425, (255, 240, 221)),
    (380, (255, 245, 229)),
    (335, (255, 250, 238)),
]


def paint_bytes(triple):
    """An (r, g, b) triple as 3 bytes."""
    return bytes(triple)


class Canvas:
    """A 2048x2048 RGB canvas with scanline fill primitives.

    All coordinates are given in final-picture pixels (1024 space) and
    scaled up internally by SCALE.
    """

    def __init__(self):
        self.pixels = bytearray(BIG * BIG * 3)

    def span(self, y, x0, x1, paint):
        """Fill pixels x in [ceil(x0), floor(x1)] on row y with paint."""
        if y < 0 or y >= BIG:
            return
        a = max(0, int(math.ceil(x0)))
        b = min(BIG, int(math.floor(x1)) + 1)
        if b <= a:
            return
        i = (y * BIG + a) * 3
        self.pixels[i:i + (b - a) * 3] = paint * (b - a)

    def box(self, x0, y0, x1, y1, paint):
        """Axis-aligned rectangle, [x0, x1) by [y0, y1)."""
        x0, y0, x1, y1 = (int(x0 * SCALE), int(y0 * SCALE),
                          int(x1 * SCALE), int(y1 * SCALE))
        for y in range(max(0, y0), min(BIG, y1)):
            self.span(y, x0, x1 - 1, paint)

    def oval(self, cx, cy, rx, ry, paint):
        cx, cy, rx, ry = cx * SCALE, cy * SCALE, rx * SCALE, ry * SCALE
        y0 = max(0, int(math.ceil(cy - ry)))
        y1 = min(BIG - 1, int(math.floor(cy + ry)))
        for y in range(y0, y1 + 1):
            t = (y - cy) / ry
            d = rx * math.sqrt(max(0.0, 1.0 - t * t))
            self.span(y, cx - d, cx + d, paint)

    def disc(self, cx, cy, r, paint):
        self.oval(cx, cy, r, r, paint)

    def tilted_oval(self, cx, cy, rx, ry, deg, paint):
        """Ellipse rotated by deg (clockwise; y grows downwards)."""
        th = math.radians(deg)
        co, si = math.cos(th), math.sin(th)
        cx, cy, rx, ry = cx * SCALE, cy * SCALE, rx * SCALE, ry * SCALE
        hh = math.sqrt((rx * si) ** 2 + (ry * co) ** 2)
        y0 = max(0, int(math.ceil(cy - hh)))
        y1 = min(BIG - 1, int(math.floor(cy + hh)))
        a = co * co / (rx * rx) + si * si / (ry * ry)
        for y in range(y0, y1 + 1):
            dy = y - cy
            A = -cx * co + dy * si
            B = cx * si + dy * co
            b = 2.0 * (A * co / (rx * rx) - B * si / (ry * ry))
            d = A * A / (rx * rx) + B * B / (ry * ry) - 1.0
            disc = b * b - 4.0 * a * d
            if disc < 0:
                continue
            sq = math.sqrt(disc)
            self.span(y, (-b - sq) / (2.0 * a), (-b + sq) / (2.0 * a), paint)

    def polygon(self, points, paint):
        pts = [(x * SCALE, y * SCALE) for x, y in points]
        ys = [p[1] for p in pts]
        y0 = max(0, int(math.ceil(min(ys))))
        y1 = min(BIG - 1, int(math.floor(max(ys))))
        n = len(pts)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            xs = []
            for i in range(n):
                x0, y0p = pts[i]
                x1, y1p = pts[(i + 1) % n]
                if (y0p <= yc < y1p) or (y1p <= yc < y0p):
                    t = (yc - y0p) / (y1p - y0p)
                    xs.append(x0 + t * (x1 - x0))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                self.span(y, xs[k], xs[k + 1], paint)

    def round_box(self, x0, y0, x1, y1, r, paint):
        self.box(x0 + r, y0, x1 - r, y1, paint)
        self.box(x0, y0 + r, x1, y1 - r, paint)
        self.disc(x0 + r, y0 + r, r, paint)
        self.disc(x1 - r, y0 + r, r, paint)
        self.disc(x0 + r, y1 - r, r, paint)
        self.disc(x1 - r, y1 - r, r, paint)

    def curve(self, p0, p1, p2, r, paint, steps=28):
        """Small discs along a quadratic Bezier curve (for the mouth)."""
        for i in range(steps + 1):
            t = i / steps
            mt = 1.0 - t
            x = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
            y = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
            self.disc(x, y, r, paint)

    def heart_shape(self, cx, cy, s, paint):
        self.disc(cx - 0.36 * s, cy - 0.18 * s, 0.40 * s, paint)
        self.disc(cx + 0.36 * s, cy - 0.18 * s, 0.40 * s, paint)
        self.polygon([(cx - 0.74 * s, cy - 0.02 * s),
                      (cx + 0.74 * s, cy - 0.02 * s),
                      (cx, cy + 0.78 * s)], paint)

    def paw_print(self, cx, cy, s, paint):
        self.oval(cx, cy + 0.18 * s, 0.44 * s, 0.33 * s, paint)
        self.oval(cx - 0.44 * s, cy - 0.34 * s, 0.17 * s, 0.23 * s, paint)
        self.oval(cx, cy - 0.48 * s, 0.17 * s, 0.23 * s, paint)
        self.oval(cx + 0.44 * s, cy - 0.34 * s, 0.17 * s, 0.23 * s, paint)

    def blossom(self, cx, cy, r, petal_paint, core_paint):
        for k in range(5):
            a = math.radians(k * 72 - 90)
            self.disc(cx + 0.95 * r * math.cos(a),
                      cy + 0.95 * r * math.sin(a), 0.62 * r, petal_paint)
        self.disc(cx, cy, 0.68 * r, core_paint)

    def sky(self, top, bottom):
        """Vertical gradient, top colour blending into bottom colour."""
        for y in range(BIG):
            t = y / (BIG - 1)
            r = round(top[0] + (bottom[0] - top[0]) * t)
            g = round(top[1] + (bottom[1] - top[1]) * t)
            b = round(top[2] + (bottom[2] - top[2]) * t)
            self.span(y, 0, BIG - 1, bytes((r, g, b)))


# -------------------------------------------------------------------- scene
# Background dressing, kept faint so the puppy stays the focus.
BOKEH_DOTS = [(140, 170, 44), (885, 140, 36), (905, 830, 52), (115, 815, 38)]
HEARTS = [(150, 300, 26, "heart"), (880, 320, 20, "heart"),
          (840, 230, 14, "heart_light")]
PAWS = [(120, 880, 46), (895, 865, 34)]

# White dots on the bandana, as offsets from its top centre (512, 770).
BANDANA_DOTS = [(-82, 45), (82, 45), (-32, 85), (32, 85), (0, 125)]

# The three little tufts of fur on top of the head.
TUFTS = [[(440, 208), (455, 168), (472, 208)],
         [(496, 196), (512, 158), (528, 196)],
         [(552, 208), (569, 168), (584, 208)]]


def paint_backdrop(cv):
    """Warm gradient sky, glow halo, and faint background decorations."""
    p = PALETTE
    cv.sky(p["sky_top"], p["sky_bottom"])
    for radius, shade in HALO:
        cv.disc(512, 470, radius, paint_bytes(shade))
    for x, y, r in BOKEH_DOTS:
        cv.disc(x, y, r, paint_bytes(p["bokeh"]))
    for x, y, s, name in HEARTS:
        cv.heart_shape(x, y, s, paint_bytes(p[name]))
    for x, y, s in PAWS:
        cv.paw_print(x, y, s, paint_bytes(p["paw"]))


def paint_ears(cv):
    """Floppy ears behind the head, with a small flower on the left one."""
    p = PALETTE
    cv.tilted_oval(270, 520, 85, 200, 16, paint_bytes(p["ear"]))
    cv.tilted_oval(285, 530, 48, 140, 16, paint_bytes(p["ear_inner"]))
    cv.tilted_oval(754, 520, 85, 200, -16, paint_bytes(p["ear"]))
    cv.tilted_oval(739, 530, 48, 140, -16, paint_bytes(p["ear_inner"]))
    cv.blossom(225, 695, 15, paint_bytes(p["heart_light"]),
               paint_bytes(p["flower_core"]))


def paint_body(cv):
    """Chest and the red polka-dot bandana around the neck."""
    p = PALETTE
    cv.oval(512, 1090, 335, 265, paint_bytes(p["fur"]))
    cv.oval(512, 1030, 205, 175, paint_bytes(p["cream"]))
    cv.polygon([(330, 770), (694, 770), (512, 945)],
               paint_bytes(p["bandana"]))
    cv.disc(512, 782, 24, paint_bytes(p["bandana"]))
    for dx, dy in BANDANA_DOTS:
        cv.disc(512 + dx, 770 + dy, 8, paint_bytes(p["white"]))


def paint_head(cv):
    """Big round face, wide cheeks, chin, forehead tufts, cream muzzle."""
    p = PALETTE
    cv.disc(512, 480, 295, paint_bytes(p["fur"]))
    cv.disc(320, 630, 80, paint_bytes(p["fur"]))
    cv.disc(704, 630, 80, paint_bytes(p["fur"]))
    cv.disc(512, 700, 105, paint_bytes(p["fur"]))
    for tuft in TUFTS:
        cv.polygon(tuft, paint_bytes(p["fur"]))
    cv.oval(512, 645, 185, 120, paint_bytes(p["cream"]))
    cv.disc(435, 650, 72, paint_bytes(p["cream"]))
    cv.disc(589, 650, 72, paint_bytes(p["cream"]))


def paint_face(cv):
    """Blush, big glossy eyes and brows, nose, tongue, little 'w' mouth."""
    p = PALETTE
    cv.oval(332, 585, 40, 24, paint_bytes(p["blush"]))
    cv.oval(692, 585, 40, 24, paint_bytes(p["blush"]))
    cv.disc(402, 465, 50, paint_bytes(p["dark"]))
    cv.disc(622, 465, 50, paint_bytes(p["dark"]))
    cv.disc(386, 445, 15, paint_bytes(p["white"]))
    cv.disc(606, 445, 15, paint_bytes(p["white"]))
    cv.disc(418, 482, 6, paint_bytes(p["white"]))
    cv.disc(638, 482, 6, paint_bytes(p["white"]))
    cv.tilted_oval(402, 392, 40, 9, -8, paint_bytes(p["brow"]))
    cv.tilted_oval(622, 392, 40, 9, 8, paint_bytes(p["brow"]))
    cv.oval(512, 590, 48, 22, paint_bytes(p["nose"]))
    cv.polygon([(470, 590), (554, 590), (512, 626)],
               paint_bytes(p["nose"]))
    cv.disc(512, 626, 10, paint_bytes(p["nose"]))
    cv.oval(492, 582, 12, 7, paint_bytes(p["soft_white"]))
    cv.round_box(474, 652, 550, 748, 18, paint_bytes(p["tongue"]))
    cv.box(508, 668, 516, 740, paint_bytes(p["tongue_line"]))
    cv.curve((512, 630), (485, 665), (450, 650), 6.5,
             paint_bytes(p["mouth"]))
    cv.curve((512, 630), (539, 665), (574, 650), 6.5,
             paint_bytes(p["mouth"]))


def render():
    """Paint the whole scene onto a fresh canvas."""
    cv = Canvas()
    paint_backdrop(cv)
    paint_ears(cv)
    paint_body(cv)
    paint_head(cv)
    paint_face(cv)
    return cv


# -------------------------------------------------------------- downsample
def shrink(pixels):
    """Average each 2x2 block of the 2048 canvas down to 1024x1024."""
    out = bytearray(SIDE * SIDE * 3)
    for oy in range(SIDE):
        r0 = bytes(pixels[(2 * oy) * BIG * 3:(2 * oy + 1) * BIG * 3])
        r1 = bytes(pixels[(2 * oy + 1) * BIG * 3:(2 * oy + 2) * BIG * 3])
        o = oy * SIDE * 3
        for ox in range(SIDE):
            i = ox * 6
            out[o + ox * 3] = (r0[i] + r0[i + 3] + r1[i] + r1[i + 3]) // 4
            out[o + ox * 3 + 1] = (r0[i + 1] + r0[i + 4] +
                                   r1[i + 1] + r1[i + 4]) // 4
            out[o + ox * 3 + 2] = (r0[i + 2] + r0[i + 5] +
                                   r1[i + 2] + r1[i + 5]) // 4
    return out


# --------------------------------------------------------------------- png
def chunk(typ, data):
    return (struct.pack(">I", len(data)) + typ + data +
            struct.pack(">I", binascii.crc32(typ + data) & 0xFFFFFFFF))


def encode_png(img):
    raw = bytearray()
    row = SIDE * 3
    for y in range(SIDE):
        raw.append(0)
        raw += img[y * row:(y + 1) * row]
    ihdr = struct.pack(">IIBBBBB", SIDE, SIDE, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 6)) +
            chunk(b"IEND", b""))


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    data = encode_png(shrink(render().pixels))
    path = os.path.join(out_dir, "entry.png")
    with open(path, "wb") as f:
        f.write(data)
    os.chmod(path, 0o644)
    print("wrote %s (%d bytes)" % (path, len(data)))


if __name__ == "__main__":
    main()
