"""Project paths, file integrity, progress and local worker boundaries."""

from __future__ import annotations
import contextlib
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ROOT / "projects"
RUNTIME = ROOT / ".runtime"
GPU = ROOT / ".cine" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
FPS, WIDTH, HEIGHT, SR = 24, 1920, 1080, 48000
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"{p}{n}" for p in ("COM", "LPT") for n in range(1, 10))}


def require(test, message):
    if not test:
        raise ValueError(message)


def ident(s):
    require(
        isinstance(s, str)
        and re.fullmatch(r"[A-Za-z0-9][\w-]{0,63}", s, re.ASCII)
        and s.upper() not in RESERVED,
        f"标识须为 1–64 位英文、数字、下划线或连字符，首位用字母或数字。收到 {s!r}",
    )
    return s


def project(name):
    base = PROJECTS.resolve()
    p = (base / ident(name)).resolve()
    require(p.parent == base, "项目路径不在 projects 下")
    return p


def read(path):
    return json.loads(
        Path(path).read_text(encoding="utf-8-sig"),
        parse_constant=lambda value: require(False, f"非法数字 {value}"),
    )


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    tmp.replace(path)


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def key(*objects):
    raw = json.dumps(
        objects, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def event(p, step, **info):
    state = dict(time=time.strftime("%Y-%m-%dT%H:%M:%S%z"), stage=step, **info)
    write(p / "build/status.json", state)
    with (p / "build/events.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(state, ensure_ascii=False) + "\n")


@contextlib.contextmanager
def exclusive(p):
    """Kernel lock releases on crash. No PID files to delete after interruption."""
    (p / "build").mkdir(exist_ok=True, parents=True)
    with (p / "build/.lock").open("a+b") as lock:
        if lock.tell() == 0:
            lock.write(b"\0")
            lock.flush()
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError(f"{p.name} 正在执行，先用 status 查看进度") from None
        try:
            yield
        except BaseException as e:
            event(p, "error", message=str(e)[:380])
            raise


def launch(p, worker, jobs):
    if not jobs:
        return
    require(GPU.is_file(), "缺少 .cine，请按 README 安装本地生成环境")
    queue = p / "build" / (worker + ".jobs.json")
    write(queue, jobs)
    log = queue.with_suffix(".log")
    env = dict(
        os.environ,
        PYTHONUTF8="1",
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        GRADIO_ANALYTICS_ENABLED="False",
        HF_HOME=str(RUNTIME / "hf"),
        TORCH_HOME=str(RUNTIME / "torchcache"),
    )
    event(p, worker, pending=len(jobs), log=log.name)
    with log.open("a", encoding="utf-8") as out:
        print(time.ctime(), len(jobs), "jobs", file=out, flush=True)
        proc = subprocess.run(
            [str(GPU), str(ROOT / "studio" / (worker + ".py")), str(queue)],
            cwd=p,
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
        )
    require(proc.returncode == 0, f"{worker} 失败，请查看 {log} 末尾并重跑原命令")
