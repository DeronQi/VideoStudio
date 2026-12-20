import numpy as np
import soundfile as sf
import soxr
import re
import functools
from scipy import signal
from pathlib import Path

SR = 48000


def gain(d):
    return np.power(10.0, np.asarray(d) / 20.0)


def level(x):
    return 20 * np.log10(np.sqrt(np.mean(np.asarray(x) ** 2)) + 1e-10)


def num(n):
    if isinstance(n, (float, int)):
        return n
    m = re.match(r"^([A-G])([#b]?)(-?\d+)$", n)
    return (
        (int(m[3]) + 1) * 12
        + {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[m[1]]
        + {"": 0, "#": 1, "b": -1}[m[2]]
    )


def hz(n):
    return 440.0 * 2 ** ((num(n) - 69.0) / 12)


def limitcut(y, low=42, high=19000, order=2, sr=SR):
    if low:
        y = signal.sosfilt(signal.butter(order, low, fs=sr, btype="highpass", output="sos"), y, axis=0)
    if high:
        y = signal.sosfilt(signal.butter(order, high, fs=sr, btype="lowpass", output="sos"), y, axis=0)
    return y.astype(np.float32)


def lr(x, pan=0, width=1.0):
    if x.ndim == 1:
        z = np.stack([x, x], axis=1)
    else:
        m = x.mean(axis=1, keepdims=True)
        z = m + (x - m) * width
    return z * np.sqrt(np.asarray([1.0 - pan, 1.0 + pan], dtype="float32"))


def into(dest, at, what):
    i = int(round(SR * at))
    start = max(0, -i)
    end = min(len(what), len(dest) - i)
    if end > start:
        dest[start + i : end + i] += what[start:end]


def reverb(x, decay=2.6, delay=0.021, tone=5200, seed=9):
    rand = np.random.default_rng(seed)
    n = int(decay * SR)
    t = np.arange(n) / SR
    acc = np.zeros_like(x, dtype="float32")
    for ch in range(2):
        ir = rand.normal(size=n) * np.exp(-6.9 * t / decay) * (1 - np.exp(-t / 0.024))
        ir = limitcut(ir, 160, tone, order=1)
        ir /= np.linalg.norm(ir) + 1e-12
        for pos, amt in zip(
            [0.001, 0.011, 0.022, 0.031, 0.043, 0.056], [0.42, -0.3, 0.21, -0.25, 0.15, 0.12]
        ):
            ir[int(SR * (pos + rand.random() * 0.003))] += amt
        ir = np.pad(ir, (int(delay * SR), 0))
        mix = x[:, ch] * 0.82 + x[:, 1 - ch] * 0.18
        acc[:, ch] = signal.oaconvolve(mix, ir, mode="full")[: len(acc)]
    return acc


ROOT = Path(__file__).resolve().parents[1] / ".runtime/samples"
samples = {}
for f in sorted(ROOT.rglob("*.wav")):
    if f.name.startswith("Player"):
        key = "soft"
        note = min(108, 21 + 2 * int(f.stem.split("_")[-1]))
    else:
        hit = re.search(r"_([A-G][#b]?[0-9])(?:_|\.)", f.name)
        if hit is None:
            continue
        note = num(hit[1])
        key = next(
            (
                k
                for pre, k in [
                    ("UR1", "p" if "_pp_" in f.name else "mf"),
                    ("glock", "bell"),
                    ("Marimba", "mar"),
                    ("KSHarp", "harp"),
                    ("pizzT", "pizz"),
                    ("susvib", "cello"),
                    ("ViolaEns", "viola"),
                ]
                if f.name.startswith(pre)
            ),
            None,
        )
        if key in ["bell", "mar", "pizz", "cello", "viola"]:
            note += 12
    if key:
        samples.setdefault(key, {}).setdefault(note, []).append(f)


@functools.lru_cache(210)
def readnote(key, desired, variant=0):
    select = samples[key]
    root = min(select.keys(), key=lambda n: abs(n - desired))
    files = select[root]
    y, sr = sf.read(files[variant % len(files)], dtype="float32", always_2d=True)
    seconds = {
        "bell": 4.3,
        "soft": 8.5,
        "p": 7.5,
        "harp": 5.2,
        "pizz": 2.2,
        "cello": 8.6,
        "viola": 8.5,
    }.get(key, 6.0)
    y = y[: int((seconds + 0.3) * sr), :2]
    y = limitcut(y, low=max(34, min(500, hz(root) * 0.50)), high=16700, order=3, sr=sr)
    if key not in ("cello", "viola"):
        peaks = np.where(np.max(abs(y), axis=1) > np.max(abs(y)) * 0.09)[0]
        if len(peaks):
            y = y[max(0, peaks[0] - int(0.006 * sr)) :]
    delta = {
        "bell": 0.08,
        "mar": 0.043,
        "pizz": 0.03,
        "cello": 0.017,
        "viola": 0.02,
        "p": -0.022,
        "mf": -0.026,
        "harp": -0.018,
    }.get(key, 0)
    if key == "soft":
        delta = np.interp(root, [31, 45, 53, 74, 95], [-0.13, -0.095, 0.012, 0.025, 0.16])
    rate = 2 ** ((desired - root - delta) / 12)
    y = soxr.resample(y, sr * rate, SR)
    bright = {
        "p": 6100,
        "mf": 4200,
        "soft": 5000,
        "harp": 7800,
        "cello": 4800,
        "viola": 5250,
        "pizz": 5000,
        "bell": 3700,
        "mar": 4200,
    }[key]
    y = limitcut(y, low=None, high=bright, order=2)
    sustain = key in ("cello", "viola")
    at = (
        y[int(SR * 0.36) : int(SR * 2.3)]
        if sustain
        else y[: int(SR * (0.22 if key in ["mar", "pizz", "bell"] else 0.48))]
    )
    scale = max(np.mean(at**2) ** 0.5, 1e-7)
    return y / scale


def env(y, stop, key, release=None):
    sustain = key in ("cello", "viola")
    r = (
        release
        if release is not None
        else (
            1.1
            if sustain
            else {
                "bell": 1.65,
                "mar": 0.5,
                "harp": 0.95,
                "pizz": 0.34,
                "p": 0.62,
                "mf": 0.6,
                "soft": 0.82,
            }.get(key, 0.6)
        )
    )
    dur = min(stop + r, len(y) / SR - 0.001)
    take = max(4, int(SR * dur))
    t = np.arange(take, dtype="float32") / SR
    if sustain:
        start = np.clip(t / min(0.55, stop * 0.46), 0, 1)
        amp = (np.sin(start * np.pi / 2) ** 1.4) * (
            0.76 + 0.24 * np.sin((t / max(stop, 0.2)) * np.pi * 0.8)
        )
        release_curve = np.clip((dur - t) / (min(r, dur * 0.55)), 0, 1)
        amp *= np.sin(release_curve * np.pi / 2) ** 2
    else:
        amp = np.exp(-np.clip(t - (dur - min(r, dur * 0.76)), 0, None) * (5.7 / r))
        amp *= np.clip(t / 0.0018, 0, 1)
    amp *= np.clip((dur - t) / 0.013, 0, 1)
    return y[:take] * amp[:, None]


class Music:
    def __init__(self, duration=300, seed=830):
        self.audio = np.zeros((int(duration * SR), 2), np.float32)
        self.rand = np.random.default_rng(seed)
        self.notes = []

    def note(self, t, n, dur=1.0, db=-24, key="soft", pan=None, vary=True, rel=None):
        if n in ["_", None, "-"]:
            return
        raw = num(n)
        if pan is None:
            pan = {
                "cello": 0.2,
                "viola": -0.20,
                "harp": -0.14,
                "pizz": 0.19,
                "mar": -0.13,
                "bell": 0.22,
            }.get(key, np.clip(0.008 * (raw - 59), -0.27, 0.28))
        if vary:
            t += self.rand.normal() * 0.012
            db += self.rand.normal() * 0.72
            pan += self.rand.normal() * 0.028
        y = readnote(key, raw, int(self.rand.integers(0, 2)) if key == "p" else 0)
        stereo = lr(env(y, dur, key, rel), pan, width=0.78 if key in ("cello", "viola") else 0.69)
        into(self.audio, t, stereo * gain(db))
        self.notes.append((round(float(t), 3), key, n, round(dur, 3), round(float(db), 1)))

    def chord(self, t, nn, dur=1.5, db=-26, key="soft", roll=0.045):
        for i, n in enumerate(nn.split() if isinstance(nn, str) else nn):
            self.note(t + i * roll, n, dur - i * roll, db - (1 if i == 1 else 0), key=key)

    def finish(self, wet=0.39, decay=3.3):
        y = self.audio
        y = limitcut(y, low=37, high=15000, order=2)
        room = reverb(y, decay=decay, delay=0.021, tone=5350)
        y = y + room * wet
        return y
