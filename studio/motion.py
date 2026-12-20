# Offline image-to-video generation; no server, UI, or network service.
import sys
import os
import time
import re
import json
import subprocess
import logging
import gc
import hashlib
from pathlib import Path
from contextlib import contextmanager

base = Path.cwd()
runtime = Path(__file__).resolve().parents[1] / ".runtime"
sys.path.insert(0, str((runtime / "ComfyUI").resolve()))
opts = sys.argv[1:]
sys.argv = [
    sys.argv[0],
    "--disable-dynamic-vram",
    "--disable-pinned-memory",
    "--disable-xformers",
    "--bf16-vae",
    "--use-pytorch-cross-attention",
    "--reserve-vram",
    "0.72",
]
os.environ["HF_HOME"] = str(runtime / "cache")
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["TORCH_HOME"] = str(runtime / "torchcache")
os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")
logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
import comfy.options

comfy.options.enable_args_parsing()
import torch
import numpy as np

torch.set_num_threads(6)
torch.backends.cuda.matmul.allow_tf32 = True
torch.backends.cudnn.allow_tf32 = True
from PIL import Image
import nodes
import folder_paths
import comfy.model_management as mm
import comfy.utils
import comfy.latent_formats
from comfy_extras.nodes_model_advanced import ModelSamplingSD3
from comfy_extras.nodes_wan import Wan22ImageToVideoLatent
from imageio_ffmpeg import get_ffmpeg_exe

ff = get_ffmpeg_exe()
for d in ["text_encoders", "diffusion_models", "vae"]:
    folder_paths.add_model_folder_path(d, str(runtime / "wan/split_files" / d))
folder_paths.add_model_folder_path("loras", str(runtime / "wan/LoRAs/Wan22-Turbo"))
mroot = base / "build/motion"
mroot.mkdir(parents=True, exist_ok=True)
croot = base / "build/latent"
croot.mkdir(parents=True, exist_ok=True)
default_bad = "过度曝光，细节模糊，字幕，文字，快速运镜，剧烈运动，嘴巴不停说话，画面变形，长出多余的手指，多余的手臂，身体扭曲，错误肢体，扭曲的脸，过分艳丽，照片，僵硬的画面，画风改变，快速变焦，卡通3D，雕塑，突然的转场，视频噪点，水印"


def checkpoint(value, destination):
    tmp = destination.with_suffix(".pending")
    torch.save(value, tmp)
    tmp.replace(destination)


@contextmanager
def timed(message):
    then = time.time()
    print("BEGIN", message, time.strftime("%H:%M:%S"), flush=True)
    yield
    print(
        "END",
        message,
        round(time.time() - then, 2),
        "sec",
        round(mm.get_free_memory() / 2**30, 2),
        "GB free",
        flush=True,
    )


def clear():
    mm.unload_all_models()
    gc.collect()
    mm.soft_empty_cache(force=True)


def firstframe(src, w, h):
    img = src.split(":")[0]
    f = base / "art" / (img + ".png")
    with Image.open(f) as im:
        wi, he = im.size
    if ":" in src:
        side = src.split(":")[1]
        # Generic video framing for paired background art. Determine exact transition row automatically.
        ar = np.array(Image.open(f).convert("RGB"), dtype="int16")
        m = he // 2
        dif = np.abs(ar[m - 65 : m + 65, :, :] - ar[m - 66 : m + 64, :, :]).mean(axis=(1, 2))
        boundary = m - 65 + int(np.argmax(dif))
        if dif.max() < 12:
            boundary = m
        if side == "a":
            left = 0
            top = 1
            sh = boundary - 5
        else:
            left = 0
            top = boundary + 5
            sh = he - top - 1
        sw = wi
    else:
        left = 0
        top = 0
        sw = wi
        sh = he
    filters = f"crop={sw}:{sh}:{left}:{top},scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},setsar=1"
    arr = subprocess.check_output(
        [
            ff,
            "-loglevel",
            "error",
            "-i",
            str(f),
            "-vf",
            filters,
            "-frames:v",
            "1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
    )
    return (
        torch.from_numpy(np.frombuffer(arr, dtype=np.uint8).reshape((1, h, w, 3)).copy()).float()
        / 255.0
    )


def txtpath(text):
    return croot / ("text" + hashlib.sha256(text.encode()).hexdigest()[:20] + ".pt")


def prompts(jobs):
    texts = list(dict.fromkeys([s["prompt"] for s in jobs] + [default_bad]))
    texts = [s for s in texts if not txtpath(s).exists()]
    if not texts:
        return
    with timed("text encoder"):
        clip = nodes.CLIPLoader().load_clip("umt5_xxl_fp8_e4m3fn_scaled.safetensors", "wan")[0]
        for text in texts:
            with timed("encode " + hashlib.sha256(text.encode()).hexdigest()[:12]):
                cond = nodes.CLIPTextEncode().encode(clip, text)[0]
                checkpoint(cond, txtpath(text))
        del clip
        clear()


def loadvae():
    return nodes.VAELoader().load_vae("wan2.2_vae.safetensors")[0]


def latfile(j):
    return croot / ("frame_" + j["id"] + ".pt")


def latents(jobs):
    pending = [j for j in jobs if not latfile(j).exists()]
    if not pending:
        return
    with timed("VAE video conditioning"):
        vae = loadvae()
        for s in pending:
            w, h, n = s["w"], s["h"], s["n"]
            with timed("encode " + s["src"]):
                frame = firstframe(s["src"], w, h)
                conditioning = Wan22ImageToVideoLatent.execute(vae, w, h, n, 1, start_image=frame)[0]
                checkpoint(conditioning, latfile(s))
                del conditioning, frame
        del vae
        clear()


def samplefile(s):
    return croot / (s["id"] + ".pt")


def sample(jobs):
    pending = [j for j in jobs if not samplefile(j).exists()]
    if not pending:
        return
    with timed("Load motion transformer"):
        mode = "fp8_e4m3fn"
        model = nodes.UNETLoader().load_unet("wan2.2_ti2v_5B_fp16.safetensors", mode)[0]
        lora = nodes.LoraLoaderModelOnly()
        original = model
        loraset = None
    for s in pending:
        if loraset != s["strength"]:
            loraset = s["strength"]
            model = original
            if loraset:
                model = lora.load_lora_model_only(
                    original, "Wan22_TI2V_5B_Turbo_lora_rank_64_fp16.safetensors", loraset
                )[0]
        model_s = ModelSamplingSD3().patch(model, s["shift"])[0]
        pos = torch.load(txtpath(s["prompt"]), weights_only=True, map_location="cpu")
        neg = torch.load(txtpath(default_bad), weights_only=True, map_location="cpu")
        frame = torch.load(latfile(s), weights_only=True, map_location="cpu")
        with timed("sample " + s["id"]):
            lat = nodes.common_ksampler(
                model_s, s["seed"], s["steps"], s["cfg"], s["sampler"], s["scheduler"], pos, neg, frame
            )[0]
            smp = lat["samples"]
            print("LATENT", smp.shape, round(smp.std().item(), 4), flush=True)
            if not torch.isfinite(smp).all():
                raise ValueError("Diffusion produced non-finite latents")
            checkpoint(smp.cpu(), samplefile(s))
            del lat, smp, frame, model_s
    del model, original, lora
    clear()


def saveframes(s, frames):
    y = frames.clamp(0, 1).mul(255).round().to(torch.uint8).cpu().numpy()
    w, h, n = s["w"], s["h"], s["n"]
    assert len(y) == n and y.shape[1:] == (h, w, 3), y.shape
    print(
        "video",
        s["id"],
        "values",
        y[::10, ::4, ::4].mean(axis=(1, 2, 3)).round(2),
        "motion ratio",
        np.abs(np.diff(y[:, ::5, ::5].astype("float32"), axis=0)).mean(),
        flush=True,
    )
    temp = mroot / (s["id"] + "_tmp.mkv")
    ffargs = [
        ff,
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-s",
        f"{w}x{h}",
        "-r",
        "24",
        "-pix_fmt",
        "rgb24",
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "6",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv444p",
        "-crf",
        "10",
        "-vf",
        "scale=out_color_matrix=bt709",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        str(temp),
    ]
    p = subprocess.Popen(ffargs, stdin=subprocess.PIPE)
    for img in y:
        p.stdin.write(img.tobytes())
    p.stdin.close()
    assert p.wait() == 0
    temp.replace(mroot / (s["id"] + ".mkv"))
    (mroot / (s["id"] + ".json")).write_text(
        json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8"
    )


def decode(jobs):
    with timed("VAE video decode"):
        vae = loadvae()
        for s in jobs:
            with timed("decode " + s["id"]):
                z = torch.load(samplefile(s), map_location="cpu", weights_only=True)
                if s["amp"] != 1.0:
                    fmt = comfy.latent_formats.Wan22()
                    z[:, :, 1:] = fmt.process_out(fmt.process_in(z[:, :, 1:]) * s["amp"])
                if s.get("tile"):
                    frames = nodes.VAEDecodeTiled().decode(
                        vae, {"samples": z}, s["tile"], s.get("overlap", 128), s.get("ttile", 256), 12
                    )[0]
                else:
                    frames = nodes.VAEDecode().decode(vae, {"samples": z})[0]
                saveframes(s, frames)
                del z, frames
        del vae
        clear()


if __name__ == "__main__":
    jobs = json.loads(Path(opts[0]).read_text(encoding="utf8"))
    for job in jobs:
        if not re.fullmatch("[0-9a-f]{64}", job["id"]) or not re.fullmatch(
            "[a-zA-Z0-9_-]+(:[ab])?", job["src"]
        ):
            raise ValueError("Invalid input")
    print("jobs", len(jobs), flush=True)
    with torch.inference_mode():
        prompts(jobs)
        latents(jobs)
        for i in range(0, len(jobs), 5):
            chunk = jobs[i : i + 5]
            sample(chunk)
            decode(chunk)
