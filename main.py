#!/usr/bin/env python3
"""Corgi astronaut slurping ramen in zero gravity.

Pure-stdlib deterministic renderer: draws the whole scene with scanline
shapes at 2x supersampling, box-downsamples, and writes one PNG.
No randomness, no clock, no network, no external assets.
"""

import math
import os
import struct
import zlib

SS = 2            # supersampling factor
SIZE = 1024       # final image is SIZE x SIZE
W = SIZE * SS
H = SIZE * SS

# Palette -----------------------------------------------------------------
INK = (38, 32, 54)          # cartoon outline
WALL_TOP = (16, 24, 58)
WALL_BOT = (34, 48, 92)
PANEL = (26, 38, 78)
RIM = (168, 182, 205)
RIM_DARK = (96, 112, 142)
SPACE = (7, 10, 30)
EARTH = (52, 132, 220)
EARTH_DEEP = (28, 84, 178)
LAND = (74, 184, 110)
LAND_DRY = (214, 190, 116)
CLOUD = (245, 250, 255)
ORANGE = (238, 146, 58)
ORANGE_DARK = (205, 108, 36)
CREAM = (255, 243, 222)
WHITE = (250, 251, 253)
SUIT_SHADE = (205, 216, 235)
SUIT_LINE = (150, 166, 196)
PINK = (248, 150, 160)
TONGUE = (244, 110, 130)
NOODLE = (252, 214, 110)
NOODLE_DARK = (232, 178, 66)
BROTH = (196, 110, 44)
CUP_RED = (222, 62, 58)
CUP_DARK = (172, 38, 42)
WOOD = (146, 96, 52)
WOOD_DARK = (110, 68, 34)
TEAL = (44, 196, 190)
GOLD = (252, 196, 64)

canvas = bytearray(W * H * 3)
clip = None  # optional (cx, cy, r) in design coordinates


def blend(px, py, color, alpha):
    i = (py * W + px) * 3
    if alpha >= 255:
        canvas[i] = color[0]
        canvas[i + 1] = color[1]
        canvas[i + 2] = color[2]
    elif alpha > 0:
        inv = 255 - alpha
        canvas[i] = (color[0] * alpha + canvas[i] * inv) // 255
        canvas[i + 1] = (color[1] * alpha + canvas[i + 1] * inv) // 255
        canvas[i + 2] = (color[2] * alpha + canvas[i + 2] * inv) // 255


def hline(x0, x1, y, color, alpha=255):
    """Horizontal span in design coordinates (floats ok)."""
    py = int(round(y * SS))
    if py < 0 or py >= H:
        return
    a = int(round(x0 * SS))
    b = int(round(x1 * SS))
    if a > b:
        a, b = b, a
    if clip is not None:
        cx, cy, r = clip
        dy = y - cy
        if abs(dy) >= r:
            return
        half = math.sqrt(r * r - dy * dy)
        a = max(a, int(round((cx - half) * SS)))
        b = min(b, int(round((cx + half) * SS)))
    a = max(a, 0)
    b = min(b, W - 1)
    start = (py * W + a) * 3
    end = (py * W + b) * 3 + 3
    if alpha >= 255:
        canvas[start:end] = bytes(color) * (b - a + 1)
    else:
        # C-speed alpha blend: per-channel lookup tables via bytes.translate
        tables = _lut(color, alpha)
        seg = bytes(canvas[start:end])
        out = bytearray(len(seg))
        for ch in range(3):
            out[ch::3] = seg[ch::3].translate(tables[ch])
        canvas[start:end] = out


_LUTS = {}


def _lut(color, alpha):
    key = (color, alpha)
    if key not in _LUTS:
        inv = 255 - alpha
        _LUTS[key] = [bytes((color[ch] * alpha + v * inv) // 255
                            for v in range(256)) for ch in range(3)]
    return _LUTS[key]


def ellipse(cx, cy, rx, ry, color, alpha=255):
    steps = max(2, int(ry * SS))
    for s in range(-steps, steps + 1):
        y = cy + s / SS
        t = (y - cy) / ry
        if abs(t) > 1:
            continue
        half = rx * math.sqrt(1 - t * t)
        hline(cx - half, cx + half, y, color, alpha)


def circle(cx, cy, r, color, alpha=255):
    ellipse(cx, cy, r, r, color, alpha)


def rot_ellipse(cx, cy, rx, ry, deg, color, alpha=255):
    """Rotated ellipse via per-row quadratic solve."""
    th = math.radians(deg)
    c, s = math.cos(th), math.sin(th)
    ext = math.sqrt((rx * c) ** 2 + (ry * s) ** 2)
    ext_y = math.sqrt((rx * s) ** 2 + (ry * c) ** 2)
    # (x*c+y*s)^2/rx^2 + (-x*s+y*c)^2/ry^2 = 1  -> A x^2 + B x + C = 0
    a_coef = (c / rx) ** 2 + (s / ry) ** 2
    steps = max(2, int(ext_y * SS))
    for k in range(-steps, steps + 1):
        dy = k / SS
        b_coef = 2 * dy * (c * s / rx ** 2 - s * c / ry ** 2)
        c_coef = (dy * s / rx) ** 2 + (dy * c / ry) ** 2 - 1
        disc = b_coef * b_coef - 4 * a_coef * c_coef
        if disc < 0:
            continue
        root = math.sqrt(disc)
        x0 = cx + (-b_coef - root) / (2 * a_coef)
        x1 = cx + (-b_coef + root) / (2 * a_coef)
        hline(x0, x1, cy + dy, color, alpha)


def polygon(points, color, alpha=255):
    ys = [p[1] for p in points]
    y0, y1 = min(ys), max(ys)
    steps = max(2, int((y1 - y0) * SS))
    n = len(points)
    for k in range(steps + 1):
        y = y0 + k / SS
        xs = []
        for i in range(n):
            x_a, y_a = points[i]
            x_b, y_b = points[(i + 1) % n]
            if (y_a <= y < y_b) or (y_b <= y < y_a):
                xs.append(x_a + (y - y_a) * (x_b - x_a) / (y_b - y_a))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            hline(xs[i], xs[i + 1], y, color, alpha)


def thick_line(p0, p1, width, color, alpha=255):
    dist = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    steps = max(1, int(dist / max(1.5, width / 4)))
    for k in range(steps + 1):
        t = k / steps
        circle(p0[0] + (p1[0] - p0[0]) * t,
               p0[1] + (p1[1] - p0[1]) * t, width / 2, color, alpha)


def polyline(points, width, color, alpha=255, closed=False):
    seq = list(points) + ([points[0]] if closed else [])
    for i in range(len(seq) - 1):
        thick_line(seq[i], seq[i + 1], width, color, alpha)


def bezier(p0, p1, p2, p3, width, color, alpha=255):
    steps = 90
    prev = p0
    for k in range(1, steps + 1):
        t = k / steps
        u = 1 - t
        x = u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]
        thick_line(prev, (x, y), width, color, alpha)
        prev = (x, y)


def arc(cx, cy, r, a0, a1, width, color, alpha=255):
    steps = max(8, int(math.radians(abs(a1 - a0)) * r / max(2.0, width / 3)))
    prev = None
    for k in range(steps + 1):
        a = math.radians(a0 + (a1 - a0) * k / steps)
        p = (cx + r * math.cos(a), cy + r * math.sin(a))
        if prev is not None:
            thick_line(prev, p, width, color, alpha)
        prev = p


def ring(cx, cy, r, width, color, alpha=255):
    arc(cx, cy, r, 0, 360, width, color, alpha)


def rounded_rect(x, y, w, h, r, color, alpha=255):
    polygon([(x + r, y), (x + w - r, y), (x + w, y + r), (x + w, y + h - r),
             (x + w - r, y + h), (x + r, y + h), (x, y + h - r), (x, y + r)],
            color, alpha)
    for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                   (x + w - r, y + h - r), (x + r, y + h - r)):
        circle(cx, cy, r, color, alpha)


def outlined_ellipse(cx, cy, rx, ry, fill, line=7, alpha=255):
    ellipse(cx, cy, rx + line, ry + line, INK)
    ellipse(cx, cy, rx, ry, fill, alpha)


def star(cx, cy, r, color, alpha=255):
    pts = []
    for k in range(10):
        a = math.radians(-90 + k * 36)
        rad = r if k % 2 == 0 else r * 0.45
        pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
    polygon(pts, color, alpha)


# Tiny 5x7 bitmap font for the few words in the picture -------------------
FONT = {
    "S": ["01110", "10001", "10000", "01110", "00001", "10001", "01110"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "!": ["00100", "00100", "00100", "00100", "00100", "00000", "00100"],
    " ": ["00000"] * 7,
}


def text(x, y, word, scale, color):
    cx = x
    for ch in word:
        glyph = FONT[ch]
        for row_i, row in enumerate(glyph):
            for col_i, bit in enumerate(row):
                if bit == "1":
                    rounded_rect(cx + col_i * scale, y + row_i * scale,
                                 scale * 0.92, scale * 0.92, scale * 0.3, color)
        cx += scale * 6.4
    return cx - x


# Scene -------------------------------------------------------------------
def background():
    for py in range(H):
        t = py / H
        color = tuple(int(WALL_TOP[i] + (WALL_BOT[i] - WALL_TOP[i]) * t)
                      for i in range(3))
        start = py * W * 3
        canvas[start:start + W * 3] = bytes(color) * W
    # cabin wall panels
    for x in (128, 512, 896):
        polyline([(x, 0), (x, 1024)], 4, PANEL)
    for y in (256, 640, 896):
        polyline([(0, y), (1024, y)], 4, PANEL)
    for x in range(64, 1024, 128):
        for y in range(64, 1024, 192):
            circle(x, y, 6, RIM_DARK)
            circle(x - 2, y - 2, 2.5, RIM)
    # soft warm light pool behind the corgi
    ellipse(400, 520, 360, 380, (255, 214, 150), 13)
    ellipse(400, 520, 250, 270, (255, 226, 170), 13)


def window_and_earth():
    global clip
    cx, cy = 738, 292
    circle(cx + 10, cy + 14, 224, (8, 12, 34), 120)      # drop shadow
    circle(cx, cy, 222, RIM_DARK)
    circle(cx, cy, 210, RIM)
    circle(cx, cy, 196, (120, 138, 168))
    circle(cx, cy, 188, SPACE)
    clip = (cx, cy, 188)
    # stars (fixed table, deterministic)
    stars = [(590, 160, 3), (640, 120, 2.4), (700, 150, 2), (850, 130, 3),
             (900, 200, 2.4), (575, 250, 2.2), (905, 330, 2.6), (620, 430, 2),
             (880, 440, 3), (760, 115, 2.2), (660, 460, 2.4), (830, 470, 2)]
    for sx, sy, sr in stars:
        circle(sx, sy, sr, CLOUD)
        polyline([(sx - sr * 3, sy), (sx + sr * 3, sy)], 2, CLOUD, 110)
        polyline([(sx, sy - sr * 3), (sx, sy + sr * 3)], 2, CLOUD, 110)
    # Earth, low in the window so the corgi owns the left of frame
    ex, ey, er = 762, 392, 178
    circle(ex, ey, er + 10, (110, 200, 255), 90)          # atmosphere glow
    circle(ex, ey, er, EARTH)
    ellipse(ex - 40, ey - 70, 150, 90, (86, 168, 238), 130)
    # continents
    rot_ellipse(ex - 78, ey - 58, 62, 40, -24, LAND)
    rot_ellipse(ex - 30, ey - 18, 44, 30, 18, LAND)
    rot_ellipse(ex + 62, ey - 84, 58, 34, 12, LAND_DRY)
    rot_ellipse(ex + 96, ey - 30, 40, 52, -14, LAND)
    rot_ellipse(ex - 96, ey + 46, 48, 30, 20, LAND_DRY)
    rot_ellipse(ex + 28, ey + 66, 66, 34, -8, LAND)
    circle(ex - 128, ey - 6, 18, LAND)
    circle(ex + 130, ey + 58, 15, LAND_DRY)
    # cloud swirls
    for ccx, ccy, crx, cry, deg in ((ex - 60, ey - 96, 74, 16, -12),
                                     (ex + 40, ey - 44, 88, 18, 8),
                                     (ex - 20, ey + 22, 96, 20, -6),
                                     (ex + 84, ey + 96, 70, 15, 14),
                                     (ex - 110, ey + 84, 56, 13, -16)):
        rot_ellipse(ccx, ccy, crx, cry, deg, CLOUD, 205)
    # night side creeping from the lower right
    ellipse(ex + 128, ey + 96, 150, 150, (10, 18, 54), 105)
    arc(ex, ey, er - 4, 118, 292, 7, (170, 226, 255), 200)
    clip = None
    # rim bolts + glass glint
    for k in range(12):
        a = math.radians(k * 30 + 15)
        bx, by = cx + 203 * math.cos(a), cy + 203 * math.sin(a)
        circle(bx, by, 8, RIM_DARK)
        circle(bx - 2, by - 2, 3, CLOUD)
    arc(cx, cy, 168, 196, 252, 13, CLOUD, 90)
    arc(cx, cy, 150, 206, 240, 7, CLOUD, 70)


def control_panel():
    rounded_rect(48, 806, 236, 150, 20, (22, 32, 70))
    rounded_rect(48, 806, 236, 150, 20, INK, 0)  # no-op keeps order clear
    polyline([(48, 826), (48, 936), (68, 956), (264, 956), (284, 936),
              (284, 826), (264, 806), (68, 806), (48, 826)], 6, RIM_DARK)
    rounded_rect(70, 828, 118, 52, 10, (16, 60, 66))
    polyline([(80, 866), (104, 842), (126, 858), (148, 836), (178, 852)],
              5, TEAL)
    for i, col in enumerate((CUP_RED, GOLD, TEAL)):
        circle(222 + i * 0, 842 + i * 34, 13, col)
        circle(218, 838 + i * 34, 4, CLOUD, 180)
    for i in range(4):
        rounded_rect(72 + i * 34, 902, 24, 30, 6,
                     (70, 92, 140) if i % 2 else (92, 116, 168))


def tether():
    bezier((250, 700), (120, 760), (150, 620), (70, 660), 9, RIM_DARK)
    bezier((250, 700), (120, 760), (150, 620), (70, 660), 5, GOLD)
    circle(70, 660, 13, RIM)
    circle(70, 660, 7, RIM_DARK)


def backpack_and_tail():
    # life-support pack peeking behind the left shoulder
    rounded_rect(168, 520, 120, 230, 34, INK)
    rounded_rect(176, 528, 104, 214, 28, (222, 230, 244))
    rounded_rect(194, 552, 68, 84, 14, TEAL)
    circle(228, 594, 22, CLOUD)
    star(228, 594, 15, GOLD)
    for i in range(3):
        polyline([(196, 668 + i * 22), (260, 668 + i * 22)], 8, SUIT_LINE)
    circle(228, 530, 9, CUP_RED)
    # air hose curving up to the collar
    bezier((262, 540), (300, 470), (268, 430), (292, 486), 20, INK)
    bezier((262, 540), (300, 470), (268, 430), (292, 486), 13, RIM)
    # corgi tail nub wagging out of the suit's back
    rot_ellipse(212, 806, 52, 34, -32, INK)
    rot_ellipse(216, 802, 46, 29, -32, ORANGE)
    rot_ellipse(192, 816, 24, 17, -32, CREAM)


def legs():
    # left leg kicked down-left, right leg bent up: floating, not standing
    polyline([(322, 812), (262, 896)], 96, INK)
    polyline([(322, 812), (262, 896)], 82, WHITE)
    polyline([(322, 812), (262, 896)], 82, SUIT_SHADE, 90)
    rot_ellipse(244, 922, 62, 36, 24, INK)
    rot_ellipse(244, 920, 55, 30, 24, ORANGE)
    rot_ellipse(214, 934, 30, 18, 24, ORANGE_DARK)
    polyline([(470, 818), (548, 872)], 96, INK)
    polyline([(470, 818), (548, 872)], 82, WHITE)
    rot_ellipse(578, 880, 60, 35, -18, INK)
    rot_ellipse(578, 878, 53, 29, -18, ORANGE)
    rot_ellipse(606, 866, 28, 17, -18, ORANGE_DARK)
    # suit cuffs
    polyline([(288, 862), (252, 902)], 20, ORANGE)
    polyline([(520, 848), (562, 878)], 20, ORANGE)


def torso():
    rot_ellipse(398, 692, 196, 182, -6, INK)
    rot_ellipse(398, 688, 188, 174, -6, WHITE)
    rot_ellipse(462, 716, 128, 140, -6, SUIT_SHADE, 110)   # soft shading
    rot_ellipse(330, 622, 96, 92, -10, CLOUD, 160)         # key light
    # belly panel + zipper
    rot_ellipse(398, 726, 118, 112, -6, (238, 243, 250))
    polyline([(398, 566), (392, 800)], 7, SUIT_LINE)
    for i in range(6):
        polyline([(384, 596 + i * 34), (404, 596 + i * 34)], 5, SUIT_LINE)
    # chest control box with chunky buttons
    rounded_rect(300, 600, 118, 92, 16, INK)
    rounded_rect(306, 606, 106, 80, 12, (52, 68, 112))
    circle(336, 634, 15, CUP_RED)
    circle(374, 634, 15, TEAL)
    circle(331, 629, 5, CLOUD, 200)
    circle(369, 629, 5, CLOUD, 200)
    rounded_rect(322, 660, 72, 14, 7, GOLD)
    # mission patch: tiny Earth + paw
    circle(486, 622, 40, INK)
    circle(486, 622, 34, EARTH)
    rot_ellipse(472, 610, 16, 10, -20, LAND)
    rot_ellipse(500, 634, 14, 9, 16, LAND)
    arc(486, 622, 34, 0, 360, 5, GOLD)
    # name tag
    rounded_rect(452, 700, 104, 36, 10, INK)
    rounded_rect(457, 705, 94, 26, 8, GOLD)
    ellipse(482, 720, 11, 9, INK)
    for dx in (-14, -5, 5, 14):
        circle(482 + dx, 710, 4.5, INK)
    polyline([(508, 714), (540, 714)], 6, INK)
    polyline([(508, 726), (532, 726)], 6, INK)
    # belt
    arc(398, 692, 168, 24, 156, 30, ORANGE)
    rounded_rect(366, 826, 64, 40, 10, INK)
    rounded_rect(372, 832, 52, 28, 8, GOLD)
    star(398, 846, 13, INK)


def left_arm():
    # raised in a delighted wave
    bezier((268, 640), (186, 606), (142, 540), (146, 478), 92, INK)
    bezier((268, 640), (186, 606), (142, 540), (146, 478), 78, WHITE)
    bezier((252, 618), (190, 584), (156, 540), (156, 492), 30, SUIT_SHADE, 110)
    polyline([(128, 500), (166, 484)], 22, ORANGE)         # cuff
    outlined_ellipse(146, 448, 44, 50, ORANGE, 7)          # paw
    ellipse(146, 466, 26, 28, CREAM)
    for dx, dy in ((-24, -34), (0, -42), (24, -34)):
        circle(146 + dx, 448 + dy, 13, INK)
        circle(146 + dx, 448 + dy, 9, ORANGE)
    polyline([(132, 472), (132, 486)], 5, ORANGE_DARK)
    polyline([(160, 472), (160, 486)], 5, ORANGE_DARK)


def head():
    # ears first: tall corgi triangles with rounded tips
    for cx, tilt in ((272, -14), (508, 14)):
        rot_ellipse(cx, 252, 62, 118, tilt, INK)
        rot_ellipse(cx, 254, 54, 110, tilt, ORANGE)
        rot_ellipse(cx, 268, 30, 76, tilt, PINK)
        rot_ellipse(cx, 282, 17, 52, tilt, (252, 186, 190))
    # skull
    outlined_ellipse(390, 402, 172, 148, ORANGE, 8)
    ellipse(390, 402, 172, 148, ORANGE)
    rot_ellipse(300, 360, 80, 96, -18, ORANGE_DARK, 70)    # side shading
    rot_ellipse(492, 372, 62, 88, 16, (252, 178, 96), 120)  # warm rim
    # white blaze up the forehead
    rot_ellipse(390, 322, 52, 86, 0, CREAM)
    ellipse(390, 300, 40, 44, CREAM)
    # cream muzzle + cheeks
    ellipse(390, 468, 118, 86, CREAM)
    ellipse(300, 452, 52, 44, CREAM)
    ellipse(480, 452, 52, 44, CREAM)
    # raised delighted brows
    arc(322, 348, 34, 205, 318, 10, ORANGE_DARK)
    arc(458, 348, 34, 222, 335, 10, ORANGE_DARK)
    # cross-eyes following the runaway noodle down-right
    for ex in (322, 458):
        ellipse(ex, 392, 27, 34, INK)
        ellipse(ex, 392, 22, 29, (58, 40, 34))
        circle(ex + 12, 406, 10, (20, 14, 16))             # pupil low-right
        circle(ex + 16, 400, 4.5, CLOUD)
        circle(ex - 6, 380, 3.5, CLOUD, 220)
    # blush + freckles
    ellipse(282, 462, 34, 20, PINK, 150)
    ellipse(498, 462, 34, 20, PINK, 150)
    for fx, fy in ((330, 470), (348, 482), (438, 482), (454, 468)):
        circle(fx, fy, 3.4, ORANGE_DARK, 170)
    # nose
    rot_ellipse(390, 448, 34, 24, 0, INK)
    ellipse(378, 440, 13, 8, (110, 96, 120))
    # open slurping mouth, noodle lands here
    rot_ellipse(424, 512, 42, 34, 12, INK)
    rot_ellipse(424, 514, 35, 27, 12, (128, 40, 52))
    rot_ellipse(430, 530, 24, 14, 8, TONGUE)
    ellipse(414, 496, 16, 9, WHITE)                        # top teeth
    # smile creases
    arc(348, 492, 30, 18, 96, 7, ORANGE_DARK)
    arc(486, 478, 26, 60, 150, 7, ORANGE_DARK)
    # chin tuft
    polygon([(368, 544), (390, 574), (412, 544)], CREAM)


def helmet_open():
    # visor flipped up behind the ears, collar ring at the neck:
    # the helmet is OPEN, which is how the ramen gets in
    arc(390, 392, 216, 168, 372, 30, INK)
    arc(390, 392, 216, 168, 372, 20, (190, 228, 248), 120)
    arc(390, 392, 202, 196, 330, 9, CLOUD, 150)
    circle(178, 452, 17, RIM_DARK)                         # hinge bolts
    circle(602, 452, 17, RIM_DARK)
    circle(178, 452, 8, RIM)
    circle(602, 452, 8, RIM)
    # collar
    rot_ellipse(390, 582, 138, 34, 0, INK)
    rot_ellipse(390, 579, 130, 29, 0, RIM)
    rot_ellipse(390, 574, 116, 22, 0, (214, 226, 242))
    for dx in (-88, -44, 0, 44, 88):
        circle(390 + dx, 588, 6, RIM_DARK)


def right_arm_and_cup():
    # sleeve reaching out to the floating cup
    bezier((520, 660), (596, 640), (620, 612), (646, 626), 92, INK)
    bezier((520, 660), (596, 640), (620, 612), (646, 626), 78, WHITE)
    polyline([(612, 596), (636, 632)], 22, ORANGE)         # cuff
    # cup body, tilted as it drifts
    cup = [(612, 640), (782, 612), (756, 792), (640, 806)]
    polygon([(x, y + 8) for x, y in cup], INK)
    polygon(cup, WHITE)
    polygon([(622, 700), (772, 676), (764, 742), (632, 756)], CUP_RED)
    polygon([(632, 756), (764, 742), (756, 792), (640, 806)], CUP_DARK)
    polyline([(612, 640), (640, 806)], 7, INK)
    polyline([(782, 612), (756, 792)], 7, INK)
    polyline([(640, 806), (756, 792)], 7, INK)
    # label: star + RAMEN
    star(646, 714, 15, GOLD)
    text(666, 704, "RAMEN", 2.8, WHITE)
    # rim + broth surface
    rot_ellipse(697, 626, 92, 30, -9, INK)
    rot_ellipse(697, 624, 84, 24, -9, BROTH)
    rot_ellipse(680, 618, 52, 14, -9, (224, 148, 72))
    # noodle mound in the cup
    for cx, cy, rx in ((650, 612, 34), (696, 600, 40), (740, 610, 32),
                        (672, 592, 30), (720, 590, 28)):
        arc(cx, cy, rx, 180, 360, 11, NOODLE_DARK)
        arc(cx, cy - 3, rx, 180, 360, 7, NOODLE)
    # green onion + narutomaki in the broth
    for gx, gy in ((640, 622), (726, 630), (688, 636)):
        circle(gx, gy, 7, LAND)
        circle(gx, gy, 3.4, CREAM)
    circle(752, 618, 15, WHITE)
    arc(752, 618, 9, 0, 300, 5, PINK)
    arc(752, 618, 4.5, 40, 340, 4, PINK)
    # paw gripping the cup's left edge
    outlined_ellipse(622, 668, 40, 46, ORANGE, 7)
    ellipse(616, 686, 24, 26, CREAM)
    for dy in (-26, 0, 26):
        circle(592, 668 + dy, 12, INK)
        circle(592, 668 + dy, 8.5, ORANGE)
    polyline([(606, 650), (622, 656)], 5, ORANGE_DARK)
    polyline([(604, 682), (620, 686)], 5, ORANGE_DARK)


def chopsticks_and_noodles():
    # chopsticks pinching a lifted bundle above the cup
    for off in (0, 17):
        thick_line((566 + off, 520 - off), (706 + off // 2, 606), 13, WOOD_DARK)
        thick_line((566 + off, 520 - off), (706 + off // 2, 606), 8, WOOD)
    # the lifted bundle: strands sagging from the tips back to the cup
    for dx, sag in ((-26, 66), (-12, 84), (2, 92), (16, 80), (28, 60)):
        bezier((706 + dx // 3, 600), (692 + dx, 600 + sag),
               (700 + dx, 636 + sag // 2), (688 + dx, 640), 8, NOODLE_DARK)
        bezier((706 + dx // 3, 598), (692 + dx, 598 + sag),
               (700 + dx, 634 + sag // 2), (688 + dx, 638), 5, NOODLE)
    # THE runaway strand: escapes the bundle, loops right around the
    # open helmet like a scarf, and dives into the corgi's mouth
    path = [((700, 596), (646, 470), (612, 330), (520, 238)),
            ((520, 238), (430, 150), (300, 150), (222, 246)),
            ((222, 246), (150, 340), (168, 470), (262, 540)),
            ((262, 540), (340, 596), (392, 560), (420, 518))]
    for width, color in ((17, NOODLE_DARK), (11, NOODLE)):
        for seg in path:
            bezier(seg[0], seg[1], seg[2], seg[3], width, color)
    # a second thinner strand trailing the loop, for motion
    for seg in path[:2]:
        bezier((seg[0][0] + 16, seg[0][1] + 20), (seg[1][0] + 16, seg[1][1] + 20),
               (seg[2][0] + 16, seg[2][1] + 20), (seg[3][0] + 16, seg[3][1] + 20),
               6, NOODLE, 200)
    # noodle heart where the strand leaves the cup
    bezier((664, 566), (640, 532), (596, 544), (600, 578), 9, NOODLE_DARK)
    bezier((664, 566), (688, 532), (732, 544), (728, 578), 9, NOODLE_DARK)
    bezier((600, 578), (612, 612), (644, 626), (664, 640), 9, NOODLE_DARK)
    bezier((728, 578), (716, 612), (684, 626), (664, 640), 9, NOODLE_DARK)


def floating_bits():
    # broth droplets drifting in zero-g, each with a glint
    drops = [(566, 330, 15), (612, 430, 11), (540, 520, 9), (820, 560, 13),
             (862, 680, 10), (796, 846, 14), (668, 884, 10), (500, 920, 9),
             (330, 120, 10), (120, 300, 9), (900, 830, 9)]
    for dx, dy, dr in drops:
        circle(dx, dy, dr + 3, INK, 160)
        circle(dx, dy, dr, (240, 168, 76), 225)
        circle(dx - dr // 3, dy - dr // 3, max(2.5, dr / 3.4), CLOUD, 235)
    # seasoning packet tumbling away
    poly = [(842, 742), (916, 718), (934, 782), (860, 808)]
    polygon([(x, y + 6) for x, y in poly], INK)
    polygon(poly, TEAL)
    polygon([(850, 752), (910, 732), (918, 760), (858, 782)], GOLD)
    star(884, 758, 13, CUP_RED)
    # a narutomaki slice escaping upward
    circle(548, 196, 30, INK)
    circle(548, 196, 25, WHITE)
    arc(548, 196, 15, 0, 310, 7, PINK)
    arc(548, 196, 7, 60, 360, 6, PINK)
    # sparkles
    for sx, sy, sr in ((140, 150, 16), (884, 512, 14), (470, 96, 13),
                       (118, 560, 12), (930, 300, 12)):
        star(sx, sy, sr, GOLD, 235)
        circle(sx, sy, 3.5, CLOUD)


def speech_bubble():
    # SLURP! bubble top-left, tail pointing at the mouth
    polygon([(258, 196), (300, 262), (228, 218)], INK)
    polygon([(260, 192), (294, 254), (236, 212)], WHITE)
    rounded_rect(52, 74, 252, 128, 44, INK)
    rounded_rect(59, 81, 238, 114, 38, WHITE)
    text(88, 112, "SLURP!", 9.5, CUP_RED)


def vignette():
    for r, alpha in ((760, 26), (700, 22), (640, 18)):
        ring(512, 512, r, 130, (6, 8, 26), alpha)


def render():
    background()
    window_and_earth()
    control_panel()
    tether()
    backpack_and_tail()
    legs()
    torso()
    left_arm()
    head()
    helmet_open()
    right_arm_and_cup()
    chopsticks_and_noodles()
    floating_bits()
    speech_bubble()
    # box downsample SS x SS -> final pixels
    out = bytearray(SIZE * SIZE * 3)
    for y in range(SIZE):
        for x in range(SIZE):
            r = g = b = 0
            for dy in range(SS):
                base = ((y * SS + dy) * W + x * SS) * 3
                for dx in range(SS):
                    i = base + dx * 3
                    r += canvas[i]
                    g += canvas[i + 1]
                    b += canvas[i + 2]
            o = (y * SIZE + x) * 3
            n = SS * SS
            out[o] = r // n
            out[o + 1] = g // n
            out[o + 2] = b // n
    return bytes(out)


def write_png(path, pixels):
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    raw = bytearray()
    stride = SIZE * 3
    for y in range(SIZE):
        raw.append(0)
        raw += pixels[y * stride:(y + 1) * stride]
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("OUTPUT_DIR", "/output")
    try:
        os.makedirs(out_dir, exist_ok=True)
        probe = os.path.join(out_dir, ".probe")
        with open(probe, "wb") as fh:
            fh.write(b"ok")
        os.remove(probe)
    except OSError:
        out_dir = os.path.join(os.getcwd(), "output")
        os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path, render())
    print(f"wrote {path} ({size} bytes, {SIZE}x{SIZE})")


if __name__ == "__main__":
    main()
