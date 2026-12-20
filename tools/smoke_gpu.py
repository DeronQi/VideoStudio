"""Explicit offline integration test for a fully provisioned CUDA workstation."""

from pathlib import Path
from unittest.mock import patch
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from film import doctor
from studio import common
from studio.beacon import backdrop, lighthouse, sailboat
from studio.common import require, write
from studio.plan import initialise, load
from studio.pipeline import produce
from PIL import Image


def main():
    info = doctor(gpu=True)
    print("CUDA", info["gpu"], flush=True)
    scratch = ROOT / ".work"
    scratch.mkdir(exist_ok=True)
    with (
        tempfile.TemporaryDirectory(dir=scratch, prefix="gpu-smoke-") as temp,
        patch.object(common, "PROJECTS", Path(temp)),
    ):
        p = initialise("harbour", "灯塔", 4, 1)
        # Construct the test input locally. No project or third-party reference art is required.
        frame = backdrop("sail")
        lighthouse(frame, "sail", 9.15)
        sailboat(frame, "sail", 9.15)
        Image.fromarray(frame).save(p / "art/s001.png")
        d = load(p)
        d["audio"]["asr"] = True
        d["lines"] = [dict(id="n1", at=0.47, text="灯塔亮了。")]
        d["shots"][0].update(
            action="晚霞下，一艘帆船在海面上轻轻起伏，镜头保持固定。",
            options=dict(w=640, h=352, n=49, steps=4, tile=0),
            roi=[dict(label="帆船", box=[400, 275, 426, 551])],
        )
        write(p / "film.json", d)
        try:
            result = produce(p)
            require(result["new"] == 1 and result["frames"] == 96, "合成帧数错误")
            require(result["voice_lines_checked"] == 1, "未运行听写")
            require(produce(p)["reused"] == 1, "第二次未复用合成缓存")
        except Exception:
            for log in sorted((p / "build").glob("*.jobs.log")):
                print(
                    log.name,
                    *log.read_text(encoding="utf8", errors="replace").splitlines()[-10:],
                    sep="\n",
                )
            raise
        print("OK: Qwen3-TTS, ASR, samples, Wan 49 source frames, 96 output frames, review and reuse.")


if __name__ == "__main__":
    main()
