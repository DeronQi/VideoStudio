"""Procedural footage for the twelve-second lighthouse example. RGB coordinates are 1280×720."""

from math import cos, sin, pi
import subprocess

import cv2
import numpy as np
from imageio_ffmpeg import get_ffmpeg_exe

from .common import FPS

W, H = 1280, 720
# Horizon, sun, lamp pivot, scale and time of day for the three camera positions.
VIEWS = {
    "horizon": (452, 574, 945, 250, 0.77, 0.0),
    "tower": (575, 191, 893, 190, 1.98, 0.36),
    "sail": (407, 533, 992, 293, 0.48, 0.76),
}
INK = (22, 35, 58)
MIST = (255, 213, 153)


def polygon(frame, pts, color):
    cv2.fillPoly(frame, [np.rint(pts).astype(np.int32)], color, cv2.LINE_AA)


def stroke(frame, a, b, color, weight=1):
    cv2.line(frame, tuple(map(round, a)), tuple(map(round, b)), color, weight, cv2.LINE_AA)


def backdrop(view):
    horizon, sun, _, _, _, night = VIEWS[view]
    rng = np.random.default_rng(98)
    bands = np.array(
        [
            [18, 47, 85],
            [88, 94, 146],
            [232, 130, 133],
            [255, 193, 125],
            [255, 213, 141],
            [90, 125, 150],
            [36, 80, 109],
            [13, 38, 66],
        ]
    )
    dusk = np.array(
        [
            [10, 20, 51],
            [28, 55, 106],
            [102, 90, 153],
            [216, 117, 144],
            [252, 157, 116],
            [62, 88, 131],
            [19, 55, 89],
            [9, 26, 54],
        ]
    )
    stops = [
        0,
        horizon * 0.45,
        horizon * 0.78,
        horizon * 0.94,
        horizon - 1,
        horizon,
        horizon + (H - horizon) * 0.34,
        H,
    ]
    shades = bands * (1 - night) + dusk * night
    bands = np.stack([np.interp(np.arange(H), stops, channel) for channel in shades.T], axis=1)
    y, x = np.ogrid[:H, :W]
    sun_y = horizon - int(64 - 70 * night)
    radius = 57 if view == "tower" else 39
    glow = np.exp(-((x - sun) ** 2 + (y - sun_y) ** 2) / (radius * 5.8) ** 2)
    frame = np.clip(bands[:, None, :] + glow[:, :, None] * [45, 31, 9], 0, 255).astype(np.uint8)
    for _ in range(105):
        x, y = rng.integers(0, W), rng.integers(0, round(horizon * 0.65))
        val = int(rng.uniform(24, 131) * (0.38 + night))
        cv2.circle(frame, (x, y), 1, tuple(int(min(255, v + val)) for v in bands[y]), -1, cv2.LINE_AA)
    cv2.circle(frame[:horizon], (sun, sun_y), radius, (255, 246, 189), -1, cv2.LINE_AA)
    clouds = frame.copy()
    for _ in range(21):
        x, y = rng.integers(-70, W), rng.integers(round(horizon * 0.43), horizon - 32)
        w = rng.integers(50, 250)
        h = rng.integers(2, 10)
        polygon(
            clouds,
            [
                (x - w * 0.22, y),
                (x, y - h * 0.2),
                (x + w * 0.4, y - h),
                (x + w * 0.45, y - h * 0.6),
                (x + w, y - h * 0.7),
                (x + w * 0.53, y),
            ],
            (255, 173, 155),
        )
    cv2.addWeighted(frame, 0.78, clouds, 0.22, 0, dst=frame)
    # Break the distant coastline into progressively darker paper-like ridges.
    for layer, color in enumerate([(155, 105, 133), (93, 86, 129), (46, 63, 101)]):
        pts = [(0, horizon)]
        for x in range(0, W + 8, 8):
            height = 56 + 39 * cos(x / 167 + layer * 0.7) + 14 * sin(x / 49 + layer) + 4 * cos(x / 12)
            height *= min(1, abs(x - sun) / 295) ** 1.25
            pts.append((x, min(horizon, horizon - height + layer * 22 + rng.normal() * 1.8)))
        polygon(frame, [*pts, (W, horizon)], color)
    return frame


def waves(frame, t, view, ripples):
    horizon, sun, tx, _, _, _ = VIEWS[view]
    for x, depth, phase, width in ripples:
        osc = sin(phase + t * 2.6)
        h = depth * depth
        cx = x + 12 * osc * h
        y = horizon + 2 + h * (H - horizon) + osc * (0.45 + 1.6 * h)
        w = width * (0.25 + h) * (0.76 + 0.24 * cos(phase + t * 3))
        near = abs(cx - sun) < (26 + 124 * h) * (0.72 + 0.38 * osc)
        lamp = t > 5.1 and abs(cx - tx) < 43 + 80 * h and depth < 0.72
        if near or lamp:
            color = (248, 159, 112) if osc < 0.2 else (255, 218, 146)
        elif osc > 0.25:
            color = (78, 126, 155) if depth < 0.65 else (47, 97, 132)
        else:
            color = (41, 76, 114) if depth < 0.6 else (18, 52, 83)
        stroke(frame, (cx - w, y), (cx + w, y), color, 1 + int(h > 0.6))


def lighthouse(frame, view, t):
    horizon, _, tx, ty, scale, _ = VIEWS[view]

    def xy(x, y):
        return tx + x * scale, ty + y * scale

    def shape(points, color):
        polygon(frame, [xy(x, y) for x, y in points], color)

    def line(a, b, color=INK, thickness=1):
        stroke(frame, xy(*a), xy(*b), color, max(1, round(scale * thickness)))

    # Stone headland and keeper's cottage.
    shore = max(260, (horizon - ty) / scale + 22)
    shape(
        [
            (-320, shore + 2),
            (-260, shore - 10),
            (-226, shore - 7),
            (-179, shore - 41),
            (-101, 211),
            (-64, 193),
            (44, 183),
            (89, 195),
            (180, 191),
            (246, 168),
            (920, 153),
            (920, shore + 6),
        ],
        INK,
    )
    shape(
        [
            (-261, shore - 10),
            (-178, shore - 41),
            (-105, 210),
            (-65, 192),
            (44, 183),
            (78, 193),
            (7, 196),
            (-40, 217),
            (-83, 211),
            (-173, shore - 30),
        ],
        (58, 64, 84),
    )
    shape([(-174, shore - 34), (-110, 218), (-135, 235), (-160, shore - 30)], (101, 71, 91))
    shape([(39, 184), (39, 154), (66, 134), (97, 154), (97, 191)], (243, 163, 112))
    shape([(83, 190), (83, 149), (129, 149), (129, 195)], (93, 70, 94))
    shape(
        [(30, 155), (65, 131), (118, 132), (141, 154), (89, 154), (65, 140), (44, 155)], (131, 48, 53)
    )
    shape([(50, 165), (60, 165), (60, 178), (50, 178)], (255, 211, 116))
    # Light and shade on the masonry, with a red stripe below the gallery.
    shape([(-23, 26), (23, 26), (40, 190), (-42, 197)], (255, 211, 157))
    shape([(0, 26), (23, 26), (40, 190), (4, 195)], (131, 123, 146))
    shape([(-30, 82), (29, 82), (34, 119), (-34, 119)], (195, 68, 57))
    shape([(2, 82), (29, 82), (34, 119), (3, 119)], (116, 48, 71))
    for y in [55, 101, 145]:
        line((-9, y - 5), (-9, y + 5), INK, 5)
    shape([(-40, 17), (40, 17), (40, 24), (23, 35), (-23, 35), (-40, 24)], INK)
    for x in range(-39, 40, 13):
        line((x, 3), (x, 18), INK, 1.6)
    line((-39, 3), (39, 3), INK, 2)
    shape([(-25, -19), (25, -19), (25, 17), (-25, 17)], INK)
    lit = min(1, max(0, (t - 4.84) * 3))
    for x in (-20, -6, 8):
        shape(
            [(x, -15), (x + 11, -15), (x + 11, 12), (x, 12)],
            (int(99 + 156 * lit), int(108 + 110 * lit), int(131 - 9 * lit)),
        )
    shape([(-35, -17), (-20, -27), (-4, -34), (5, -34), (26, -24), (35, -17)], (169, 60, 53))
    line((-34, -17), (34, -17), INK, 3)
    line((0, -33), (0, -54), INK, 2)
    cv2.circle(frame, (tx, round(ty - 49 * scale)), max(1, round(3 * scale)), INK, -1, cv2.LINE_AA)
    if lit:
        # The lamp rotates in depth. Its projection opens into a widening cone.
        angle = 0.15 + 0.13 * sin(1.47 * (t - 4.98))
        reach = tx * max(0.18, 0.74 + 0.48 * cos(1.65 * (t - 6.52)))
        start = max(0, tx - round(reach))
        top, bottom = ty - 117, min(H, ty + 394)
        beam = frame[top:bottom, start:tx]
        dy, dx = np.ogrid[top - ty : bottom - ty, start - tx : 0]
        width = 5.0 - 0.12 * dx
        distance = abs(dy + angle * dx) / width
        alpha = np.clip((1.05 - distance) * 8, 0, 1) * (1 + dx / reach).clip(0, 1) ** 0.75
        alpha = (0.36 * lit * alpha * (1 - 0.25 * distance.clip(0, 1))).astype(np.float32)[:, :, None]
        beam[:] = beam * (1 - alpha) + alpha * np.array([255, 225, 151], dtype=np.float32)
        for r, a in [(64, 0.12), (41, 0.15), (19, 0.25), (10, 0.83)]:
            size = int(r * scale)
            tile = frame[ty - size : ty + size + 1, tx - size : tx + size + 1]
            bloom = tile.copy()
            cv2.circle(bloom, (size, size), size, (255, 227, 133), -1, cv2.LINE_AA)
            cv2.addWeighted(tile, 1 - a * lit, bloom, a * lit, 0, dst=tile)


def sailboat(frame, view, t):
    if view == "tower":
        return
    near = view == "sail"
    x = 359 + 26 * (t - 8) if near else 219 + 17 * t
    y = (526 if near else 512) + 3.6 * sin(t * 2.9)
    s = 1.31 if near else 0.36
    slope = 0.037 * sin(2.8 * t)
    for i in range(17):
        pos = x + i * 2 * s
        h = y + (i * 2 + 3) * s
        span = s * (96 - 4 * i + 7 * cos(t * 4 + i))
        stroke(
            frame,
            (pos - span * 2, h),
            (pos + span, h),
            (86, 124, 149) if i % 3 == 0 else (20, 46, 75),
            2,
        )

    def xy(u, v):
        return x + s * (u - slope * v), y + s * (v + slope * u)

    def shape(points, color):
        polygon(frame, [xy(u, v) for u, v in points], color)

    shape([(-77, -18), (7, -13), (85, -23), (60, -2), (41, 1), (-63, 1)], INK)
    shape([(-75, -19), (7, -14), (84, -24), (75, -19), (9, -9), (-69, -14)], (196, 87, 65))
    stroke(frame, xy(0, -13), xy(0, -187), INK, max(1, round(3 * s)))
    shape([(-5, -171), (-39, -107), (-56, -56), (-57, -35), (-5, -29)], (255, 219, 157))
    shape([(-5, -157), (-24, -98), (-31, -56), (-5, -29)], (250, 171, 114))
    shape([(5, -146), (74, -37), (18, -32), (8, -38)], (221, 141, 114))
    shape([(5, -146), (74, -37), (63, -43)], MIST)
    shape([(0, -185), (-36, -177 + 4 * sin(t * 6)), (0, -172)], (226, 66, 52))


def render_clip(path, shot):
    view = shot["id"]
    background = backdrop(view)
    rng = np.random.default_rng(667)
    ripples = rng.uniform([0, 0, 0, 3], [W, 1, 2 * pi, 24], (1000, 4)).tolist()
    # Use the same timeline as the compositor so each overlap has footage on both sides.
    frames = round((shot["finish"] - shot["begin"]) * FPS)
    args = [
        get_ffmpeg_exe(),
        "-v",
        "error",
        "-nostdin",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W}x{H}",
        "-r",
        str(FPS),
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv444p",
        "-crf",
        "12",
        str(path),
    ]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as process:
        for n in range(frames):
            t = shot["begin"] + n / FPS
            frame = background.copy()
            waves(frame, t, view, ripples)
            lighthouse(frame, view, t)
            sailboat(frame, view, t)
            for i, (dx, dy) in enumerate([(0, 0), (-39, 18), (-74, 3), (-108, 29)]):
                x, y = 526 + 42 * t + dx, 112 + 4 * t + dy + 12 * sin(t * 1.5 + i)
                tip = 5 * sin(5 * t + i)
                polygon(
                    frame,
                    [
                        (x - 12, y + tip),
                        (x - 4, y - 2),
                        (x, y),
                        (x + 6, y - 3),
                        (x + 12, y + tip),
                        (x + 6, y - 1),
                        (x, y + 3),
                        (x - 5, y),
                    ],
                    INK,
                )
            process.stdin.write(frame.tobytes())
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, args)
