"""Download selected assets to the project runtime, never on import or on a normal render."""

from pathlib import Path
import argparse
import hashlib
import json
import time
import random
import threading
import concurrent.futures

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".runtime"
MANIFEST = json.loads((ROOT / "tools/models.json").read_text(encoding="utf8"))
MANIFEST.update(json.loads((ROOT / "tools/samples.json").read_text(encoding="utf8")))


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(name, d, workers=4, verify_only=False):
    target = (CACHE / name).resolve()
    if not target.is_relative_to(CACHE.resolve()):
        raise ValueError("Path outside cache")
    size = int(d["size"])

    def ok(p):
        return p.is_file() and p.stat().st_size == size and digest(p) == d["sha256"]

    if ok(target):
        print("verified", name, flush=True)
        return
    if target.exists():
        raise ValueError(f"Unexpected file {name}. Move it aside and retry.")
    if verify_only:
        raise FileNotFoundError(name)
    import requests

    print("fetch", name, round(size / 2**20, 1), "MiB", flush=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    mark = part.with_suffix(".chunks")
    step = (16 if name.startswith("torch/") else 32) << 20
    current = f"{size}:{step}:{d['sha256']}"
    if not part.exists():
        with part.open("wb") as f:
            f.truncate(size)
        mark.write_text(current + "\n", encoding="ascii")
    records = mark.read_text(encoding="ascii").splitlines() if mark.exists() else []
    if not records or records[0] != current or part.stat().st_size != size:
        raise RuntimeError("Move stale .part and .chunks aside for " + name)
    complete = {int(a) for a in records[1:] if a.isdecimal()}
    lock = threading.Lock()

    def chunk(start):
        if start in complete:
            return
        end = min(size, start + step) - 1
        url = d["url"]
        headers = {"Accept-Encoding": "identity"}
        if size > step:
            url += (
                f"?range={start}-{end}"
                if name.startswith("torch/")
                else f"?download=true&chunk={start}"
            )
            headers["Range"] = f"bytes={start}-{end}"
        for attempt in range(9):
            try:
                with requests.get(url, headers=headers, stream=True, timeout=(18, 110)) as res:
                    res.raise_for_status()
                    if size > step and (
                        res.status_code != 206
                        or res.headers.get("Content-Range") != f"bytes {start}-{end}/{size}"
                    ):
                        raise ValueError("server did not return the requested byte range")
                    data = res.content
                    if len(data) != end - start + 1:
                        raise IOError("short response")
                with lock:
                    with part.open("r+b") as f:
                        f.seek(start)
                        f.write(data)
                    with mark.open("a", encoding="ascii") as f:
                        f.write(str(start) + "\n")
                    complete.add(start)
                    if len(complete) % 12 == 0:
                        print(name, len(complete), "/", (size + step - 1) // step, flush=True)
                return
            except (OSError, ValueError) as exc:
                if attempt == 8:
                    raise RuntimeError(
                        f"{name} offset {start}: {type(exc).__name__}. Rerun to resume."
                    ) from None
                time.sleep(min(2**attempt, 18) + random.random())

    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        list(pool.map(chunk, range(0, size, step)))
    if not ok(part):
        mark.write_text(current + "\n", encoding="ascii")
        raise RuntimeError("SHA256 mismatch " + name + "; next run will redownload")
    part.replace(target)
    mark.unlink(missing_ok=True)
    print("ready", name, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("groups", nargs="+", choices=["wan", "qwen", "torch", "qa", "asr", "samples"])
    p.add_argument("--verify", action="store_true")
    p.add_argument("--workers", type=int, choices=range(1, 13), default=4)
    args = p.parse_args()
    for group in dict.fromkeys(args.groups):
        for n, v in MANIFEST.items():
            if n.startswith(group + "/"):
                fetch(n, v, args.workers, args.verify)


if __name__ == "__main__":
    main()
