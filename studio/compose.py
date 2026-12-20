"""Conform the shot list using a dual-pass GLSL compositor and cache each cut."""

import hashlib
import math
import subprocess
from functools import lru_cache
from .common import FPS, SR, require, event, read, write, key, sha, ROOT


def packet_digest(movie):
    import av

    content = hashlib.sha256()
    stamps = hashlib.sha256()
    count = 0
    with av.open(str(movie)) as c:
        require(len(c.streams.audio) == 1, "需且仅需一条音轨")
        stream = c.streams.audio[0]
        require(
            stream.codec_context.name == "aac" and stream.sample_rate == SR and stream.channels == 2,
            "须为 AAC 48 kHz 立体声",
        )
        for p in c.demux(stream):
            if not p.size:
                continue
            count += 1
            content.update(p.size.to_bytes(4, "big"))
            content.update(bytes(p))
            stamps.update(f"{p.pts},{p.dts},{p.duration};".encode())
        return dict(
            time_base=str(stream.time_base),
            packets=count,
            bytes_hash=content.hexdigest(),
            pts_dts_hash=stamps.hexdigest(),
            start=stream.start_time,
            duration=float(stream.duration * stream.time_base),
        )


def bounds(shots, seconds):
    # A dissolve belongs to the incoming shot. Round the first exposure up to the next frame.
    return [math.ceil(j["begin"] * FPS - 1e-7) for j in shots] + [round(seconds * FPS)]


def caption_file(cues, dest):
    def stamp(v):
        whole, ms = divmod(round(v * 1000), 1000)
        mins, sec = divmod(whole, 60)
        h, m = divmod(mins, 60)
        return f"{h:02}:{m:02}:{sec:02},{ms:03}"

    dest.write_text(
        "".join(
            f"{i}\n{stamp(a)} --> {stamp(b)}\n{text}\n\n" for i, (a, b, text, _) in enumerate(cues, 1)
        ),
        encoding="utf-8-sig",
    )


@lru_cache(None)
def engine():
    return key(
        *(
            sha(ROOT / "studio" / f)
            for f in ["compose.py", "picture.glsl", "finish.glsl", "lettering.py", "camera.py"]
        ),
        sha(ROOT / "requirements.txt"),
    )


def shot_spec(j):
    ignore = {"draw", "action", "risks", "roi", "notes", "_art", "_file", "options"}
    return {k: v for k, v in j.items() if k not in ignore}


def cut_list(d, shots, subs, quality):
    from .lettering import font

    # Include actual font bytes, even when a fallback family was selected.
    fonts = [sha(font(name, 70).path) for name in ("NotoSerifSC-VF.ttf", "STXINGKA.TTF")]
    edges = bounds(shots, d["seconds"])
    for i, j in enumerate(shots):
        start, end = edges[i : i + 2]
        require(start < end, "相邻镜头在同一帧入场 " + j["id"])
        show = [shot_spec(j)]
        if i > 0 and shots[i - 1]["finish"] > start / FPS:
            show.append(shot_spec(shots[i - 1]))
        titles = (
            {k: d.get(k) for k in ("title", "title_layout", "title_lines")}
            if any(x.get("title") for x in show)
            else {}
        )
        local = [s for s in subs if s[0] < end / FPS + 1.5 and s[1] > start / FPS - 1.5]
        fin = d.get("fade_in", 0.77)
        fout = d.get("fade_out", min(1.61, d["seconds"] / 4))
        fades = (fin if start / FPS < fin else 0, fout if end / FPS > d["seconds"] - fout - 0.09 else 0)
        digest = key(engine(), quality, fonts, titles, d["seconds"], start, end, show, local, fades)
        yield dict(shot=j["id"], start=start, end=end, cache=digest)


def valid_segment(file):
    side = file.with_suffix(".json")
    return file.is_file() and side.is_file() and read(side).get("sha256") == sha(file)


def render(p, d, shots, subs, quality):
    from .camera import Edit, writer
    from .lettering import W, H

    folder = p / "build/segments"
    folder.mkdir(exist_ok=True, parents=True)
    cuts = list(cut_list(d, shots, subs, quality))
    fresh = 0
    edt = None
    try:
        for i, cut in enumerate(cuts):
            file = folder / (cut["cache"] + ".mp4")
            if valid_segment(file):
                # Release skipped sources before seeking elsewhere on the timeline.
                if edt:
                    edt.clear()
                continue
            event(p, "render", shot=cut["shot"], index=i + 1, of=len(cuts))
            if not edt:
                edt = Edit(d, shots, subs)
            pending = file.with_suffix(".part.mp4")
            pipe = writer(
                pending,
                crf=18 if quality == "final" else 25,
                pre="medium" if quality == "final" else "veryfast",
                scale=0 if quality == "final" else 960,
            )
            try:
                for f in range(cut["start"], cut["end"]):
                    raw = edt.frame(f / FPS)
                    require(len(raw) == W * H * 3, "帧缓冲尺寸错误")
                    pipe.stdin.write(raw)
            finally:
                try:
                    pipe.stdin.close()
                finally:
                    code = pipe.wait()
            require(code == 0, "编码器出错 " + cut["shot"])
            pending.replace(file)
            write(file.with_suffix(".json"), dict(cut, sha256=sha(file)))
            fresh += 1
    finally:
        if edt:
            edt.clear()
            edt.st.gl.release()
    return cuts, fresh


def mux(p, d, cuts, audio, dest):
    from imageio_ffmpeg import get_ffmpeg_exe

    folder = p / "build/segments"
    body = ["ffconcat version 1.0"]
    for cut in cuts:
        # Difference of absolute positions prevents rounding drift with many clips.
        us = round(cut["end"] * 1_000_000 / FPS) - round(cut["start"] * 1_000_000 / FPS)
        body.extend([f"file '{cut['cache']}.mp4'", f"duration {us / 1e6:.6f}"])
    manifest = folder / "sequence.ffconcat"
    manifest.write_text("\n".join(body) + "\n", encoding="ascii")
    locked = d["audio"]["mode"] == "locked"
    if locked:
        old = packet_digest(audio)
        require(abs(old["duration"] - d["seconds"]) <= 1 / SR, "锁定音轨与目标时长不相符")
    temp = dest.with_suffix(".pending.mp4")
    opts = ["-c:a", "copy"] if locked else ["-c:a", "aac", "-b:a", "256k", "-ar", str(SR), "-ac", "2"]
    subprocess.run(
        [
            get_ffmpeg_exe(),
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "concat",
            "-safe",
            "1",
            "-i",
            str(manifest),
            "-i",
            str(audio),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-map_metadata",
            "-1",
            "-c:v",
            "copy",
            "-bsf:v",
            "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1:video_full_range_flag=0",
            "-video_track_timescale",
            "24000",
            "-movie_timescale",
            "48000",
            "-colorspace",
            "bt709",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-color_range",
            "tv",
            *opts,
            "-metadata",
            "title=" + d["title"],
            "-metadata:s:v:0",
            "language=zho",
            "-metadata:s:a:0",
            "language=zho",
            "-movflags",
            "+faststart+write_colr",
            str(temp),
        ],
        check=True,
    )
    if locked:
        require(packet_digest(temp) == old, "锁定的 AAC 数据或时间戳发生变化")
    temp.replace(dest)


def compose(p, d, shots, subs, audio, quality):
    cuts, fresh = render(p, d, shots, subs, quality)
    folder = p / "build" / quality
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / "film.mp4"
    signature = key(cuts, sha(audio), d["title"], d["audio"]["mode"])
    manifest = folder / "edit.json"
    prior = read(manifest) if manifest.exists() else {}
    if not dest.exists() or prior.get("key") != signature or sha(dest) != prior.get("sha256"):
        event(p, "mux", new=fresh, reused=len(cuts) - fresh)
        mux(p, d, cuts, audio, dest)
    write(
        manifest,
        dict(cuts=cuts, key=signature, sha256=sha(dest), captions=subs, plan=key(d), quality=quality),
    )
    caption_file(subs, folder / "captions.srt")
    return dest, dict(new=fresh, reused=len(cuts) - fresh)
