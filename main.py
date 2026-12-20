#!/usr/bin/env python3
"""One image: Santa's reindeer caught napping on the job.

A self-contained, pure-stdlib programmatic illustration. Running it with no
arguments writes exactly one PNG (image.png) into MAKEFUN_OUTPUT_DIR
(falling back to /output, then the current directory). The picture is drawn
shape by shape on a supersampled canvas and box-downsampled, so the output
is byte-identical on every run.
"""

import math
import os
import random
import struct
import zlib

W = H = 1024          # final image size
SS = 2                # supersampling factor for antialiasing
CW, CH = W * SS, H * SS


# --------------------------------------------------------------------------
# Canvas: an RGB bytearray plus a small set of drawing primitives.
# All coordinates below are in final-image space; helpers scale by SS.
# --------------------------------------------------------------------------
class Canvas:
    def __init__(self):
        self.px = bytearray(CW * CH * 3)

    def blend(self, x, y, color, alpha=1.0):
        if 0 <= x < CW and 0 <= y < CH:
            i = (y * CW + x) * 3
            if alpha >= 1.0:
                self.px[i], self.px[i + 1], self.px[i + 2] = color
            elif alpha > 0.0:
                a = alpha
                b = 1.0 - a
                self.px[i] = int(color[0] * a + self.px[i] * b)
                self.px[i + 1] = int(color[1] * a + self.px[i + 1] * b)
                self.px[i + 2] = int(color[2] * a + self.px[i + 2] * b)

    def fill_all(self, color):
        row = bytes(color) * CW
        for y in range(CH):
            self.px[y * CW * 3:(y + 1) * CW * 3] = row

    def v_gradient(self, top, bottom, y0=0, y1=H):
        for yy in range(y0, y1):
            t = (yy - y0) / max(1, (y1 - y0 - 1))
            c = tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(3))
            row = bytes(c) * CW
            for y in range(yy * SS, (yy + 1) * SS):
                self.px[y * CW * 3:(y + 1) * CW * 3] = row

    def rect(self, x0, y0, x1, y1, color, alpha=1.0):
        for y in range(int(y0 * SS), int(y1 * SS)):
            for x in range(int(x0 * SS), int(x1 * SS)):
                self.blend(x, y, color, alpha)

    def polygon(self, pts, color, alpha=1.0):
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        for y in range(max(0, int(min(ys))), min(CH, int(max(ys)) + 1)):
            nodes = []
            n = len(pts)
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    nodes.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                for x in range(max(0, int(nodes[i])), min(CW, int(nodes[i + 1]) + 1)):
                    self.blend(x, y, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0, rot=0.0):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        r = max(rx, ry)
        cosr, sinr = math.cos(rot), math.sin(rot)
        for y in range(max(0, int(cy - r)), min(CH, int(cy + r) + 1)):
            for x in range(max(0, int(cx - r)), min(CW, int(cx + r) + 1)):
                dx, dy = x - cx, y - cy
                u = (dx * cosr + dy * sinr) / rx
                v = (-dx * sinr + dy * cosr) / ry
                if u * u + v * v <= 1.0:
                    self.blend(x, y, color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, alpha)

    def capsule(self, x0, y0, x1, y1, width, color, alpha=1.0):
        """A thick line segment with round caps."""
        x0, y0, x1, y1, w = x0 * SS, y0 * SS, x1 * SS, y1 * SS, width * SS / 2
        dx, dy = x1 - x0, y1 - y0
        length2 = dx * dx + dy * dy or 1.0
        for y in range(max(0, int(min(y0, y1) - w - 1)), min(CH, int(max(y0, y1) + w + 2))):
            for x in range(max(0, int(min(x0, x1) - w - 1)), min(CW, int(max(x0, x1) + w + 2))):
                t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / length2))
                px, py = x0 + t * dx, y0 + t * dy
                if (x - px) ** 2 + (y - py) ** 2 <= w * w:
                    self.blend(x, y, color, alpha)

    def polyline(self, pts, width, color, alpha=1.0):
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            self.capsule(x0, y0, x1, y1, width, color, alpha)

    def arc(self, cx, cy, r, a0, a1, width, color, alpha=1.0, ry=None):
        steps = max(8, int(abs(a1 - a0) * r / 4))
        pts = []
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            pts.append((cx + r * math.cos(a), cy + (ry or r) * math.sin(a)))
        self.polyline(pts, width, color, alpha)

    def downsample(self):
        """Box-downsample SSxSS blocks into final RGB rows."""
        out = bytearray(W * H * 3)
        src, stride = self.px, CW * 3
        for y in range(H):
            for x in range(W):
                r = g = b = 0
                for dy in range(SS):
                    base = (y * SS + dy) * stride + x * SS * 3
                    for dx in range(SS):
                        i = base + dx * 3
                        r += src[i]
                        g += src[i + 1]
                        b += src[i + 2]
                o = (y * W + x) * 3
                n = SS * SS
                out[o], out[o + 1], out[o + 2] = r // n, g // n, b // n
        return bytes(out)


def write_png(path, rgb):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + rgb[y * W * 3:(y + 1) * W * 3] for y in range(H))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    os.chmod(path, 0o644)


# --------------------------------------------------------------------------
# A tiny 5x7 bitmap font, just the glyphs the picture needs.
# --------------------------------------------------------------------------
FONT = {
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "D": ("11100", "10010", "10001", "10001", "10001", "10010", "11100"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "?": ("01110", "10001", "00001", "00010", "00100", "00000", "00100"),
    "!": ("00100", "00100", "00100", "00100", "00100", "00000", "00100"),
    " ": ("00000",) * 7,
}


def text_width(s, scale):
    return len(s) * 6 * scale - scale


def draw_text(cv, s, cx, cy, scale, color):
    x = cx - text_width(s, scale) / 2
    y = cy - 7 * scale / 2
    for ch in s:
        glyph = FONT[ch]
        for row, line in enumerate(glyph):
            for col, bit in enumerate(line):
                if bit == "1":
                    cv.rect(x + col * scale, y + row * scale,
                            x + (col + 1) * scale, y + (row + 1) * scale, color)
        x += 6 * scale


def draw_z(cv, cx, cy, size, color, width):
    """A sleepy 'Z' drawn as three strokes."""
    h = size / 2
    cv.polyline([(cx - h, cy - h), (cx + h, cy - h),
                 (cx - h, cy + h), (cx + h, cy + h)], width, color)


# Palette
INK = (38, 32, 54)
SNOW = (240, 246, 255)
SNOW_SHADE = (196, 214, 240)
RED = (196, 38, 44)
RED_DARK = (148, 26, 34)
GOLD = (242, 183, 64)
GREEN = (42, 128, 84)
BROWN = (140, 92, 52)
BROWN_DARK = (104, 64, 36)
TAN = (216, 172, 120)
CREAM = (250, 240, 214)
SKIN = (248, 196, 160)
WHITE = (255, 255, 255)


def roof_y(x):
    """Top edge of the sloped rooftop the scene sits on."""
    return 812 - 118 * x / W


def draw_scene(cv):
    rng = random.Random(20261220)

    # --- night sky -------------------------------------------------------
    cv.v_gradient((16, 22, 58), (74, 62, 118), 0, 760)
    cv.rect(0, 760, W, H, (74, 62, 118))
    for _ in range(240):
        x, y = rng.uniform(0, W), rng.uniform(0, 640)
        r = rng.choice((1.2, 1.6, 2.2, 3.0))
        cv.circle(x, y, r, WHITE, rng.uniform(0.35, 0.95))
    # a few sparkle stars
    for x, y in ((120, 300), (520, 120), (700, 210), (940, 90), (350, 420)):
        cv.capsule(x - 9, y, x + 9, y, 2.4, WHITE, 0.8)
        cv.capsule(x, y - 9, x, y + 9, 2.4, WHITE, 0.8)

    # moon with a sleepy face of its own
    for r, a in ((128, 0.05), (102, 0.08), (82, 0.12)):
        cv.circle(238, 158, r, (250, 238, 190), a)
    cv.circle(238, 158, 62, (250, 240, 198))
    cv.circle(214, 138, 11, (232, 216, 166))
    cv.circle(262, 182, 8, (232, 216, 166))
    cv.circle(252, 128, 6, (232, 216, 166))
    cv.arc(222, 160, 9, 0.15 * math.pi, 0.85 * math.pi, 3.4, (160, 138, 96))
    cv.arc(256, 160, 9, 0.15 * math.pi, 0.85 * math.pi, 3.4, (160, 138, 96))
    cv.arc(239, 182, 8, 0.1 * math.pi, 0.9 * math.pi, 3.4, (160, 138, 96))

    # --- distant rooftops ------------------------------------------------
    cv.polygon([(0, 700), (180, 640), (360, 700), (560, 630), (760, 700),
                (920, 645), (1024, 690), (1024, 820), (0, 820)], (44, 44, 86))
    for x, y in ((90, 720), (300, 730), (640, 715), (830, 725), (960, 740)):
        cv.rect(x, y, x + 16, y + 22, (255, 204, 110), 0.9)
        cv.capsule(x + 8, y, x + 8, y + 22, 2, (44, 44, 86))

    # --- the house and its snowy roof ------------------------------------
    cv.polygon([(0, roof_y(0)), (W, roof_y(W)), (W, H), (0, H)], (92, 58, 66))
    # shingle rows
    for i in range(1, 6):
        off = i * 42
        cv.polyline([(0, roof_y(0) + off), (W, roof_y(W) + off)], 5,
                    (70, 42, 52), 0.55)
    # snow blanket along the ridge, with soft drifts
    cv.polygon([(0, roof_y(0) - 6), (W, roof_y(W) - 6), (W, roof_y(W) + 52),
                (760, roof_y(760) + 66), (470, roof_y(470) + 48),
                (210, roof_y(210) + 68), (0, roof_y(0) + 50)], SNOW)
    cv.polygon([(0, roof_y(0) + 44), (210, roof_y(210) + 62),
                (470, roof_y(470) + 42), (760, roof_y(760) + 60),
                (W, roof_y(W) + 46), (W, roof_y(W) + 62),
                (760, roof_y(760) + 78), (470, roof_y(470) + 60),
                (210, roof_y(210) + 80), (0, roof_y(0) + 62)], SNOW_SHADE, 0.65)
    # icicles dripping from the snow blanket's edge
    for i in range(26):
        x = 18 + i * 40 + (12 if i % 2 else 0)
        y = roof_y(x) + 66
        cv.polygon([(x - 6, y), (x + 6, y), (x, y + 26 + (i % 3) * 9)],
                   (214, 234, 252), 0.85)
    # two warm windows low on the wall
    for wx in (120, 806):
        cv.rect(wx, 905, wx + 112, 1005, (255, 196, 96))
        cv.rect(wx, 905, wx + 112, 1005, (255, 226, 150), 0.35)
        cv.capsule(wx + 56, 905, wx + 56, 1005, 7, (92, 58, 66))
        cv.capsule(wx, 955, wx + 112, 955, 7, (92, 58, 66))
        cv.rect(wx - 8, 894, wx + 120, 908, SNOW)
        # a tiny tree silhouette in each window
        cv.polygon([(wx + 28, 990), (wx + 56, 928), (wx + 84, 990)], (52, 96, 66))
        cv.circle(wx + 56, 924, 6, GOLD)
    # a wreath between the windows
    cv.circle(524, 928, 52, (40, 104, 66))
    cv.circle(524, 928, 33, (92, 58, 66))
    for i in range(10):
        a = i * math.tau / 10
        cv.circle(524 + 43 * math.cos(a), 928 + 43 * math.sin(a), 6,
                  RED if i % 2 else GOLD)
    cv.polygon([(524, 976), (496, 1002), (524, 996)], RED)
    cv.polygon([(524, 976), (552, 1002), (524, 996)], RED)
    cv.circle(524, 978, 9, RED_DARK)
    # string of lights sagging along the eave
    pts = []
    for i in range(31):
        x = 24 + i * 33
        y = roof_y(x) + 96 + 13 * abs(math.sin(i * math.pi / 5))
        pts.append((x, y))
    cv.polyline(pts, 2.6, INK, 0.7)
    for i in range(15):
        x, y = pts[2 * i + 1]
        col = (RED, GOLD, (84, 200, 120), (96, 170, 255))[i % 4]
        cv.circle(x, y + 8, 13, col, 0.25)
        cv.circle(x, y + 8, 7, col)

    # chimney with lazy smoke curls
    cv.rect(58, 512, 164, 800, (128, 74, 70))
    for yy in range(545, 790, 36):
        cv.capsule(58, yy, 164, yy, 4, (104, 56, 54), 0.8)
    cv.rect(46, 492, 176, 522, (104, 56, 54))
    cv.rect(40, 478, 182, 498, SNOW)
    for cx, cy, r, a in ((104, 448, 20, 0.34), (84, 408, 27, 0.27),
                         (106, 360, 34, 0.21), (82, 306, 42, 0.15)):
        cv.circle(cx, cy, r, (226, 232, 248), a)

    # --- soft shadows on the snow ----------------------------------------
    cv.ellipse(310, roof_y(310) + 34, 215, 30, SNOW_SHADE, 0.8)
    cv.ellipse(575, roof_y(575) + 40, 235, 34, SNOW_SHADE, 0.8)
    cv.ellipse(885, roof_y(885) + 26, 95, 20, SNOW_SHADE, 0.8)

    # --- the sleigh, parked and waiting ----------------------------------
    # runners
    cv.polyline([(150, 742), (430, 712), (486, 700), (508, 664), (492, 640)],
                11, GOLD)
    cv.polyline([(168, 762), (420, 734)], 8, (196, 140, 44))
    for x in (215, 320, 420):
        cv.capsule(x, 726 - (x - 215) * 0.09, x - 6, 688 - (x - 215) * 0.09,
                   9, (196, 140, 44))
    # body
    cv.polygon([(168, 600), (452, 566), (478, 640), (440, 706), (230, 730),
                 (176, 690)], RED)
    cv.polygon([(168, 600), (452, 566), (466, 612), (190, 648)], RED_DARK, 0.55)
    cv.polyline([(168, 600), (452, 566)], 13, GOLD)
    cv.arc(452, 600, 34, -0.5 * math.pi, 0.75 * math.pi, 12, GOLD)
    cv.circle(486, 566, 13, GOLD)
    # toy sack and gifts peeking out
    cv.ellipse(296, 578, 96, 54, GREEN, rot=-0.08)
    cv.ellipse(296, 556, 68, 34, (54, 152, 100), rot=-0.08)
    cv.capsule(250, 532, 342, 522, 10, (30, 96, 62))
    for (gx, gy, s, col, rot) in ((214, 506, 54, (96, 140, 220), -0.18),
                                  (326, 496, 58, (232, 120, 170), 0.14),
                                  (272, 466, 46, GOLD, -0.06)):
        pts = []
        for dx, dy in ((-s/2, -s/2), (s/2, -s/2), (s/2, s/2), (-s/2, s/2)):
            pts.append((gx + dx * math.cos(rot) - dy * math.sin(rot),
                        gy + dx * math.sin(rot) + dy * math.cos(rot)))
        cv.polygon(pts, col)
        cv.capsule(gx - s/2 * math.cos(rot), gy - s/2 * math.sin(rot),
                   gx + s/2 * math.cos(rot), gy + s/2 * math.sin(rot), 8, WHITE)
        cv.capsule(gx + s/2 * math.sin(rot), gy - s/2 * math.cos(rot),
                   gx - s/2 * math.sin(rot), gy + s/2 * math.cos(rot), 8, WHITE)
    # a teddy bear riding along in the sack, also asleep
    cv.circle(352, 500, 8, TAN)
    cv.circle(380, 500, 8, TAN)
    cv.circle(366, 514, 16, TAN)
    cv.ellipse(366, 546, 20, 24, TAN)
    cv.ellipse(366, 520, 8, 6, CREAM)
    cv.arc(359, 512, 4.5, 0.1 * math.pi, 0.9 * math.pi, 2.4, INK)
    cv.arc(373, 512, 4.5, 0.1 * math.pi, 0.9 * math.pi, 2.4, INK)
    draw_z(cv, 396, 474, 20, (190, 220, 255), 5)
    # sack folds and a tied knot
    cv.arc(296, 584, 62, 0.25 * math.pi, 0.75 * math.pi, 5, (30, 96, 62), 0.7,
           ry=36)
    cv.circle(296, 530, 11, (30, 96, 62))
    cv.polyline([(296, 530), (276, 508)], 7, (30, 96, 62))
    cv.polyline([(296, 530), (318, 510)], 7, (30, 96, 62))
    # lantern hanging at the front, still lit
    cv.capsule(486, 566, 486, 596, 4, INK)
    cv.circle(486, 622, 34, (255, 210, 110), 0.30)
    cv.rect(470, 596, 502, 650, (70, 52, 40))
    cv.rect(477, 604, 495, 642, (255, 214, 120))
    cv.circle(486, 623, 8, (255, 244, 200))

    # harness traces from sleigh to the sleeper (slack, of course)
    cv.polyline([(452, 620), (540, 652), (628, 648)], 7, (90, 54, 34))
    cv.polyline([(446, 668), (536, 700), (620, 694)], 7, (90, 54, 34))

    # --- the reindeer, fast asleep in harness ----------------------------
    # far legs sprawled in the snow behind the body
    cv.capsule(500, 720, 572, 756, 30, BROWN_DARK)
    cv.ellipse(586, 760, 22, 13, INK, rot=0.2)
    # body, sprawled on its side, belly rising and falling
    cv.ellipse(548, 664, 176, 90, BROWN, rot=-0.06)
    cv.ellipse(566, 698, 126, 54, TAN, rot=-0.06)      # belly
    cv.ellipse(470, 618, 62, 30, (156, 106, 62), rot=-0.25)  # shoulder shading
    cv.circle(398, 642, 19, CREAM)                     # tail puff
    cv.circle(390, 626, 12, CREAM)
    # one hind leg kicked up in the air, hoof twitching in a dream gallop
    cv.capsule(446, 650, 392, 566, 30, BROWN)
    cv.capsule(392, 566, 424, 510, 26, BROWN)
    cv.ellipse(432, 502, 24, 14, INK, rot=0.55)
    cv.arc(466, 482, 20, 3.4, 5.2, 4, WHITE, 0.65)
    # a plaid blanket draped over the back, wavy hem with fringe
    cv.polygon([(424, 622), (462, 596), (522, 584), (578, 594), (604, 640),
                (596, 688), (556, 714), (516, 700), (478, 718), (442, 700),
                (426, 662)], (44, 110, 96))
    for i in range(3):
        cv.polyline([(442, 638 + i * 24), (592, 632 + i * 24)], 5,
                    (232, 196, 96), 0.55)
    for i in range(3):
        cv.polyline([(488 + i * 38, 596), (482 + i * 38, 700)], 5,
                    (232, 196, 96), 0.4)
    cv.polyline([(424, 622), (462, 596), (522, 584), (578, 594)], 9,
                (232, 196, 96))
    for fx, fy in ((478, 718), (516, 700), (556, 714)):
        cv.capsule(fx, fy, fx - 3, fy + 18, 5, (232, 196, 96))
    # front leg stretched out along the snow, the other folded under the chin
    cv.capsule(622, 706, 728, 732, 31, BROWN)
    cv.ellipse(744, 734, 24, 14, BROWN_DARK, rot=0.15)
    cv.capsule(636, 668, 700, 700, 28, BROWN)
    cv.ellipse(712, 704, 21, 13, BROWN_DARK, rot=0.3)
    # harness strap with bells, gone slack
    cv.arc(600, 664, 84, -1.25, 1.25, 17, RED, ry=90)
    for bx, by in ((642, 592), (670, 640), (670, 696), (638, 740)):
        cv.circle(bx, by, 13, GOLD)
        cv.capsule(bx - 8, by + 5, bx + 8, by + 5, 3, (160, 110, 30))
    # slack traces lying over the blanket, back to the sleigh
    cv.polyline([(452, 620), (528, 648), (612, 640)], 6, (90, 54, 34), 0.9)
    # neck and head resting on a gift-box pillow
    cv.capsule(656, 640, 716, 624, 60, BROWN)
    cv.polygon([(676, 676), (796, 664), (802, 734), (682, 746)], (96, 140, 220))
    cv.capsule(680, 710, 800, 698, 10, WHITE)
    cv.capsule(738, 670, 742, 740, 10, WHITE)
    # antlers spread wide above the pillow
    for bx, by, flip in ((706, 572, -1), (664, 584, 1)):
        cv.polyline([(bx, by), (bx - 22 * flip, by - 66),
                     (bx - 10 * flip, by - 128)], 13, (206, 168, 110))
        cv.capsule(bx - 16 * flip, by - 46, bx - 58 * flip, by - 80, 10,
                   (206, 168, 110))
        cv.capsule(bx - 14 * flip, by - 92, bx + 28 * flip, by - 122, 10,
                   (206, 168, 110))
        cv.capsule(bx - 20 * flip, by - 66, bx - 52 * flip, by - 52, 9,
                   (206, 168, 110))
    cv.ellipse(724, 616, 72, 54, BROWN, rot=0.22)      # head
    cv.ellipse(778, 644, 43, 31, TAN, rot=0.22)        # muzzle
    cv.ellipse(672, 596, 26, 14, BROWN_DARK, rot=-0.7)  # ear flopped down
    cv.ellipse(674, 598, 15, 7, (232, 170, 170), rot=-0.7)
    # closed, contented eye; tongue out; glowing red nose
    cv.arc(726, 610, 15, 0.08 * math.pi, 0.92 * math.pi, 5.5, INK)
    cv.ellipse(794, 672, 15, 9, (240, 130, 150), rot=0.5)
    for r, a in ((44, 0.16), (30, 0.22)):
        cv.circle(814, 634, r, (255, 90, 80), a)
    cv.circle(814, 634, 19, (226, 44, 44))
    cv.circle(807, 627, 6, (255, 170, 160))
    # a half-eaten carrot dropped by the muzzle
    cv.polygon([(800, 724), (852, 708), (806, 746)], (240, 128, 48))
    cv.polyline([(804, 726), (782, 708)], 6, GREEN)
    cv.polyline([(806, 730), (788, 736)], 6, GREEN)
    # snore puffs drifting from the nose, and rising Zzz
    for cx, cy, r, a in ((838, 612, 10, 0.45), (856, 592, 14, 0.32)):
        cv.circle(cx, cy, r, WHITE, a)
    draw_z(cv, 722, 494, 32, (190, 220, 255), 8)
    draw_z(cv, 662, 436, 46, (190, 220, 255), 10)
    draw_z(cv, 614, 356, 64, (190, 220, 255), 13)

    # dream bubble: carrots, obviously
    for cx, cy, r in ((618, 302, 12), (578, 270, 18), (532, 240, 26)):
        cv.circle(cx, cy, r, WHITE, 0.92)
    cv.ellipse(430, 196, 118, 74, WHITE, 0.96)
    cv.circle(348, 222, 44, WHITE, 0.96)
    cv.circle(512, 222, 46, WHITE, 0.96)
    cv.circle(430, 140, 48, WHITE, 0.96)
    for cx, cy, s, rot in ((388, 202, 1.0, -0.5), (448, 184, 1.15, 0.3),
                           (490, 228, 0.8, 0.85)):
        tip = (cx + 52 * s * math.sin(rot), cy + 52 * s * math.cos(rot))
        left = (cx - 17 * s * math.cos(rot), cy + 17 * s * math.sin(rot))
        right = (cx + 17 * s * math.cos(rot), cy - 17 * s * math.sin(rot))
        cv.polygon([left, right, tip], (240, 128, 48))
        for d in (-0.5, 0.0, 0.5):
            cv.capsule(cx, cy, cx + 34 * s * math.sin(rot + d),
                       cy - 34 * s * math.cos(rot + d), 7, GREEN)

    # --- Santa, discovering the situation --------------------------------
    sx = 902
    # tapping boot (toe up, motion arcs) and planted boot
    cv.polygon([(sx - 58, 700), (sx - 6, 700), (sx - 2, 664), (sx - 52, 664)],
               INK)
    cv.ellipse(sx - 66, 694, 26, 13, INK, rot=-0.35)
    cv.arc(sx - 88, 676, 26, 2.6, 4.2, 4.5, WHITE, 0.85)
    cv.arc(sx - 96, 664, 38, 2.7, 4.1, 4.5, WHITE, 0.6)
    cv.polygon([(sx + 14, 706), (sx + 66, 706), (sx + 62, 668), (sx + 18, 668)],
               INK)
    cv.ellipse(sx + 74, 700, 26, 13, INK)
    # legs and round belly
    cv.capsule(sx - 30, 668, sx - 26, 596, 44, RED)
    cv.capsule(sx + 38, 668, sx + 34, 596, 44, RED)
    cv.ellipse(sx, 540, 86, 104, RED)
    cv.polygon([(sx - 80, 566), (sx + 80, 566), (sx + 72, 606),
                (sx - 72, 606)], INK)                   # belt
    cv.rect(sx - 24, 560, sx + 24, 612, GOLD)
    cv.rect(sx - 13, 571, sx + 13, 601, INK)
    cv.capsule(sx, 452, sx, 566, 16, WHITE)            # fur trim
    # the naughty-or-nice list, trailing from his pocket into the snow
    cv.polygon([(sx + 62, 600), (sx + 104, 612), (sx + 96, 712),
                (sx + 56, 700)], CREAM)
    for i in range(5):
        cv.capsule(sx + 66, 622 + i * 18, sx + 94, 628 + i * 18, 3.4,
                   (150, 130, 100))
    # arms akimbo, hands on hips
    cv.polyline([(sx - 70, 486), (sx - 122, 548), (sx - 76, 596)], 40, RED)
    cv.polyline([(sx + 70, 486), (sx + 116, 548), (sx + 76, 596)], 40, RED)
    cv.circle(sx - 76, 598, 21, WHITE)
    cv.circle(sx + 76, 598, 21, WHITE)
    # head, beard, hat
    cv.circle(sx, 392, 58, SKIN)
    cv.ellipse(sx - 58, 398, 15, 20, SKIN)
    cv.ellipse(sx + 58, 398, 15, 20, SKIN)
    cv.polygon([(sx - 62, 404), (sx + 62, 404), (sx + 40, 512), (sx, 548),
                (sx - 40, 512)], WHITE)
    cv.ellipse(sx, 430, 56, 44, WHITE)
    cv.circle(sx - 34, 420, 15, (248, 170, 150), 0.75)  # cheeks
    cv.circle(sx + 34, 420, 15, (248, 170, 150), 0.75)
    cv.circle(sx, 410, 13, (240, 150, 130))             # nose
    cv.ellipse(sx, 446, 17, 8, (150, 70, 70))           # flat, unimpressed mouth
    # eyes glancing down at the sleeper, one brow raised
    for ex in (sx - 26, sx + 26):
        cv.circle(ex, 386, 11, WHITE)
        cv.circle(ex - 5, 390, 5.5, INK)
    cv.capsule(sx - 40, 362, sx - 14, 368, 7, WHITE)
    cv.capsule(sx + 14, 356, sx + 40, 362, 7, WHITE)
    cv.polygon([(sx - 64, 352), (sx + 64, 352), (sx + 30, 268), (sx - 6, 252),
                (sx - 44, 300)], RED)
    cv.capsule(sx - 6, 252, sx + 52, 300, 30, RED)
    cv.circle(sx + 60, 312, 19, WHITE)
    cv.rect(sx - 68, 338, sx + 68, 368, WHITE)
    cv.ellipse(sx - 68, 353, 12, 15, WHITE)
    cv.ellipse(sx + 68, 353, 12, 15, WHITE)

    # Santa's speech bubble
    cv.polygon([(812, 240), (856, 302), (878, 234)], WHITE)
    cv.ellipse(798, 172, 168, 74, WHITE)
    cv.circle(682, 198, 48, WHITE)
    cv.circle(914, 198, 48, WHITE)
    cv.circle(798, 114, 52, WHITE)
    draw_text(cv, "RUDOLPH?!", 798, 174, 5.4, INK)

    # --- a little sign planted in the snow, foreground -------------------
    cv.capsule(652, 916, 646, 976, 9, (104, 70, 44))
    cv.polygon([(536, 826), (768, 814), (772, 918), (540, 932)], (150, 104, 62))
    cv.polygon([(550, 838), (754, 827), (757, 906), (554, 919)], CREAM)
    draw_text(cv, "5 MORE", 653, 862, 4.4, (120, 60, 40))
    draw_text(cv, "MINUTES", 653, 896, 4.4, (120, 60, 40))

    # alarm clock in the snow, snoozed one too many times
    cv.circle(452, 838, 40, RED)
    cv.circle(452, 838, 31, CREAM)
    cv.circle(424, 800, 13, GOLD)
    cv.circle(480, 800, 13, GOLD)
    cv.capsule(452, 838, 452, 814, 5, INK)
    cv.capsule(452, 838, 472, 848, 5, INK)
    cv.circle(452, 838, 5, INK)
    for a in range(12):
        ang = a * math.pi / 6
        cv.circle(452 + 25 * math.cos(ang), 838 + 25 * math.sin(ang), 2.6, INK)
    cv.arc(452, 838, 52, 3.6, 5.6, 4, WHITE, 0.7)

    # footprints in the snow and a dusting of falling snow
    for x, y, rot in ((806, 760, 0.4), (762, 788, 0.4), (820, 812, 0.4),
                      (300, 852, -0.3), (356, 878, -0.3)):
        cv.ellipse(x, y, 17, 9, SNOW_SHADE, 0.75, rot=rot)
    for _ in range(170):
        x, y = rng.uniform(0, W), rng.uniform(0, H)
        cv.circle(x, y, rng.choice((1.6, 2.4, 3.4)), WHITE, rng.uniform(0.25, 0.8))


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or (
        "/output" if os.path.isdir("/output") else ".")
    os.makedirs(out_dir, exist_ok=True)
    cv = Canvas()
    draw_scene(cv)
    write_png(os.path.join(out_dir, "image.png"), cv.downsample())


if __name__ == "__main__":
    main()
