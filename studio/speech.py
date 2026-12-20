"""Isolated custom-voice worker. A seed belongs to a line, not to the batch position."""

import json
import sys
from pathlib import Path
import re
import numpy as np
import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel


def main():
    root = Path(__file__).resolve().parents[1]
    jobs = json.loads(Path(sys.argv[1]).read_text(encoding="utf8"))
    torch.set_num_threads(5)
    torch.backends.cuda.matmul.allow_tf32 = True
    model = Qwen3TTSModel.from_pretrained(
        str(root / ".runtime/qwen"),
        device_map="cuda:0",
        dtype=torch.bfloat16,
        attn_implementation="sdpa",
        local_files_only=True,
    )
    dest = Path("build/speech")
    dest.mkdir(exist_ok=True, parents=True)
    for i, item in enumerate(jobs):
        name = item["id"]
        if not re.fullmatch("[a-f0-9]{64}", name):
            raise ValueError("Invalid cache key")
        print(i + 1, len(jobs), name[:12], flush=True)
        torch.manual_seed(item["seed"])
        np.random.seed(item["seed"] % 2**32)
        with torch.inference_mode():
            wavs, sr = model.generate_custom_voice(
                text=[item["text"]],
                language=["Chinese"],
                speaker=[item["speaker"]],
                instruct=[item["instruct"]],
                max_new_tokens=min(640, max(48, len(item["text"]) * 6 + 24)),
                temperature=item["temperature"],
                top_p=0.93,
                top_k=40,
                repetition_penalty=1.06,
                subtalker_temperature=0.76,
                subtalker_top_p=0.93,
            )
        data = np.asarray(wavs[0], dtype="float32")
        if not np.all(np.isfinite(data)) or not len(data) or np.max(abs(data)) < 0.001:
            raise ValueError("Empty or invalid speech")
        tmp = dest / (name + ".part.wav")
        sf.write(tmp, data, sr, subtype="FLOAT")
        tmp.replace(dest / (name + ".wav"))


if __name__ == "__main__":
    main()
