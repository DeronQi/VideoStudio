"""Procedural sound effects rendered per cue with reproducible seeds."""

import numpy as np
from .instruments import SR, into, limitcut
from .common import require


def build(sound, duration, seed):
    require(duration >= 0.15 and np.isfinite(duration), "合成拟音时长至少 0.15 秒")
    rand = np.random.default_rng(seed)

    def tim(d):
        return np.arange(round(SR * d), dtype=np.float32) / SR

    def noise(d):
        return rand.normal(size=round(SR * d)).astype(np.float32)

    def unit(x):
        return x / (float(x.std()) + 1e-9)

    def fade(x, a=0.02, b=0.07):
        x = x.copy()
        a = max(1, min(len(x), round(SR * a)))
        b = max(1, min(len(x), round(SR * b)))
        x[:a] *= (
            np.sin(np.linspace(0, np.pi * 0.5, a, dtype="float32")).reshape((a,) + (1,) * (x.ndim - 1))
            ** 2
        )
        x[-b:] *= (
            np.cos(np.linspace(0, np.pi * 0.5, b, dtype="float32")).reshape((b,) + (1,) * (x.ndim - 1))
            ** 2
        )
        return x

    def low(x, hz):
        return limitcut(x, None, hz)

    def bp(x, lo, hi, order=2):
        return limitcut(x, lo, hi, order=order)

    def pencil(d):
        out = np.zeros(round(SR * d), dtype="float32")
        pos = 0.0
        while pos < d - 0.12:
            swing = rand.uniform(0.083, 0.31)
            tm = tim(swing)
            x = unit(bp(noise(swing), 1760, 7100)) * rand.uniform(0.18, 0.49) + unit(
                bp(noise(swing), 520, 1480)
            ) * rand.uniform(0.31, 0.75)
            grain = unit(bp(noise(swing), 85, 190))
            ink = (0.74 + 0.25 * grain) * np.maximum(0.0, np.sin(np.pi * tm / swing)) ** 0.74
            x = x * ink
            x += np.sin(2 * np.pi * (1200 * tm + 28 * np.sin(tm * 9))) * ink * 0.06
            if rand.random() < 0.41:
                x += unit(bp(noise(swing), 550, 1000)) * np.exp(-tm * 153)
            into(out, pos, x * rand.uniform(0.44, 1))
            pos += swing + rand.uniform(0.012, 0.045)
            if rand.random() < 0.19:
                pos += rand.uniform(0.055, 0.28)
        return out

    def pulse(f, g, d, a=0.015):
        tm = tim(d)
        x = (np.sin(tm * f * np.pi * 2.0) + 0.33 * np.sin(tm * f * 4.0 * np.pi)) * np.exp(-tm * g)
        return fade(x, a, 0.04)

    def softphone():
        x = pulse(988, 13, 0.39, 0.005) * 0.64
        into(x, 0.075, pulse(1318.5, 16, 0.31, 0.008) * 0.52)
        return x

    def cloth(d=0.82):
        tm = tim(d)
        rust = unit(bp(noise(d), 480, 1850)) + unit(bp(noise(d), 2550, 5200)) * 0.22
        shape = np.interp(
            tm / d,
            [0, 0.08, 0.26, 0.32, 0.48, 0.65, 0.69, 0.79, 0.87, 0.98],
            [0, 0.23, 0.93, 0.54, 0.48, 0.13, 0.17, 0.58, 0.20, 0.0],
        )
        return shape * rust * (0.59 + np.abs(unit(low(noise(d), 54))) * 0.27)

    def cicada(d):
        tt = tim(d)
        parts = []
        for i in range(2):
            base = unit(bp(noise(d), 3550, 6250, 4))
            lo = unit(bp(noise(d), 2680, 3100, 4))
            mod = (0.58 + 0.42 * np.sin(tt * 2 * np.pi * (61.0 + i * 3.1) + 2 * np.sin(tt * 17.7))) ** 2
            a = 0.63 + 0.27 * np.sin(tt * 1.91 + 3 * i) + 0.08 * np.sin(tt * 3.68 + i * 4)
            b = unit(bp(noise(d), 4700, 4900, 4)) * 0.24
            x = (base * mod**0.77 + lo * 0.17 + b) * a
            parts.append(x)
        return np.stack(parts, axis=1)

    def bird(duration=0.22, note=2800):
        tm = tim(duration)
        k = tm / duration
        f = note * (1 + 0.115 * np.sin(k * np.pi) - 0.07 * k + 0.026 * np.sin(tm * 92))
        ph = np.cumsum(f, dtype="float64") / SR * (2 * np.pi)
        env = np.maximum(0.0, np.sin(np.pi * k)) ** 1.6
        return (np.sin(ph) + np.sin(2.0 * ph) * 0.16) * env

    def bubbles(d):
        tt = tim(d)
        x = np.zeros_like(tt)
        for i in range(int(d * 30)):
            pos = rand.uniform(0, d)
            freq = rand.uniform(205.0, 1380.0)
            dur = rand.uniform(0.045, 0.162)
            tm = tim(dur)
            f2 = freq * (0.89 + 0.32 * tm / dur)
            p = (
                np.sin(tm * f2 * 2 * np.pi)
                * np.exp(-tm * (63 + freq * 0.018))
                * (1 - np.exp(-tm * 770.0))
            )
            into(x, pos, p * rand.random() ** 2)
        return x

    def air(d):
        return np.stack([low(noise(d), 325) + bp(noise(d), 390, 1500) * 0.06 for i in range(2)], axis=1)

    def step(d=0.32):
        tm = tim(d)
        a = unit(bp(noise(d), 53, 188)) * np.exp(-tm * 28.0)
        a += unit(bp(noise(d), 490, 2350)) * np.exp(-tm * 70.0) * 0.41
        a += unit(bp(noise(d), 950, 4860)) * np.exp(-(((tm - 0.075) / 0.035) ** 2)) * 0.118
        return fade(a, 0.003, 0.04)

    bank = {
        "pencil": pencil,
        "cloth": cloth,
        "cicada": cicada,
        "bird": bird,
        "bubbles": bubbles,
        "air": air,
        "step": step,
        "phone": lambda d: softphone(),
    }
    result = bank[sound](duration)
    if result.ndim == 1:
        result = np.stack([result, result], axis=1)
    return result.astype("float32")
