"""Coordinate one project. Keep the previous deliverable and its soundtrack immutable."""

import re
import shutil
import time
from pathlib import Path
from .common import key, sha, require, project, write, read, event, RESERVED
from .plan import load, missing, queue, DIRS


def preflight(p, d):
    problems = missing(p, d)
    if problems:
        queue(p, d)
        raise ValueError(
            "尚缺 "
            + str(len(problems))
            + " 项，前 8 项为 "
            + ", ".join(problems[:8])
            + "。原画任务见 build/art-queue.json"
        )
    ref = p / "revision.json"
    if ref.is_file():
        parent = read(ref)
        if parent.get("locked"):
            require(
                d["audio"] == {"mode": "locked"}
                and parent["timeline"] == key(d["seconds"], d["captions"], d.get("lines", [])),
                "本次只改画面，音轨、时长及台词字幕已锁定。需要改声音请从原项目 revise --remix",
            )
            require(sha(p / "audio/locked.mp4") == parent["sha256"], "锁定原片已被替换")


def summarise(report):
    t = report["technical"]
    return dict(
        frames=t["frames"],
        seconds=t["seconds"],
        audio_locked=t["audio_locked"],
        lufs=t["lufs"],
        peak_dbTP=t["peak_dbTP"],
        warnings=report["warnings"],
        captions=len(report["captions"]),
        voice_lines_checked=sum("heard" in j for j in report["speech"]),
        review_shots=sum(bool(j["hints"]) for j in report["shots"]),
        lines_to_listen=sum(bool(j["flags"]) for j in report["speech"]),
    )


def produce(p, quality="final", quick=False, refresh=False, review_only=False):
    from .media import prepare_shots
    from .sound import prepare_audio
    from .compose import compose, cut_list
    from .checks import review

    d = load(p)
    preflight(p, d)
    event(p, "prepare", quality=quality)
    audio, sub, notes = prepare_audio(p, d, generate=not review_only)
    shots = prepare_shots(p, d, quality, generate=not review_only)
    folder = p / "build" / quality
    if review_only:
        movie = folder / "film.mp4"
        meta = read(folder / "edit.json")
        cuts = list(cut_list(d, shots, sub, quality))
        require(
            meta["sha256"] == sha(movie)
            and meta["key"] == key(cuts, sha(audio), d["title"], d["audio"]["mode"]),
            "成片或素材已改变，请先 run",
        )
        detail = {}
    else:
        movie, detail = compose(p, d, shots, sub, audio, quality)
    report = review(p, d, movie, sub, notes, quality, not quick, force=refresh)
    result = dict(
        movie=str(movie), review=str(folder / "review/index.html"), **detail, **summarise(report)
    )
    event(p, "ready-for-review", quality=quality, **result)
    return result


def copy_media(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    require(sha(source) == sha(target), f"复制校验失败 {source.name}")


def revise(p, target_name, remix=False):
    """Duplicate only a project's inputs and reusable final caches. No hard links."""
    dest = project(target_name)
    require(not dest.exists(), "目标项目已存在")
    d = load(p)
    movie = p / "build/final/film.mp4"
    manifest = p / "build/final/edit.json"
    require(movie.exists() and manifest.exists(), "先生成原项目的 final 文件")
    meta = read(manifest)
    require(meta["sha256"] == sha(movie), "当前成片没有匹配的剪辑记录")
    if not remix:
        require(meta["plan"] == key(d), "原版配置已改变，先 run 更新基准")
    stage = dest.with_name("." + dest.name + ".fork")
    stage.mkdir(exist_ok=False)
    for name in DIRS:
        (stage / name).mkdir()
    for name, extensions in [
        ("art", {".png"}),
        ("clips", {".mkv"}),
        ("takes", {".wav"}),
        ("sfx", {".wav"}),
        ("audio", {".wav", ".json"}),
    ]:
        for file in (p / name).glob("*"):
            if file.is_file() and file.suffix.lower() in extensions:
                copy_media(file, stage / name / file.name)
    for folder in ("speech", "motion", "frames"):
        for file in (p / "build" / folder).glob("*"):
            if (
                file.is_file()
                and file.suffix in (".mkv", ".wav", ".json")
                and re.fullmatch("[a-f0-9]{64}", file.stem)
            ):
                copy_media(file, stage / "build" / folder / file.name)
    for cut in meta["cuts"]:
        token = cut["cache"]
        require(re.fullmatch("[a-f0-9]{64}", token), "剪辑缓存编号错误")
        for ext in [".mp4", ".json"]:
            file = Path("build/segments") / (token + ext)
            if (p / file).is_file():
                copy_media(p / file, stage / file)
    if not remix:
        copy_media(movie, stage / "audio/locked.mp4")
        d["audio"] = {"mode": "locked"}
        d["captions"] = meta["captions"]
    elif d["audio"]["mode"] == "locked":
        d["audio"] = {"mode": "compose", "music": "score", "seed": 830}
        d.pop("captions", None)
    write(stage / "film.json", d)
    write(
        stage / "revision.json",
        dict(
            source=p.name,
            sha256=meta["sha256"],
            locked=not remix,
            timeline=key(d["seconds"], d.get("captions", []), d.get("lines", [])),
        ),
    )
    stage.rename(dest)
    return dict(project=str(dest), locked=not remix)


def publish(p, reviewed=False, notes_file=None):
    """Require review of this exact picture. Never copy a preview to deliveries."""
    require(reviewed or notes_file, "请先逐镜复核，再通过 --reviewed 或 --notes 确认")
    folder = p / "build/final"
    record = read(folder / "review/report.json")
    require(record["full"] and record["quality"] == "final", "请先运行完整的 final 质检")
    d = load(p)
    movie = folder / "film.mp4"
    require(record["movie_sha256"] == sha(movie), "成片在质检后已被替换，请重新审片")
    previous = record["key"]
    produce(p, review_only=True)
    record = read(folder / "review/report.json")
    require(previous == record["key"], "质检内容刚更新，请看新版审片页")
    if notes_file:
        notes = read(notes_file)
        require(notes["movie_sha256"] == record["movie_sha256"], "复核意见不对应此片")
        require(
            all(notes["shots"].get(j["id"], {}).get("ok") is True for j in d["shots"]),
            "仍有未确认的镜头",
        )
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", d["title"]).strip(". ")[:100]
    if not name or name.upper().split(".")[0] in RESERVED:
        name = p.name
    target = p / "deliveries" / (name + ".mp4")
    target.parent.mkdir(exist_ok=True)
    if target.exists():
        require(sha(target) == record["movie_sha256"], "已有不同版本，请先使用 revise 建新项目")
    else:
        tmp = target.with_suffix(".part.mp4")
        copy_media(movie, tmp)
        tmp.rename(target)
    write(
        p / "build/delivery.json",
        dict(
            file=target.name,
            sha256=sha(target),
            review=record["key"],
            checked=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            notes_file=bool(notes_file),
        ),
    )
    event(p, "delivered", movie=str(target))
    return dict(movie=str(target), sha256=record["movie_sha256"], **summarise(record))
