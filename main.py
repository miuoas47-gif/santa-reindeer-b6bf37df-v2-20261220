#!/usr/bin/env python3
"""One wordless picture: Santa's reindeer caught napping on Christmas Eve.

Pure standard library. A small flat-illustration rasterizer draws the scene
into an RGB buffer, which is then encoded as a PNG by hand (zlib + struct),
so the entry runs anywhere Python 3 does, with no imaging packages.
Deterministic: every star and snowflake comes from a fixed-seed generator.
"""

import math
import os
import struct
import zlib

W = H = 1024
buf = bytearray(W * H * 3)


def blend(x, y, color, a):
    if a <= 0.0 or x < 0 or y < 0 or x >= W or y >= H:
        return
    i = (y * W + x) * 3
    if a >= 1.0:
        buf[i], buf[i + 1], buf[i + 2] = color
    else:
        buf[i] = int(buf[i] + (color[0] - buf[i]) * a)
        buf[i + 1] = int(buf[i + 1] + (color[1] - buf[i + 1]) * a)
        buf[i + 2] = int(buf[i + 2] + (color[2] - buf[i + 2]) * a)


def cover(d):
    """Anti-alias coverage from a signed distance (negative = inside)."""
    return max(0.0, min(1.0, 0.5 - d))


def ellipse(cx, cy, rx, ry, color, a=1.0, rot=0.0):
    cr, sr = math.cos(rot), math.sin(rot)
    reach = max(rx, ry) + 2
    x0, x1 = int(cx - reach), int(cx + reach) + 1
    y0, y1 = int(cy - reach), int(cy + reach) + 1
    for y in range(max(0, y0), min(H, y1)):
        for x in range(max(0, x0), min(W, x1)):
            dx, dy = x - cx, y - cy
            u = (dx * cr + dy * sr) / rx
            v = (-dx * sr + dy * cr) / ry
            q = u * u + v * v
            if q < 1.2:
                d = (math.sqrt(q) - 1.0) * min(rx, ry)
                blend(x, y, color, a * cover(d))


def circle(cx, cy, r, color, a=1.0):
    ellipse(cx, cy, r, r, color, a)


def capsule(x1, y1, x2, y2, r, color, a=1.0):
    pad = r + 2
    x0, x1b = int(min(x1, x2) - pad), int(max(x1, x2) + pad) + 1
    y0, y1b = int(min(y1, y2) - pad), int(max(y1, y2) + pad) + 1
    vx, vy = x2 - x1, y2 - y1
    vv = vx * vx + vy * vy or 1.0
    for y in range(max(0, y0), min(H, y1b)):
        for x in range(max(0, x0), min(W, x1b)):
            t = max(0.0, min(1.0, ((x - x1) * vx + (y - y1) * vy) / vv))
            d = math.hypot(x - (x1 + t * vx), y - (y1 + t * vy)) - r
            if d < 1.0:
                blend(x, y, color, a * cover(d))


def polyline(points, r, color, a=1.0):
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        capsule(x1, y1, x2, y2, r, color, a)


def arc(cx, cy, r, a0, a1, width, color, a=1.0):
    steps = max(8, int(abs(a1 - a0) * r / 3))
    pts = [(cx + r * math.cos(a0 + (a1 - a0) * i / steps),
            cy + r * math.sin(a0 + (a1 - a0) * i / steps))
           for i in range(steps + 1)]
    polyline(pts, width / 2.0, color, a)


def polygon(points, color, a=1.0):
    ys = [p[1] for p in points]
    for y in range(max(0, int(min(ys))), min(H, int(max(ys)) + 1)):
        nodes = []
        for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
            if (y1 <= y < y2) or (y2 <= y < y1):
                nodes.append(x1 + (y - y1) / (y2 - y1) * (x2 - x1))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            for x in range(max(0, int(nodes[i])), min(W, int(nodes[i + 1]) + 1)):
                blend(x, y, color, a)


def rounded_box(x, y, w, h, r, color, a=1.0):
    polygon([(x + r, y), (x + w - r, y), (x + w, y + r), (x + w, y + h - r),
              (x + w - r, y + h), (x + r, y + h), (x, y + r), (x, y + r)],
             color, a)
    for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                   (x + r, y + h - r), (x + w - r, y + h - r)):
        circle(cx, cy, r, color, a)


class Rng:
    """Tiny deterministic generator so runs are byte-identical."""

    def __init__(self, seed):
        self.s = seed

    def next(self):
        self.s = (self.s * 1103515245 + 12345) & 0x7FFFFFFF
        return self.s / 0x7FFFFFFF


# Palette -----------------------------------------------------------------
SKY_TOP = (10, 24, 56)
SKY_LOW = (46, 78, 128)
MOON = (250, 238, 200)
PINE = (18, 58, 62)
PINE_DARK = (12, 42, 50)
SNOW = (226, 238, 250)
SNOW_SHADE = (178, 205, 235)
BROWN = (146, 92, 58)
BROWN_DARK = (110, 66, 40)
CREAM = (244, 222, 190)
ANTLER = (214, 182, 140)
RED = (196, 40, 44)
RED_DARK = (150, 28, 36)
GREEN = (38, 120, 74)
GOLD = (240, 188, 74)
INK = (42, 28, 24)


def sky_and_ground(rng):
    for y in range(H):
        if y < 660:
            t = y / 660.0
            row = tuple(int(SKY_TOP[i] + (SKY_LOW[i] - SKY_TOP[i]) * t)
                        for i in range(3))
        else:
            t = (y - 660) / (H - 660)
            row = tuple(int(SNOW[i] + (SNOW_SHADE[i] - SNOW[i]) * t * 0.55)
                        for i in range(3))
        buf[y * W * 3:(y + 1) * W * 3] = bytes(row) * W
    # Stars, kept out of the moon's corner glow.
    for _ in range(170):
        x, y = rng.next() * W, rng.next() * 560
        r = 1.2 + rng.next() * 2.2
        circle(x, y, r, (255, 250, 225), 0.35 + rng.next() * 0.6)
    # Moon with a soft halo, upper right. Halo rings are tinted toward
    # the sky colour so they glow instead of reading as grey discs.
    for r, tint in ((158, (38, 58, 100)), (120, (52, 72, 114)),
                    (92, (74, 92, 128))):
        circle(852, 148, r, tint)
    circle(852, 148, 66, MOON)
    circle(828, 128, 12, (232, 216, 172), 0.7)
    circle(876, 172, 9, (232, 216, 172), 0.6)
    circle(862, 112, 7, (232, 216, 172), 0.5)
    # Distant snowy ridge behind the trees.
    polygon([(0, 660), (0, 590), (180, 548), (380, 592), (560, 552),
             (760, 596), (1024, 560), (1024, 660)], (96, 128, 172), 0.85)
    polygon([(0, 660), (0, 624), (240, 592), (520, 626), (800, 600),
             (1024, 626), (1024, 660)], (150, 182, 216), 0.9)
    # Snow drifts.
    ellipse(150, 1010, 330, 90, (240, 247, 253))
    ellipse(880, 1024, 360, 110, (236, 245, 252))
    ellipse(520, 980, 420, 80, (232, 242, 251), 0.8)


def pine(cx, base, height, color):
    w = height * 0.34
    polygon([(cx - 9, base), (cx + 9, base), (cx + 6, base - height * 0.16),
              (cx - 6, base - height * 0.16)], (74, 50, 36))
    for i, frac in enumerate((1.0, 0.78, 0.55)):
        tier_base = base - height * (0.10 + 0.27 * i)
        tier_top = tier_base - height * 0.42
        polygon([(cx - w * frac, tier_base), (cx + w * frac, tier_base),
                 (cx, tier_top)], color)
        # Snow resting on each tier's shoulders.
        polygon([(cx - w * frac * 0.62, tier_base - height * 0.10),
                 (cx, tier_top + height * 0.05),
                 (cx + w * frac * 0.62, tier_base - height * 0.10),
                 (cx, tier_base - height * 0.16)], SNOW, 0.75)


def present(x, y, w, h, box, ribbon):
    rounded_box(x, y, w, h, 7, box)
    polygon([(x + w / 2 - 7, y), (x + w / 2 + 7, y),
             (x + w / 2 + 7, y + h), (x + w / 2 - 7, y + h)], ribbon)
    polygon([(x, y + h / 2 - 6), (x + w, y + h / 2 - 6),
             (x + w, y + h / 2 + 6), (x, y + h / 2 + 6)], ribbon)
    ellipse(x + w / 2 - 13, y - 6, 15, 8, ribbon, rot=-0.5)
    ellipse(x + w / 2 + 13, y - 6, 15, 8, ribbon, rot=0.5)


def sleigh():
    # Waiting behind the reindeer, right of frame, loaded and ready.
    ellipse(800, 750, 224, 34, (140, 172, 212), 0.55)          # shadow
    ellipse(700, 756, 150, 26, (255, 214, 150), 0.35)          # lantern pool
    # A little Christmas tree riding along, baubles and all.
    pine(934, 580, 210, PINE)
    for bx, by, c in ((920, 500, RED), (948, 528, GOLD), (928, 552, GOLD),
                      (952, 486, (120, 180, 240))):
        circle(bx, by, 8, c)
    circle(934, 372, 10, GOLD)
    # Presents piled high.
    present(692, 468, 108, 96, GREEN, GOLD)
    present(800, 448, 116, 112, (64, 96, 168), (240, 220, 160))
    present(740, 388, 98, 86, (150, 64, 130), GOLD)
    # Body: deep red, upturned at the front, gold trim along the rim.
    polygon([(640, 540), (700, 574), (968, 574), (940, 676), (706, 692),
             (652, 624)], RED)
    polyline([(640, 540), (700, 574), (968, 574)], 12, GOLD)
    polyline([(668, 636), (720, 664), (932, 652)], 7, RED_DARK)
    arc(664, 586, 40, math.pi * 0.55, math.pi * 2.05, 16, GOLD)
    circle(640, 540, 14, GOLD)
    # Runners curling up at the front, and their struts.
    polyline([(606, 690), (640, 726), (720, 742), (920, 742), (986, 714)],
             11, GOLD)
    capsule(712, 688, 718, 736, 8, (120, 84, 40))
    capsule(884, 680, 894, 736, 8, (120, 84, 40))
    # Lantern hanging at the front, still lit for a driver who is asleep.
    # Warm-tinted rings, strongest at the glass, so the glow stays amber.
    for r, tint in ((88, (66, 70, 94)), (60, (112, 94, 84)),
                    (40, (176, 132, 84))):
        circle(638, 492, r, tint, 0.5)
    # Bracket arm reaching out from the sleigh's front scroll.
    polyline([(676, 556), (668, 492), (644, 462)], 6, (90, 64, 44))
    capsule(644, 462, 639, 470, 5, INK)
    rounded_box(617, 468, 44, 58, 8, (70, 52, 40))
    rounded_box(624, 476, 30, 42, 6, (255, 214, 120))
    circle(639, 497, 10, (255, 246, 206))


def gift_sack_pillow():
    # The toy sack, pressed into service as a pillow: big, squashed flat
    # under the head, bulging out to the left where it stays readable.
    ellipse(238, 884, 196, 44, (140, 172, 212), 0.5)
    ellipse(232, 788, 186, 112, GREEN)
    ellipse(232, 824, 186, 82, (30, 100, 62))
    ellipse(150, 756, 84, 66, (48, 138, 86))                    # squash bulge
    # Presents spilling from the open top, clear of the head.
    present(28, 624, 82, 72, RED, GOLD)
    present(96, 596, 66, 58, (64, 96, 168), (240, 220, 160))
    ellipse(196, 700, 118, 36, (48, 138, 86))
    capsule(96, 720, 300, 720, 8, GOLD)                         # tie rope
    circle(104, 728, 12, GOLD)                                  # rope knot
    # A plate of cookies and a carrot, left out and already forgotten.
    ellipse(128, 938, 78, 20, (240, 244, 248))
    ellipse(128, 932, 64, 16, (206, 220, 236))
    for cx, cy in ((98, 926), (136, 920), (120, 938)):
        circle(cx, cy, 17, (196, 140, 84))
        circle(cx - 5, cy - 4, 3, (90, 56, 34))
        circle(cx + 6, cy + 5, 3, (90, 56, 34))
    polygon([(176, 946), (242, 966), (178, 964)], (232, 120, 44))
    polyline([(178, 952), (150, 934)], 7, GREEN)
    polyline([(180, 958), (154, 952)], 7, GREEN)


def reindeer():
    ellipse(500, 872, 320, 46, (140, 172, 212), 0.55)          # shadow
    # Tail, a cream puff poking up at the far end.
    circle(744, 594, 34, CREAM)
    circle(724, 618, 26, CREAM)
    # Body: one big sleeping loaf, belly toward the viewer.
    ellipse(508, 706, 268, 158, BROWN, rot=-0.06)
    ellipse(492, 756, 208, 108, CREAM, rot=-0.05)
    ellipse(508, 640, 240, 96, (162, 108, 70), 0.85, rot=-0.06)
    # Folded hind leg with a dark hoof.
    ellipse(648, 796, 104, 52, BROWN_DARK, rot=0.18)
    ellipse(716, 826, 40, 24, INK, rot=0.25)
    # Front legs stretched out in front, bent at the knee and crossed
    # at the hooves, the way a dog sleeps through its shift.
    polyline([(384, 812), (300, 850), (214, 852)], 27, BROWN_DARK)
    polyline([(356, 780), (268, 812), (188, 806)], 28, BROWN)
    ellipse(200, 852, 32, 19, INK, rot=0.1)
    ellipse(174, 806, 32, 19, INK, rot=0.05)
    # Neck sinking down toward the pillow.
    capsule(330, 648, 262, 700, 74, BROWN)
    capsule(318, 682, 266, 716, 52, CREAM)

    # Antlers first, so the head overlaps their bases. One stands tall;
    # the other flops with sleep.
    polyline([(252, 560), (214, 452), (196, 356)], 15, ANTLER)
    polyline([(228, 486), (158, 448), (118, 388)], 11, ANTLER)
    polyline([(206, 404), (140, 392), (104, 340)], 10, ANTLER)
    polyline([(196, 356), (238, 300)], 10, ANTLER)
    polyline([(312, 552), (356, 452), (402, 380)], 15, ANTLER)
    polyline([(340, 484), (414, 452), (458, 398)], 11, ANTLER)
    polyline([(376, 420), (442, 420), (482, 376)], 10, ANTLER)
    # A bauble snagged on one tine, still swinging.
    capsule(458, 398, 458, 428, 3, GOLD)
    circle(458, 446, 17, RED)
    circle(452, 440, 5, (255, 220, 210))

    # Ear flopped sideways.
    ellipse(356, 612, 52, 24, BROWN_DARK, rot=0.7)
    ellipse(356, 612, 34, 13, (226, 168, 150), rot=0.7)
    # Head resting heavy on the sack.
    ellipse(278, 640, 112, 92, BROWN, rot=0.32)
    ellipse(214, 694, 74, 52, CREAM, rot=0.35)                  # muzzle
    circle(152, 676, 27, RED)                                   # shiny nose
    circle(143, 666, 8, (255, 214, 205))
    # Closed eye: one contented curve, plus a rosy cheek.
    arc(262, 622, 30, math.pi * 0.12, math.pi * 0.88, 9, INK)
    circle(300, 688, 22, (232, 140, 128), 0.55)
    # Santa hat slipped sideways, its tip flopped down behind the ear
    # and the pom-pom resting against the cheek.
    polyline([(330, 552), (398, 580), (422, 646)], 26, RED)
    circle(426, 674, 28, (250, 246, 238))
    polygon([(230, 580), (296, 524), (350, 556), (344, 598), (240, 622)], RED)
    capsule(236, 612, 342, 588, 17, (250, 246, 238))

    # Harness, half on: the bell collar has slid down the neck and
    # hangs loose under the chin, nowhere near where it belongs...
    arc(330, 676, 96, math.pi * 0.04, math.pi * 0.96, 26, RED)
    for ang in (0.16, 0.38, 0.60, 0.82):
        bx = 330 + 96 * math.cos(math.pi * ang)
        by = 676 + 96 * math.sin(math.pi * ang)
        circle(bx, by, 15, GOLD)
        circle(bx - 4, by - 5, 4, (255, 240, 200))
    # ...the belly strap hangs loose and twisted...
    arc(540, 700, 168, math.pi * 0.02, math.pi * 0.98, 24, RED_DARK)
    for ang in (0.22, 0.5, 0.78):
        bx = 540 + 168 * math.cos(math.pi * ang)
        by = 700 + 168 * math.sin(math.pi * ang)
        circle(bx, by, 14, GOLD)
    # ...and the trace strap trails off across the snow to the sleigh,
    # bells and all, attached to nobody.
    polyline([(640, 760), (700, 812), (772, 834), (842, 812), (892, 758),
              (908, 712)], 11, RED)
    for bx, by in ((712, 818), (800, 830), (876, 780)):
        circle(bx, by, 14, GOLD)
        circle(bx - 4, by - 5, 4, (255, 240, 200))
    # A dangling buckle strap near the shoulder.
    polyline([(430, 800), (452, 884)], 12, RED)
    rounded_box(434, 880, 36, 30, 6, GOLD)
    rounded_box(443, 888, 18, 14, 4, SNOW)


def sleep_bubbles():
    # Breath bubbles drifting up from the nose: asleep, unmistakably.
    for cx, cy, r in ((116, 606, 14), (84, 540, 21), (104, 458, 30)):
        circle(cx, cy, r, (210, 232, 252), 0.5)
        circle(cx - r * 0.35, cy - r * 0.35, r * 0.28, (255, 255, 255), 0.8)


def falling_snow(rng):
    for _ in range(220):
        x, y = rng.next() * W, rng.next() * H
        circle(x, y, 1.6 + rng.next() * 3.4, (255, 255, 255),
               0.35 + rng.next() * 0.55)


def draw():
    rng = Rng(20261224)
    sky_and_ground(rng)
    pine(64, 700, 330, PINE_DARK)
    pine(150, 688, 240, PINE)
    pine(964, 696, 300, PINE_DARK)
    pine(884, 676, 200, PINE)
    sleigh()
    gift_sack_pillow()
    reindeer()
    sleep_bubbles()
    falling_snow(rng)


def encode_png():
    raw = bytearray()
    for y in range(H):
        raw.append(0)
        raw += buf[y * W * 3:(y + 1) * W * 3]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def main():
    draw()
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "entry.png"), "wb") as fh:
        fh.write(encode_png())


if __name__ == "__main__":
    main()
