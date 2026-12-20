"""Locate isolated jumps in the source (before the graded timeline). No frame changes."""

import argparse
import sys
from pathlib import Path
import cv2
import numpy as np
import av
from scipy.ndimage import median_filter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from studio.common import key, project, write, read, sha, exclusive
from studio.plan import load
from studio.media import prepare_shots


def track(src):
    grid = (
        np.stack(np.meshgrid(np.arange(7, 319, 12), np.arange(7, 171, 12)), axis=-1)
        .reshape(-1, 1, 2)
        .astype("float32")
    )
    prev = None
    result = []
    with av.open(str(src)) as c:
        stream = c.streams.video[0]
        stream.codec_context.thread_count = 3
        stream.codec_context.thread_type = "AUTO"
        for i, frame in enumerate(c.decode(video=0)):
            cur = frame.reformat(width=320, height=176, format="gray").to_ndarray()
            if prev is not None:
                pts, ok, err = cv2.calcOpticalFlowPyrLK(
                    prev, cur, grid, None, winSize=(15, 15), maxLevel=2
                )
                valid = (ok == 1) & (err < 20)
                vec = (pts - grid)[valid]
                if len(vec) < 10:
                    vec = np.zeros((1, 2), np.float32)
                dx, dy = np.median(vec, axis=0)
                mad = np.median(np.linalg.norm(vec - (dx, dy), axis=1))
                result.append([i, cv2.absdiff(cur, prev).mean(), dx, dy, mad, len(vec)])
            prev = cur
    return np.array(result, dtype=float).round(4)


def find_jumps(q):
    if len(q) < 8:
        return []
    velocity = np.linalg.norm(q[:, 2:4], axis=1)
    median = median_filter(velocity, 7, mode="nearest")
    change = q[:, 1]
    reference = median_filter(change, 7, mode="nearest")
    score = (velocity - median) / np.maximum(median, 0.40)
    hit = (
        (score > 0.26)
        & (velocity > 0.42)
        & ((change / np.maximum(reference, 0.2)) > 1.13)
        & (q[:, 4] < 0.9)
        & (q[:, 0] > 5)
        & (q[:, 0] < len(q) - 2)
        & (q[:, 5] >= 10)
    )
    return [int(e) for e in q[hit, 0]]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("name")
    cli.add_argument("--only", nargs="+")
    cli.add_argument("--preview", action="store_true")
    args = cli.parse_args()
    p = project(args.name)
    d = load(p)
    cv2.setNumThreads(3)
    notes = []
    output = p / "build/cadence"
    version = sha(__file__)
    profile = "preview" if args.preview else "final"
    with exclusive(p):
        for j in prepare_shots(p, d, profile, generate=False, select=args.only):
            if j["kind"] == "still":
                continue
            f = output / (key(version, j["_sha"]) + ".json")
            if not f.exists():
                records = track(j["_file"])
                write(f, records.tolist())
            jumps = find_jumps(np.array(read(f)))
            a, b = j.get("range", [0, j["_n"] - 1])
            candidates = [j["_n"] - x if j.get("reverse_time") else x for x in jumps]
            used = sorted(x for x in candidates if a < x <= b)
            notes.append(
                dict(
                    id=j["id"],
                    playback_frames=used,
                    has_correction=bool(j.get("phase") or j.get("cadence")),
                    raw_source_frames=jumps,
                    metrics=f.name,
                )
            )
        file = output / ("selection.json" if args.only else profile + ".json")
        write(file, notes)
    print(
        "sources",
        len(notes),
        "flagged",
        sum(bool(j["playback_frames"]) for j in notes),
        "details",
        file,
    )


if __name__ == "__main__":
    main()
