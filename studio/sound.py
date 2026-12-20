"""48 kHz local dubbing, dialogue-aware score, sound effects and subtitle timing."""

import json
import math
import re
import subprocess
from difflib import SequenceMatcher
from functools import lru_cache
import numpy as np
import soundfile as sf
import soxr
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
from scipy import signal
from imageio_ffmpeg import get_ffmpeg_exe
from .common import SR, RUNTIME, ROOT, require, key, read, write, sha, event
from .media import speech
from .plan import validate_captions


def gain(db):
    return 10.0 ** (db / 20)


def rms(x):
    return float(np.sqrt(np.mean(x * x, dtype=np.float64)))


def level(x, db):
    r = rms(x)
    require(r > 1e-6 and math.isfinite(r), "素材无声或含非有限样本")
    return x * (gain(db) / r)


def wav(path, mono=False):
    x, sr = sf.read(path, always_2d=True, dtype="float32")
    require(
        len(x) and np.isfinite(x).all() and x.shape[1] <= 2, "无效的单声道或双声道文件 " + str(path)
    )
    if mono:
        x = x.mean(axis=1)
    elif x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    if sr != SR:
        x = soxr.resample(x, sr, SR)
    return x


def save_wav(path, x):
    tmp = path.with_suffix(".part.wav")
    sf.write(tmp, x, SR, subtype="FLOAT")
    tmp.replace(path)


def trim(x):
    hop = SR // 100
    require(len(x) >= hop * 8, "台词过短")
    p = np.sqrt(np.mean(x[: len(x) // hop * hop].reshape(-1, hop) ** 2, axis=1))
    hits = np.flatnonzero(p > max(0.0006, np.percentile(p, 95) * gain(-36)))
    require(len(hits) > 0, "台词静音")
    y = x[max(0, hits[0] - 5) * hop : (hits[-1] + 10) * hop].copy()
    y = signal.sosfilt(signal.butter(2, 68, "highpass", fs=SR, output="sos"), y).astype("float32")
    y[:480] *= np.linspace(0, 1, 480)
    y[-480:] *= np.linspace(1, 0, 480)
    return level(y, -20)


@lru_cache(1)
def recognizer():
    import sherpa_onnx

    return sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(RUNTIME / "asr/model.int8.onnx"),
        tokens=str(RUNTIME / "asr/tokens.txt"),
        num_threads=4,
        language="zh",
        use_itn=False,
    )


def chinese(t):
    return re.sub("[^\u3400-\u9fff]", "", t)


def listen(x, text):
    from pypinyin import lazy_pinyin

    rec = recognizer()
    stream = rec.create_stream()
    stream.accept_waveform(16000, np.pad(soxr.resample(x, SR, 16000), (3200, 6400)))
    rec.decode_stream(stream)
    got = stream.result
    spoken = got.text
    ref = lazy_pinyin(chinese(text))
    matches = SequenceMatcher(None, ref, lazy_pinyin(chinese(spoken)), autojunk=False)
    marks = [round(t - 0.2, 3) for k, t in zip(got.tokens, got.timestamps) if chinese(k)]
    aligned = {}
    if len(marks) == len(chinese(spoken)):
        for a, b, n in matches.get_matching_blocks():
            for i in range(n):
                aligned[a + i] = marks[b + i]
    return dict(heard=spoken, similarity=round(matches.ratio(), 4) if ref else None, marks=aligned)


def cues(text, start, length, name, asr):
    phrases = [x.strip() for x in text.split("|")]
    units = [max(1, len(re.sub(r"\W", "", x))) for x in phrases]
    points = [0.0]
    for i in range(1, len(phrases)):
        anchor = len(chinese("".join(phrases[:i])))
        guess = length * sum(units[:i]) / sum(units)
        at = asr.get("marks", {}).get(anchor, guess)
        if not points[-1] + 0.12 < at < length - 0.12:
            at = guess
        points.append(at)
    points.append(length)
    return [
        [round(start + a, 4), round(start + b, 4), t.rstrip("，。；") or t, name]
        for t, a, b in zip(phrases, points, points[1:])
    ]


def dialogue(p, d, takes):
    samples = round(d["seconds"] * SR)
    speech_track = np.zeros(samples, dtype="float32")
    available = all((RUNTIME / "asr" / n).is_file() for n in ("model.int8.onnx", "tokens.txt"))
    ask = d["audio"].get("asr", "auto")
    require(ask is not True or available, "请先运行 tools/fetch.py asr")
    enabled = available and ask is not False
    reports = []
    subtitles = []
    head = 0
    for line in d["lines"]:
        sid = line["id"]
        x = trim(wav(takes[sid], True))
        start = round(line.get("at", 0.7 if not reports else head / SR + line.get("gap", 0.45)) * SR)
        end = start + len(x)
        require(head <= start, f"{sid} 与上一句重叠 {((head - start) / SR):.2f} 秒，调整 at 或单独重录")
        require(
            end <= samples, f"{sid} 超出片尾 {((end - samples) / SR):.2f} 秒，请缩短或重排，未截断台词"
        )
        speech_track[start:end] = x * gain(line.get("db", 0))
        result = listen(x, line["text"]) if enabled else {}
        sub = cues(line["text"], start / SR, len(x) / SR, sid, result)
        result.pop("marks", None)
        flags = []
        if not result:
            flags.append("未进行自动听写")
        elif result["similarity"] is None or result["similarity"] < 0.97:
            flags.append("复听发音")
        elif chinese(line["text"]) != chinese(result["heard"]):
            flags.append("复核同音字或转写差异")
        if any(b - a < 0.54 or len(s) / (b - a) > 7.2 for a, b, s, _ in sub):
            flags.append("字幕偏快")
        subtitles.extend(sub)
        reports.append(
            dict(
                id=sid,
                at=round(start / SR, 4),
                end=round(end / SR, 4),
                text=line["text"],
                flags=flags,
                **result,
            )
        )
        head = end
    validate_captions(subtitles, d["seconds"])
    return speech_track, subtitles, reports


def music_events(seconds, seed):
    """A variable-length original motif. Supply notes.json for scene-specific scoring."""
    rng = np.random.default_rng(seed)
    chords = [
        (50, 57, 64, 66),
        (47, 54, 61, 62),
        (43, 50, 57, 59),
        (45, 52, 57, 61),
        (42, 49, 57, 62),
        (43, 50, 59, 62),
        (45, 52, 59, 61),
        (50, 57, 62, 66),
    ]
    bar = 3.5 + float(rng.uniform(-0.22, 0.22))
    shift = int(rng.choice([-2, 0, 2, 3, 5]))
    for i in range(math.ceil(seconds / bar)):
        t = 0.18 + i * bar
        if t >= seconds - 0.3:
            return
        final = t + bar >= seconds - 0.3
        chord = chords[0 if final else i % 8]
        arc = math.sin(math.pi * t / seconds)
        yield (t, "soft", chord[0] + shift, min(3.8, bar), -29)
        for n in (1, 2):
            yield (t + 0.13 * n, "soft", chord[n] + shift, bar * 0.7, -35)
        if i % 8 in (2, 3, 4, 5) and not final:
            yield (t + 0.17, "cello", chord[0] + shift, bar, -40 + 5 * arc)
        if final:
            continue
        notes = [3, 2, 1] if (i // 4) % 2 == 0 else [1, 3, 2]
        for k, index in enumerate(notes):
            if k == 1 and rng.random() < 0.35:
                continue
            yield (
                t + bar * (0.21 + 0.235 * k),
                "harp" if i % 8 == 5 else "p",
                chord[index] + shift + (12 if index == 1 else 0),
                bar * 0.45,
                -29 - k * 1.5 + 2.1 * arc,
            )
        if i % 8 == 6:
            yield (t + bar * 0.62, "bell", chord[2] + 12 + shift, 1.65, -41)


def score(p, d, n):
    a = d["audio"]
    mode = a.get("music", "score")
    seed = a.get("seed", 830)
    if mode == "file":
        x = wav(p / "audio/music.wav")
        require(len(x) >= n, "音乐长度不足，请先按情节剪好音乐")
        return level(x[:n], a.get("music_db", -28))
    from .instruments import Music, samples, hz

    rows = read(p / "audio/notes.json") if mode == "notes" else list(music_events(d["seconds"], seed))
    require(rows, "没有可用音符")
    if mode == "synth":
        y = np.zeros((n, 2), np.float32)
        for at, _, note, dur, db in rows:
            i = round(at * SR)
            if i >= n:
                continue
            t = np.arange(min(round(SR * dur), n - i), dtype="float32") / SR
            f = 2 * np.pi * hz(note) * t
            env = np.minimum(t * 90, 1) * np.exp(-t * 2.15) * np.minimum((dur - t) * 23, 1)
            y[i : i + len(t)] += (
                (np.sin(f) + 0.22 * np.sin(2 * f) + 0.065 * np.sin(3.001 * f)) * env * gain(db)
            )[:, None]
    else:
        m = Music(n / SR, seed)
        for at, instrument, note, dur, db in rows:
            if at >= d["seconds"]:
                continue
            require(instrument in samples, "缺乐器采样，请运行 tools/fetch.py samples")
            m.note(at, note, dur, db, instrument, vary=mode != "notes")
        y = m.finish(wet=0.31, decay=2.9)
        write(p / "build/played-notes.json", m.notes)
    return level(y, a.get("music_db", -28))


def effects(p, a, n, reports):
    from .foley import build

    table = {line["id"]: line for line in reports}
    y = np.zeros((n, 2), np.float32)
    for index, item in enumerate(a.get("effects", [])):
        if "sync" in item:
            cue = item["sync"]
            when = table[cue["line"]]["end" if cue.get("edge") == "end" else "at"] + cue.get("delay", 0)
        else:
            when = item["at"]
        i = round(SR * when)
        require(0 <= i < n, "音效落点超出成片 " + item["id"])
        if "synth" in item:
            dur = item.get("duration", 0.5)
            require(dur <= n / SR, "拟音时长超过片长")
            x = build(item["synth"], dur, item.get("seed", 529 + index))
        else:
            x = wav(p / "sfx" / (item["id"] + ".wav"))
        st = round(SR * item.get("offset", 0))
        size = min(n - i, round(SR * item.get("duration", len(x) / SR)), len(x) - st)
        require(size > 0, "音效入点超出素材")
        piece = level(x[st : st + size], item.get("db", -35))
        pan = item.get("pan", 0)
        piece *= np.sqrt(np.array([1 - pan, 1 + pan], dtype=np.float32))
        f = min(size // 2, round(SR * item.get("fade", 0.08)))
        if f > 0:
            piece[:f] *= np.linspace(0, 1, f)[:, None]
            piece[-f:] *= np.linspace(1, 0, f)[:, None]
        y[i : i + size] += piece
    return y


def duck(voice, db):
    # Measure in 10 ms windows. Look ahead 120 ms and smooth the return to avoid pumping.
    hop = SR // 100
    x = np.pad(np.abs(voice), (0, (-len(voice)) % hop)).reshape(-1, hop).max(axis=1)
    env = np.clip(maximum_filter1d(x, 37, origin=6) / 0.05, 0, 1)
    env = gaussian_filter1d(env, 7)
    return np.repeat(10 ** (-env * db / 20), hop)[: len(voice), None]


def normalise_mix(folder, x):
    """Measure and normalise in two passes. Preserve the exact 48 kHz sample count."""
    source = folder / "mix.wav"
    save_wav(source, x)
    args = [get_ffmpeg_exe(), "-hide_banner", "-nostdin", "-i", str(source)]
    profile = "loudnorm=I=-16:TP=-2:LRA=11"
    data = subprocess.run(
        args + ["-af", profile + ":print_format=json", "-f", "null", "-"],
        capture_output=True,
        check=True,
    )
    raw = data.stderr.decode("utf8", errors="replace")
    stats = json.loads(raw[raw.rfind("{") : raw.rfind("}") + 1])
    require(math.isfinite(float(stats["input_i"])), "混音无法测出有效响度")
    opts = f":measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:offset={stats['target_offset']}:linear=true"
    tmp = folder / "master.tmp.wav"
    subprocess.run(
        args
        + [
            "-loglevel",
            "error",
            "-y",
            "-af",
            profile + opts + f",aresample=48000,apad,atrim=end_sample={len(x)}",
            "-c:a",
            "pcm_s24le",
            str(tmp),
        ],
        check=True,
    )
    require(sf.info(tmp).frames == len(x), "混音长度错误")
    tmp.replace(folder / "master.wav")
    source.unlink()
    write(folder / "measurement.json", stats)


def audio_inputs(p, d, sources):
    a = d["audio"]
    deps = {name: sha(file) for name, file in sources.items()}
    for fx in a.get("effects", []):
        if "synth" in fx:
            deps["synth"] = sha(ROOT / "studio/foley.py")
        else:
            deps["sfx/" + fx["id"]] = sha(p / "sfx" / (fx["id"] + ".wav"))
    for mode, file in (("file", "music.wav"), ("notes", "notes.json")):
        if a.get("music") == mode:
            deps["audio/" + file] = sha(p / "audio" / file)
    return key(
        sha(__file__),
        sha(ROOT / "studio/instruments.py"),
        sha(ROOT / "tools/samples.json"),
        d["seconds"],
        d["lines"],
        a,
        deps,
        (RUNTIME / "asr/model.int8.onnx").exists(),
    )


def prepare_audio(p, d, generate=True):
    a = d["audio"]
    if a["mode"] != "compose":
        f = p / "audio" / ("locked.mp4" if a["mode"] == "locked" else "master.wav")
        if a["mode"] == "master":
            info = sf.info(f)
            require(
                info.samplerate == SR
                and info.channels == 2
                and info.frames == round(SR * d["seconds"]),
                "master.wav 需为等长 48 kHz 双声道",
            )
        return f, d.get("captions", []), []
    takes = speech(p, d, generate=generate)
    job = audio_inputs(p, d, takes)
    folder = p / "build/audio" / job
    master = folder / "master.wav"
    side = folder / "sync.json"
    if side.is_file() and master.is_file():
        saved = read(side)
        if saved["sha256"] == sha(master):
            return master, saved["captions"], saved["report"]
    require(generate, "配音、混音或脚本有变，请先执行 run")
    folder.mkdir(parents=True, exist_ok=True)
    event(p, "sync", lines=len(takes))
    voice, subs, report = dialogue(p, d, takes)
    write(p / "build/pronunciation.json", report)
    save_wav(folder / "dialogue.wav", voice)
    event(p, "music")
    bed = score(p, d, len(voice))
    bed *= duck(voice, a.get("duck_db", 5))
    f = min(len(voice) // 3, int(SR * 1.6))
    bed[: min(f, SR // 2)] *= np.linspace(0, 1, min(f, SR // 2))[:, None]
    bed[-f:] *= np.linspace(1, 0, f)[:, None]
    save_wav(folder / "music.wav", bed)
    fx = effects(p, a, len(voice), report)
    if a.get("effects"):
        save_wav(folder / "effects.wav", fx)
    mix = bed + voice[:, None] + fx
    normalise_mix(folder, mix)
    write(side, dict(captions=subs, report=report, sha256=sha(master)))
    return master, subs, report
