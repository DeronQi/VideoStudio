"""Exercise the real renderer, muxer and revision cache on disposable synthetic fixtures."""

from pathlib import Path
from unittest.mock import patch
import sys
import tempfile
import subprocess
import numpy as np
import soundfile as sf
from imageio_ffmpeg import get_ffmpeg_exe

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from studio import common
from studio.common import SR, write, sha, require
from studio.plan import initialise, load
from studio.pipeline import produce, revise, publish
from studio.compose import packet_digest


def main():
    parent = ROOT / ".work"
    parent.mkdir(exist_ok=True)
    with (
        tempfile.TemporaryDirectory(dir=parent, prefix="smoke-") as tmp,
        patch.object(common, "PROJECTS", Path(tmp)),
    ):
        p = initialise("sample", "管线测试", 6.5, 3)
        d = load(p)
        # A deterministic moving test chart and two tones test sync, not narrative quality.
        subprocess.run(
            [
                get_ffmpeg_exe(),
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=640x352:rate=24:duration=2.5",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                str(p / "clips/chart.mkv"),
            ],
            check=True,
        )
        t = np.arange(round(1.2 * SR)) / SR
        wave = 0.28 * np.sin(2 * np.pi * (230 + 45 * t) * t) * np.sin(np.pi * t / 1.2) ** 2
        sf.write(p / "takes/tone.wav", wave, SR)
        sf.write(p / "sfx/chime.wav", wave[: SR // 4], SR)
        d.update(
            audio=dict(
                mode="compose", music="synth", asr=False, effects=[dict(id="chime", at=3.1, db=-30)]
            ),
            lines=[
                dict(id="n1", take="tone", at=0.78, text="时间|刻度"),
                dict(id="n2", take="tone", at=4.14, text="校验尾声"),
            ],
        )
        for j in d["shots"]:
            j.update(kind="clip", motion="chart", flow=False)
        d["shots"][0].update(finish=2.44, title=[0.18, 2.34])
        d["shots"][1].update(roi=[dict(label="中心", box=[768, 432, 384, 216])])
        write(p / "film.json", d)
        first = produce(p)
        require(first["new"] == 3 and first["frames"] == 156, "初次合成失败")
        require(produce(p)["reused"] == 3, "无变化时未复用")
        first_audio = packet_digest(first["movie"])
        d["audio"]["seed"] = 97
        write(p / "film.json", d)
        remixed = produce(p)
        require(
            remixed["new"] == 0 and packet_digest(remixed["movie"]) != first_audio,
            "改配乐影响了画面，或声音没有改变",
        )
        keep = sha(remixed["movie"])
        q = Path(revise(p, "sample-v2")["project"])
        d2 = load(q)
        d2["shots"][2].update(lens=[1.09, 1.12])
        write(q / "film.json", d2)
        revised = produce(q)
        require(
            revised["new"] == 1 and revised["reused"] == 2 and revised["audio_locked"],
            "局部返工或音频锁定失效",
        )
        require(
            sha(remixed["movie"]) == keep and sha(revised["movie"]) != keep, "原片被覆盖或画面未更新"
        )
        require(
            packet_digest(revised["movie"]) == packet_digest(remixed["movie"]), "AAC 数据包或时码变化"
        )
        # Simulated approval for an internal test chart only.
        receipt = publish(q, reviewed=True)
        require(sha(receipt["movie"]) == sha(revised["movie"]), "交付校验失败")
        print(
            "OK: 156 frames, 3 cuts, dialogue slots + music + SFX, reuse 3/3, music-only reuse 3/3, revision reuse 2/3; AAC and timestamps identical."
        )


if __name__ == "__main__":
    main()
