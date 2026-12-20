"""Decode the deliverable, verify actual timestamps, and prepare local inspection evidence."""

from __future__ import annotations
import json
import math
import statistics
import subprocess
import numpy as np
import av
from imageio_ffmpeg import get_ffmpeg_exe
from .common import FPS, WIDTH, HEIGHT, SR, RUNTIME, ROOT, read, write, sha, key, event, require
from .compose import packet_digest, bounds


def sound_stats(movie):
    # Independent decode. Measure the AAC, including inter-sample peaks after compression.
    proc = subprocess.run(
        [
            get_ffmpeg_exe(),
            "-nostdin",
            "-hide_banner",
            "-v",
            "info",
            "-xerror",
            "-i",
            str(movie),
            "-map",
            "0:a:0",
            "-af",
            "loudnorm=I=-16:TP=-2:LRA=11:print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    raw = proc.stderr.decode("utf8", errors="replace")
    vals = json.loads(raw[raw.rfind("{") : raw.rfind("}") + 1])
    lufs, peak = float(vals["input_i"]), float(vals["input_tp"])
    require(math.isfinite(lufs) and math.isfinite(peak) and lufs > -55, "成片音轨无有效声音")
    return dict(lufs=lufs, peak_dbTP=peak, range_lu=float(vals["input_lra"]))


def verify_streams(movie, duration, quality="final", locked=None):
    digest = packet_digest(movie)
    require(digest["start"] == 0 and abs(digest["duration"] - duration) <= 1 / SR, "音轨起点或时长错误")
    if locked:
        require(digest == packet_digest(locked), "原音频数据包或时间戳被改动")
    size = (WIDTH, HEIGHT) if quality == "final" else (WIDTH // 2, HEIGHT // 2)
    count = 0
    with av.open(str(movie)) as c:
        require(len(c.streams.video) == 1, "应仅有一个视频流")
        v = c.streams.video[0]
        require(
            (v.width, v.height) == size
            and v.codec_context.name == "h264"
            and v.codec_context.pix_fmt == "yuv420p",
            f"视频须为 {size} 的 H.264 yuv420p",
        )
        require(
            v.start_time == 0 and abs(float(v.duration * v.time_base) - duration) < 1 / 24000,
            "画面时长错误",
        )
        v.codec_context.thread_type = "AUTO"
        for frame in c.decode(video=0):
            require(
                frame.pts is not None and frame.pts * frame.time_base * FPS == count,
                f"第 {count} 帧显示时间不连续",
            )
            require((frame.width, frame.height) == size and not frame.is_corrupt, f"第 {count} 帧损坏")
            count += 1
    require(count == round(duration * FPS), f"帧数为 {count}，目标 {round(duration * FPS)}")
    audio = sound_stats(movie)
    return dict(
        seconds=duration,
        frames=count,
        fps=FPS,
        size=list(size),
        video="h264",
        audio="aac",
        audio_hz=SR,
        stereo=True,
        audio_locked=bool(locked),
        packets=digest,
        **audio,
    )


def jpg(file, image):
    import cv2

    ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 91])
    require(ok, "写入检查图失败")
    file.write_bytes(data.tobytes())


def fit(pic, w, h):
    import cv2

    height, width = pic.shape[:2]
    scale = min(w / width, h / height)
    h1, w1 = max(1, round(height * scale)), max(1, round(width * scale))
    tile = np.full((h, w, 3), 12, np.uint8)
    x, y = (w - w1) // 2, (h - h1) // 2
    tile[y : y + h1, x : x + w1] = cv2.resize(
        pic, (w1, h1), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
    )
    return tile


def face_probe(frame, model, w, h):
    data = frame.reformat(width=w, height=h, format="bgr24").to_ndarray()
    _, faces = model.detect(data)
    if faces is None:
        return []
    results = []
    for face in faces:
        a, b, boxw, boxh = face[:4]
        if boxw < 9 or boxh < 9:
            continue
        eye = math.dist(face[4:6], face[6:8]) / boxw
        nose = (face[8] - a) / boxw
        # Profiles and painted brush strokes can also trigger these geometric cues.
        warn = bool(eye < 0.16 or eye > 0.72 or nose < 0.04 or nose > 0.96 or face[-1] < 0.55)
        results.append(
            dict(
                box=[
                    round(float(v * s))
                    for v, s in zip((a, b, boxw, boxh), (WIDTH / w, HEIGHT / h, WIDTH / w, HEIGHT / h))
                ],
                score=round(float(face[-1]), 3),
                check=warn,
            )
        )
    return results


def crop(spec, pixels, margin=0):
    x, y, w, h = spec
    px, py = pixels.shape[1] / WIDTH, pixels.shape[0] / HEIGHT
    pad = max(w, h) * margin
    left = max(0, math.floor((x - pad) * px))
    right = min(pixels.shape[1], math.ceil((x + w + pad) * px))
    top = max(0, math.floor((y - pad) * py))
    bottom = min(pixels.shape[0], math.ceil((y + h + pad) * py))
    return pixels[top:bottom, left:right] if left < right and top < bottom else pixels[:1, :1]


def inspect_shots(p, d, movie, folder, deep=True):
    import cv2

    cv2.setNumThreads(3)
    if hasattr(cv2, "setLogLevel"):
        cv2.setLogLevel(1)
    source = RUNTIME / "qa/yunet.onnx"
    models = {}
    if source.exists():
        for size in [(800, 448), (1536, 864)]:
            models[size] = cv2.FaceDetectorYN.create(str(source), "", size, 0.46, 0.32, 600)
    shots = d["shots"]
    edges = bounds(shots, d["seconds"])
    results = []
    with av.open(str(movie)) as c:
        v = c.streams.video[0]
        v.codec_context.thread_type = "AUTO"
        reader = iter(c.decode(video=0))
        for i, j in enumerate(shots):
            sid = j["id"]
            if i % 5 == 0:
                event(p, "review", index=i + 1, of=len(shots), shot=sid)
            a, b = edges[i : i + 2]
            step = max(0, b - a - 1)
            times = sorted(set(round(a + step * f) for f in (0.08, 0.29, 0.5, 0.71, 0.92)))
            rects = j.get("roi", [])
            dense = bool(deep and (j.get("risks") or rects))
            hints = []
            if rects:
                hints.append("已指定局部复查")
            if j.get("risks"):
                hints.extend(j["risks"])
            thumbs = []
            local = [[] for r in rects]
            faces = []
            face_strip = []
            samples = 0
            prev = None
            deltas = []
            black = 0
            dark = 0
            freeze = 0
            maxfreeze = 0
            peakframe = a
            maxdelta = -1
            for f in range(a, b):
                frame = next(reader)
                gray = frame.reformat(width=160, height=90, format="gray").to_ndarray()
                if gray.mean() < 12:
                    dark += 1
                    black = max(black, dark)
                else:
                    dark = 0
                if prev is not None:
                    delta = float(cv2.absdiff(gray, prev).mean())
                    if delta > maxdelta:
                        maxdelta = delta
                        peakframe = f
                    deltas.append(delta)
                    freeze = freeze + 1 if delta < 0.065 else 0
                    maxfreeze = max(maxfreeze, freeze)
                prev = gray
                hits = []
                if models and (dense or f in times or (f - a) % 6 == 0):
                    size = (1536, 864) if dense or f in times else (800, 448)
                    hits = face_probe(frame, models[size], *size)
                    samples += 1
                    if hits:
                        faces.append(dict(frame=f, detections=hits))
                if f not in times:
                    continue
                pixels = frame.to_ndarray(format="bgr24")
                thumbs.append(fit(pixels, 320, 180))
                for n, r in enumerate(rects):
                    local[n].append(fit(crop(r["box"], pixels), 308, 244))
                for hit in sorted(hits, key=lambda k: k["box"][2])[:3]:
                    face_strip.append(fit(crop(hit["box"], pixels, 0.33), 166, 166))
            if black >= 12:
                hints.append("暗场持续超过半秒，请确认淡入淡出")
            if maxfreeze >= 12 and j["kind"] != "still":
                hints.append("连续低运动，检查是否停帧")
            jump = max(deltas, default=0.0)
            if jump > max(14.0, statistics.median(deltas or [0]) * 5):
                hints.append("镜内变化较大，检查跳帧")
            if any(hit["box"][2] < 108 for row in faces for hit in row["detections"]):
                hints.append("出现较小人脸")
            if any(hit["check"] for row in faces for hit in row["detections"]):
                hints.append("复查侧脸、遮挡或五官")
            if not faces and j.get("risks"):
                hints.append("风险镜未检出清晰人脸，需要看原图")
            images = [sid + ".jpg"]
            jpg(folder / images[0], np.hstack(thumbs))
            for n, tiles in enumerate(local):
                name = f"{sid}-detail{n + 1}.jpg"
                jpg(folder / name, np.hstack(tiles))
                images.append(name)
            if face_strip:
                for k in range(0, len(face_strip), 8):
                    name = f"{sid}-faces{k // 8 + 1}.jpg"
                    jpg(folder / name, np.hstack(face_strip[k : k + 8]))
                    images.append(name)
            if faces:
                write(folder / (sid + ".json"), faces)
            results.append(
                dict(
                    id=sid,
                    first=a,
                    last=b - 1,
                    probe=peakframe,
                    kind=j["kind"],
                    at=round(a / FPS, 4),
                    end=round(b / FPS, 4),
                    checked=samples,
                    dense=dense,
                    faces=len(faces),
                    hints=hints,
                    dark_frames=black,
                    low_motion=maxfreeze,
                    max_delta=round(jump, 3),
                    images=images,
                    tiles=times,
                    rois=[r.get("label", "局部") for r in rects],
                )
            )
    return results


def review(p, d, movie, subs, speech, quality="final", deep=True, force=False):
    dest = movie.parent / "review"
    dest.mkdir(exist_ok=True, parents=True)
    report = dest / "report.json"
    locked = (p / "audio/locked.mp4") if d["audio"]["mode"] == "locked" else None
    model = RUNTIME / "qa/yunet.onnx"
    templ = ROOT / "studio/viewer.html"
    fingerprint = key(
        sha(movie),
        sha(locked) if locked else None,
        d,
        subs,
        speech,
        quality,
        deep,
        sha(model) if model.exists() else None,
        sha(__file__),
        sha(templ),
    )
    if not force and report.is_file() and (dest / "index.html").exists():
        saved = read(report)
        if saved["key"] == fingerprint and all(
            (dest / pic).exists() for j in saved["shots"] for pic in j["images"]
        ):
            return saved
    event(p, "verify")
    technical = verify_streams(movie, d["seconds"], quality, locked)
    rows = inspect_shots(p, d, movie, dest, deep)
    warnings = []
    if not model.exists():
        warnings.append("没有启用人脸定位，须人工检查远景和背景人物")
    if not deep:
        warnings.append("当前为抽检，风险镜没有逐帧定位")
    if technical["peak_dbTP"] > -0.5:
        warnings.append("真峰值接近或高于满幅，留意失真")
    if not -21 <= technical["lufs"] <= -13:
        warnings.append("成片综合响度超出建议范围")
    data = dict(
        key=fingerprint,
        title=d["title"],
        movie_sha256=sha(movie),
        technical=technical,
        full=deep,
        quality=quality,
        detector=model.exists(),
        warnings=warnings,
        shots=rows,
        captions=subs,
        speech=speech,
    )
    # Never interpolate project text into executable JavaScript.
    blob = json.dumps(data, ensure_ascii=False, allow_nan=False).replace("<", r"\u003c")
    html = templ.read_text(encoding="utf8").replace("%%REPORT%%", blob)
    (dest / "index.html").write_text(html, encoding="utf8")
    write(report, data)
    return data
