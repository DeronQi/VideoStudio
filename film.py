"""视频制作命令行。建议通过仓库根目录下的 studio.ps1 调用。"""

import argparse
import json
from pathlib import Path
import sys
import subprocess
from studio.common import ROOT, RUNTIME, GPU, project, ident, read, require, exclusive, sha, event
from studio.plan import initialise, load, missing, queue


def doctor(gpu=False, hashes=False):
    import av
    import cv2
    import moderngl
    from imageio_ffmpeg import get_ffmpeg_exe
    from studio.lettering import font

    gl = moderngl.create_standalone_context(require=430)
    out = dict(
        python=sys.version.split()[0],
        av=av.__version__,
        opencv=cv2.__version__,
        opengl=gl.info["GL_RENDERER"],
        font=Path(font("NotoSerifSC-VF.ttf", 60).path).name,
        ffmpeg=subprocess.check_output([get_ffmpeg_exe(), "-version"])
        .decode()
        .splitlines()[0]
        .split()[2],
    )
    gl.release()
    data = read(ROOT / "tools/models.json")
    data.update(read(ROOT / "tools/samples.json"))
    installed = {}
    for path, info in data.items():
        group = path.split("/")[0]
        dest = RUNTIME / path
        valid = dest.is_file() and dest.stat().st_size == info["size"]
        if valid and hashes:
            valid = sha(dest) == info["sha256"]
        installed[group] = installed.get(group, True) and valid
    out["assets_sha256" if hashes else "assets_by_size"] = installed
    if gpu:
        require(GPU.exists(), "未安装 .cine")
        location = RUNTIME / "ComfyUI"
        commit = subprocess.check_output(
            ["git", "-C", str(location), "rev-parse", "HEAD"], text=True
        ).strip()
        require(commit == read(ROOT / "tools/runtime.json")["commit"], "ComfyUI 版本不匹配")
        info = subprocess.check_output(
            [
                str(GPU),
                "-c",
                "import torch,json; print(json.dumps([torch.__version__,torch.cuda.get_device_name(),round(torch.cuda.get_device_properties(0).total_memory/2**30,1)]))",
            ],
            text=True,
        )
        out["gpu"] = json.loads(info)
        require(
            all(installed[x] for x in ("wan", "qwen", "qa", "asr", "samples")),
            f"本地模型或采样缺失 {installed}",
        )
    if hashes:
        require(all(installed.values()), f"存在未安装或校验失败的资源 {installed}")
    return out


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="stage", required=True)
    doc = sub.add_parser("doctor", help="检查运行环境和本地资源")
    doc.add_argument("--gpu", action="store_true")
    doc.add_argument("--hash", action="store_true", help="逐个读取文件校验 SHA-256")
    demo = sub.add_parser("demo", help="生成 12 秒《归航》样片和审片页，无须下载模型")
    demo.add_argument("--name", default="beacon", help="新项目名，默认 beacon")
    demo.add_argument("--no-voice", action="store_true", help="仅用配乐、拟音和字幕，跳过系统语音")

    def cmd(stage, hint):
        parser = sub.add_parser(stage, help=hint)
        parser.add_argument("project", help="projects/ 下的英文项目名")
        return parser

    init = cmd("init", "按帧生成空白分镜")
    init.add_argument("--title", required=True)
    init.add_argument("--seconds", type=float, default=300)
    init.add_argument("--shots", type=int)
    cmd("status", "读取简要进度和缺项")
    cmd("plan", "校验分镜，生成待画清单")
    imp = cmd("clip", "将外部视频转为 24 fps 无声剪辑中间片")
    imp.add_argument("id")
    imp.add_argument("source", type=Path)
    cmd("voice", "逐句配音、听写、配乐及混音")
    for op, hint in (
        ("animate", "分批生成 Wan 动态镜头"),
        ("run", "从素材到成片及审片报告"),
        ("review", "仅检查已有结果"),
    ):
        job = cmd(op, hint)
        job.add_argument("--preview", action="store_true", help="960×540 审片，不供交付")
        if op == "animate":
            job.add_argument("--only", nargs="+", help="只做这些镜头")
        else:
            job.add_argument("--quick", action="store_true", help="减少人脸抽样，用于试片")
            job.add_argument("--refresh", action="store_true", help="强制重新生成质检资料")
    rev = cmd("revise", "创建独立新版本，默认锁定原音轨")
    rev.add_argument("new")
    rev.add_argument("--remix", action="store_true")
    pub = cmd("release", "确认复核后交付 final，拒绝覆盖不同成片")
    pub.add_argument("--reviewed", action="store_true", help="确认已看完审片结果并完成复核")
    pub.add_argument("--notes", type=Path, help="选用审片页导出的全片复核记录")
    verify = cmd("verify", "从磁盘逐帧核验成片格式、声音和时间戳")
    verify.add_argument("--file", type=Path)
    a = cli.parse_args()
    if a.stage == "doctor":
        return doctor(a.gpu, a.hash)
    if a.stage == "demo":
        from studio.demo import create_demo

        return create_demo(a.name, a.no_voice)
    if a.stage == "init":
        p = initialise(a.project, a.title, a.seconds, a.shots)
        return dict(project=str(p), edit=str(p / "film.json"), shots=len(load(p)["shots"]))
    p = project(a.project)
    require((p / "film.json").is_file(), f"未找到 {p}/film.json")
    if a.stage == "status":
        status = p / "build/status.json"
        progress = read(status) if status.is_file() else dict(stage="initial")
        worker = progress.get("stage")
        if worker in {"motion", "speech"}:
            folder = p / "build" / worker
            jobs = read(p / "build" / (worker + ".jobs.json"))
            extensions = (".mkv", ".json") if worker == "motion" else (".wav",)
            done = sum(
                all((folder / (ident(job["id"]) + ext)).is_file() for ext in extensions) for job in jobs
            )
            progress.update(completed=done, pending=len(jobs) - done, of=len(jobs))
        d = load(p)
        needs = missing(p, d)
        return dict(
            shots=len(d["shots"]),
            lines=len(d.get("lines", [])),
            seconds=d["seconds"],
            missing=len(needs),
            sample=needs[:5],
            last=progress,
        )
    if a.stage == "verify":
        from studio.checks import verify_streams

        d = load(p)
        file = a.file or p / "build/final/film.mp4"
        return verify_streams(
            file,
            d["seconds"],
            locked=p / "audio/locked.mp4" if d["audio"]["mode"] == "locked" else None,
        )
    with exclusive(p):
        from studio.pipeline import produce, publish, revise

        if a.stage == "plan":
            d = load(p)
            needs = missing(p, d)
            return dict(**queue(p, d), missing=len(needs), sample=needs[:8])
        if a.stage == "clip":
            from studio.media import normalise

            return normalise(a.source, p / "clips" / (ident(a.id) + ".mkv"))
        if a.stage == "voice":
            from studio.sound import prepare_audio

            d = load(p)
            require(d["audio"]["mode"] != "compose" or d.get("lines"), "请先填写 lines")
            master, subs, report = prepare_audio(p, d)
            event(p, "audio-ready", cues=len(subs))
            return dict(
                audio=str(master), cues=len(subs), listen=[r["id"] for r in report if r["flags"]]
            )
        if a.stage == "animate":
            from studio.media import prepare_shots

            prepared = prepare_shots(p, load(p), "preview" if a.preview else "final", select=a.only)
            event(p, "animation-ready", shots=len(prepared))
            return dict(
                shots=len(prepared),
                frames=sum(j["_n"] for j in prepared),
                files=[str(j["_file"]) for j in prepared] if a.only else [],
            )
        if a.stage == "revise":
            return revise(p, a.new, a.remix)
        if a.stage == "release":
            return publish(p, a.reviewed, a.notes)
        return produce(p, "preview" if a.preview else "final", a.quick, a.refresh, a.stage == "review")


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (
        ValueError,
        FileNotFoundError,
        FileExistsError,
        KeyError,
        RuntimeError,
        subprocess.CalledProcessError,
    ) as e:
        print(f"操作未完成 · {type(e).__name__} · {e}", file=sys.stderr)
        sys.exit(2)
