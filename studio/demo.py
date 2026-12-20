"""Create an isolated sample project and pass it through the regular production pipeline."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from .common import ROOT, SR, exclusive, project, read, require, write
from .plan import DIRS, validate


def record_takes(stage):
    """Return False if Windows desktop TTS or its Mandarin voice isn't installed."""
    shell = shutil.which("powershell.exe") if os.name == "nt" else None
    if not shell:
        return False
    run = subprocess.run(
        [
            shell,
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(ROOT / "tools/demo_voice.ps1"),
            "-Destination",
            str(stage / "takes"),
        ],
        timeout=45,
    )
    if run.returncode == 3:
        return False
    require(run.returncode == 0, "系统配音失败，可用 demo --no-voice 跳过")
    return True


def music_only(stage, d):
    import numpy as np
    from .sound import score, effects, normalise_mix

    length = round(SR * d["seconds"])
    mix = score(stage, d, length) + effects(stage, d["audio"], length, [])
    mix[: SR // 2] *= np.linspace(0, 1, SR // 2)[:, None]
    mix[-SR:] *= np.linspace(1, 0, SR)[:, None]
    normalise_mix(stage / "audio", mix)
    d["audio"] = {"mode": "master"}
    first, second, end = [line["text"].rstrip("。") for line in d["lines"]]
    before, after = end.split("|")
    d["captions"] = [
        [1.12, 2.92, first, "n1"],
        [4.73, 6.62, second, "n2"],
        [8.18, 9.08, before.rstrip("，"), "n3"],
        [9.08, 11.48, after, "n3"],
    ]
    d["lines"] = []


def create_demo(name, no_voice=False):
    p = project(name)
    require(not p.exists(), f"{name} 已存在。用 run {name} 重跑，或用 demo --name 指定新名称")
    from .beacon import render_clip
    from .pipeline import produce

    d = validate(read(ROOT / "examples/beacon/film.json"))
    p.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=p.parent, prefix=".demo-") as tmp:
        stage = Path(tmp) / "project"
        for folder in DIRS:
            (stage / folder).mkdir(parents=True)
        voiced = not no_voice and record_takes(stage)
        if not voiced:
            music_only(stage, d)
        for shot in d["shots"]:
            render_clip(stage / "clips" / (shot["id"] + ".mkv"), shot)
        write(stage / "film.json", validate(d))
        stage.rename(p)
    with exclusive(p):
        result = produce(p)
    result["narration"] = "Windows 本地普通话" if voiced else "仅音乐、拟音和字幕"
    return result
