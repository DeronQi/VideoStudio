"""Prepare content-addressed generation jobs. Existing imported clips stay immutable."""

from functools import lru_cache
from pathlib import Path
import zlib
from .common import ROOT, FPS, key, sha, require, launch, read
from .plan import PRESETS, BASE, ROLES, art_path, clip_path


@lru_cache(None)
def engine(name):
    return key(
        sha(ROOT / "studio" / (name + ".py")),
        sha(ROOT / "tools/models.json"),
        sha(ROOT / "requirements-gpu-win.lock"),
    )


def voice_job(data, line):
    role = data.get("roles", ROLES)[line.get("role", "N")]
    job = dict(
        text=line["text"].replace("|", ""),
        instruct=role["instruct"] + line.get("direction", ""),
        speaker=role["speaker"],
        seed=line.get("seed", 521 + zlib.crc32(line["id"].encode())),
        temperature=line.get("temperature", 0.72),
    )
    return dict(job, id=key("qwen3-custom", engine("speech"), job))


def motion_job(p, data, j, quality):
    src = j.get("source", j["id"])
    file = art_path(p, j)
    motion = j.get("action", "").strip()
    require(motion, "需填写动作描述 " + j["id"])
    tail = "镜头流畅稳定，动作自然，人物与环境的外观始终保持一致，画面干净，无字幕无文字。"
    job = dict(BASE, **PRESETS[quality])
    job.update(
        n=min(145, max(17, 4 * round((j["finish"] - j["begin"]) * FPS / 4) + 1)),
        seed=zlib.crc32(j["id"].encode()) + 15561,
        src=src,
        prompt=data.get("style", "") + motion + tail,
    )
    job.update(j.get("options", {}))
    if quality == "preview":
        for k, v in PRESETS["preview"].items():
            job[k] = min(job[k], v)
    # Use the content, not just the filename, for both source image and motion caches.
    return dict(job, id=key("wan22", engine("motion"), sha(file), job))


def speech(p, d, generate=True):
    pending = {}
    takes = {}
    for line in d["lines"]:
        if line.get("take"):
            audio = p / "takes" / (line["take"] + ".wav")
        else:
            job = voice_job(d, line)
            audio = p / "build/speech" / (job["id"] + ".wav")
            if not audio.exists():
                pending[job["id"]] = job
        takes[line["id"]] = audio
    if generate:
        launch(p, "speech", list(pending.values()))
    for label, f in takes.items():
        require(f.is_file(), "配音文件缺失 " + label)
    return takes


def frame_count(file):
    import av

    with av.open(str(file)) as c:
        require(len(c.streams.video) == 1, f"需有一个视频流 {file.name}")
        v = c.streams.video[0]
        require(v.average_rate == FPS, f"{file.name} 请先转成 24fps")
        v.codec_context.thread_type = "AUTO"
        frames = sum(1 for _ in c.decode(video=0))
    require(frames >= 2, f"{file.name} 缺帧")
    return frames


def prepare_shots(p, d, quality, generate=True, select=()):
    from PIL import Image

    jobs = {}
    shots = []
    for j in d["shots"]:
        if select and j["id"] not in select:
            continue
        pic = art_path(p, j)
        if j["kind"] != "clip":
            with Image.open(pic) as im:
                require(im.width >= 160 and im.height >= 160, f"原画过小 {pic.name}")
                im.verify()
        if j["kind"] == "wan":
            job = motion_job(p, d, j, quality)
            file = p / "build/motion" / (job["id"] + ".mkv")
            if not file.is_file() or not file.with_suffix(".json").is_file():
                jobs[job["id"]] = job
        elif j["kind"] == "clip":
            file = clip_path(p, j)
        else:
            file = pic
        shots.append(dict(j, _file=file, _art=pic))
    require(not select or len(shots) == len(set(select)), "--only 中存在未知的镜头")
    if generate:
        launch(p, "motion", list(jobs.values()))
    for j in shots:
        file = j["_file"]
        require(file.is_file(), f"镜头 {j['id']} 缺少 {file.name}")
        j["_sha"] = sha(file)
        if j["kind"] == "still":
            j["_n"] = 1
            continue
        cache = p / "build/frames" / (j["_sha"] + ".json")
        if cache.is_file():
            n = read(cache)["frames"]
        else:
            from .common import write

            n = frame_count(file)
            write(cache, dict(frames=n))
        if j["kind"] == "wan":
            meta = read(file.with_suffix(".json"))
            require(meta["id"] == file.stem and meta["n"] == n, "Wan 缓存校验失败 " + j["id"])
        j["_n"] = n
        a, b = j.get("range", [0, n - 1])
        require(0 <= a < b < n, "取帧区间无效 " + j["id"])
        require("phase" not in j or len(j["phase"]) == n, "换镜后请重算或删除 phase " + j["id"])
    return shots


def normalise(source, target):
    """Conform a user-supplied video to an edit-only intermediate, without audio."""
    from imageio_ffmpeg import get_ffmpeg_exe
    import subprocess

    source = Path(source).resolve(strict=True)
    require(not target.exists(), f"已有镜头 {target.name}，使用新名字")
    tmp = target.with_suffix(".part.mkv")
    subprocess.run(
        [
            get_ffmpeg_exe(),
            "-v",
            "error",
            "-nostdin",
            "-y",
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-vf",
            "fps=24,scale=trunc(iw*sar/2)*2:trunc(ih/2)*2:out_color_matrix=bt709,setsar=1",
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv444p",
            "-crf",
            "11",
            "-preset",
            "fast",
            "-colorspace",
            "bt709",
            str(tmp),
        ],
        check=True,
    )
    n = frame_count(tmp)
    tmp.replace(target)
    return dict(clip=target.name, frames=n)
