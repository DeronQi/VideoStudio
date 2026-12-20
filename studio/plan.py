"""Validate a complete edit before GPU work. Time is in seconds, exposure is at frame/24."""

import math
from .common import FPS, ident, require, read, write, project

PRESETS = {
    "preview": dict(w=640, h=352, steps=4, tile=0),
    "final": dict(w=1280, h=704, steps=6, tile=704),
}
BASE = dict(cfg=1.0, shift=5.0, strength=0.94, sampler="euler", scheduler="simple", amp=1.0)
MOTION_KEYS = {
    "w",
    "h",
    "n",
    "steps",
    "cfg",
    "shift",
    "strength",
    "sampler",
    "scheduler",
    "amp",
    "tile",
    "overlap",
    "ttile",
    "seed",
}
DIRS = ("art", "clips", "audio", "takes", "sfx", "build")
FOLEY = {"pencil", "cloth", "bird", "phone", "cicada", "air", "step", "bubbles"}
ROLES = {
    "N": {
        "speaker": "Serena",
        "instruct": "普通话，自然温暖、平静有停顿，像和朋友谈一件亲身经历的事，避免播音腔。",
    }
}


def initialise(name, title, seconds, count=None):
    p = project(name)
    require(
        title.strip() and seconds >= 2 and abs(round(seconds * FPS) - seconds * FPS) < 1e-5,
        "标题不能为空，时长需至少两秒且可精确到帧",
    )
    if count is None:
        count = max(1, round(seconds * FPS / 104))
    require(1 <= count <= round(seconds * FPS), "镜头数超出范围")
    points = [round(seconds * FPS * i / count) / FPS for i in range(count + 1)]
    shots = []
    for i in range(count):
        sid = f"s{i + 1:03}"
        shots.append(
            dict(
                id=sid,
                source=sid,
                kind="wan",
                begin=points[i],
                finish=points[i + 1],
                draw="",
                action="",
                risks=[],
                lens=[1, 1],
                point=[0.5, 0.5],
            )
        )
    data = dict(
        version=1,
        title=title.strip(),
        seconds=seconds,
        fade_in=round(min(0.77, seconds * 0.04), 3),
        fade_out=round(min(1.61, seconds * 0.06), 3),
        style="细腻的中国手绘动画，水粉笔触，自然光，保持角色外观、年龄、衣着与色调一致。",
        roles=ROLES,
        audio={"mode": "compose", "music": "score", "duck_db": 5, "seed": 830},
        lines=[],
        shots=shots,
    )
    p.mkdir(parents=True, exist_ok=False)
    for folder in DIRS:
        (p / folder).mkdir()
    write(p / "film.json", data)
    return p


def validate_captions(captions, duration):
    prev = 0.0
    for a, b, text, who in captions:
        require(
            0 <= prev <= a + 1e-6 and 0 <= a < b <= duration and b - a >= 1 / FPS,
            f"字幕时间错误 {who} {a}–{b}",
        )
        require(
            text.strip() and len(text) <= 38 and "\n" not in text and "|" not in text,
            f"字幕过长或含未处理分隔符 {who}",
        )
        prev = b


def validate(data):
    require(data["version"] == 1, "不支持的 film.json 版本")
    end = data["seconds"]
    require(
        end >= 2 and math.isclose(end * FPS, round(end * FPS), abs_tol=1e-6),
        "时长需至少 2 秒，且能以 24 fps 准确表达",
    )
    require(data["title"].strip(), "片名不能为空")
    left = data.get("fade_in", 0.77)
    right = data.get("fade_out", min(1.61, end / 4))
    require(0 <= left and 0 <= right and left + right <= end, "淡入、淡出需为非负秒数且合计不超过片长")
    layout = data.get("title_layout", [])
    lines = data.get("title_lines") or [data["title"]]
    require(1 <= len(lines) <= 2 and all(s.strip() for s in lines), "title_lines 最多两行")
    if layout:
        require(
            len(layout) == len(lines)
            and all(
                0 <= x < 1750 and 0 <= y < 1010 and 30 <= size <= 300 and 0 <= track <= 40
                for x, y, size, track in layout
            ),
            "片名布局无效",
        )
    shots = data["shots"]
    require(
        shots and shots[0]["begin"] == 0 and abs(shots[-1]["finish"] - end) < 1e-6,
        "镜头须覆盖从 0 到片尾",
    )
    seen = set()
    for i, j in enumerate(shots):
        sid = ident(j["id"])
        require(sid.lower() not in seen, "镜头号重复 " + sid)
        seen.add(sid.lower())
        a, b = j["begin"], j["finish"]
        require(0 <= a < b <= end and b - a >= 1 / FPS, "镜头时长错误 " + sid)
        if i:
            last = shots[i - 1]
            require(
                last["begin"] < a <= last["finish"] + 1e-6 and last["finish"] <= b,
                "时间错序或有空洞 " + sid,
            )
        if i >= 2:
            require(shots[i - 2]["finish"] <= a + 1e-6, "不支持三层叠化 " + sid)
        require(j["kind"] in ["wan", "clip", "still"], "kind 仅支持 wan/clip/still")
        ident(j.get("motion", sid))
        source = j.get("source", sid).split(":")
        ident(source[0])
        require(
            len(source) == 1 or (len(source) == 2 and source[1] in ("a", "b")), "双联画须指定 :a 或 :b"
        )
        if "title" in j:
            x, y = j["title"]
            require(a <= x < y <= b, "片名需在该镜内 " + sid)
        if j["kind"] == "wan":
            opts = j.get("options", {})
            require(set(opts) <= MOTION_KEYS, f"{sid} 不支持的 options {set(opts) - MOTION_KEYS}")
            for k, v in opts.items():
                if k in ("w", "h"):
                    require(type(v) is int and v >= 128 and v % 32 == 0, "宽高为 32 的倍数，至少 128")
                if k == "n":
                    require(type(v) is int and v >= 5 and v % 4 == 1, "Wan 帧数应为 4k+1")
                if k == "steps":
                    require(type(v) is int and 1 <= v <= 100, "steps 应在 1—100 内")
        for k in ("point", "point2"):
            if k in j:
                require(len(j[k]) == 2 and all(0 <= v <= 1 for v in j[k]), "构图锚点越界 " + sid)
        require(
            len(j.get("lens", [1, 1])) == 2 and min(j.get("lens", [1, 1])) >= 1,
            "镜头变焦不得露出画面边缘 " + sid,
        )
        if "rate" in j:
            rate = j["rate"]
            require(
                rate[0] == [0, 0]
                and rate[-1] == [1, 1]
                and all(x < u and y <= v for (x, y), (u, v) in zip(rate, rate[1:])),
                "速率曲线需从 [0,0] 单调递增至 [1,1] " + sid,
            )
        for item in j.get("roi", []):
            x, y, w, h = item["box"]
            require(
                x >= 0 and y >= 0 and w > 0 and h > 0 and x + w <= 1920 and y + h <= 1080,
                "检查框越界 " + sid,
            )
    sound = data["audio"]
    require(sound["mode"] in ("compose", "master", "locked"), "audio.mode 仅支持 compose/master/locked")
    if sound["mode"] != "compose":
        validate_captions(data.get("captions", []), end)
    else:
        require(
            sound.get("music", "score") in ("score", "file", "notes", "synth"),
            "配乐应为 score/notes/synth/file",
        )
        require(0 <= sound.get("duck_db", 5) <= 20, "音乐闪避应在 0 到 20 dB 之间")
        for fx in sound.get("effects", []):
            ident(fx["id"])
            require(("at" in fx) != ("sync" in fx), "音效用 at 或 sync 定位，二选一")
            if "sync" in fx:
                sync = fx["sync"]
                require(
                    sync["line"] in {line["id"] for line in data.get("lines", [])},
                    "引用的音效台词不存在",
                )
                require(sync.get("edge", "start") in ("start", "end"), "edge 仅支持 start 或 end")
            if "synth" in fx:
                require(
                    fx["synth"] in FOLEY and fx.get("duration", 0.5) >= 0.15, "未知合成音效或时长过短"
                )
                require(fx.get("offset", 0) == 0, "合成拟音不需要素材偏移")
            require(
                0 <= fx.get("at", 0) < end
                and 0 < fx.get("duration", 1)
                and fx.get("offset", 0) >= 0
                and fx.get("fade", 0.08) >= 0
                and -1 <= fx.get("pan", 0) <= 1,
                "音效时间错误",
            )
    line_ids = set()
    for item in data.get("lines", []):
        name = ident(item["id"])
        require(name.lower() not in line_ids, "台词号重复 " + name)
        line_ids.add(name.lower())
        require(
            all(x.strip() for x in item["text"].split("|")) and "\n" not in item["text"],
            "台词存在空分句 " + name,
        )
        require(item.get("role", "N") in data.get("roles", ROLES), "缺少角色 " + name)
        require(0 <= item.get("at", 0) < end and item.get("gap", 0.4) >= 0, "台词时间错误 " + name)
        if "take" in item:
            ident(item["take"])
    return data


def load(p):
    return validate(read(p / "film.json"))


def art_path(p, j):
    return p / "art" / (ident(j.get("source", j["id"]).split(":")[0]) + ".png")


def clip_path(p, j):
    return p / "clips" / (ident(j.get("motion", j["id"])) + ".mkv")


def queue(p, d):
    rows = {}
    for j in d["shots"]:
        if j["kind"] == "clip":
            continue
        name = art_path(p, j).stem
        item = rows.setdefault(
            name, dict(file=f"art/{name}.png", shots=[], ready=art_path(p, j).exists(), prompts=[])
        )
        item["shots"].append(j["id"])
        if j.get("draw", "").strip():
            item["prompts"].append(
                dict(source=j.get("source", j["id"]), prompt=j["draw"], risks=j.get("risks", []))
            )
    manifest = dict(style=d.get("style", ""), cast=d.get("cast", {}), images=list(rows.values()))
    write(p / "build/art-queue.json", manifest)
    return dict(
        art=len(rows), pending=sum(not x["ready"] for x in rows.values()), path="build/art-queue.json"
    )


def missing(p, data):
    needs = []
    for j in data["shots"]:
        if j["kind"] == "wan" and not j.get("action", "").strip():
            needs.append(j["id"] + ".action")
        f = clip_path(p, j) if j["kind"] == "clip" else art_path(p, j)
        if not f.is_file():
            needs.append(f.relative_to(p).as_posix())
    a = data["audio"]
    if a["mode"] == "compose":
        if not data.get("lines"):
            needs.append("lines")
        for line in data.get("lines", []):
            if line.get("take") and not (p / "takes" / (line["take"] + ".wav")).is_file():
                needs.append("takes/" + line["take"] + ".wav")
        files = {"file": "music.wav", "notes": "notes.json"}
        if a.get("music") in files and not (p / "audio" / files[a["music"]]).is_file():
            needs.append("audio/" + files[a["music"]])
        for fx in a.get("effects", []):
            if "synth" not in fx and not (p / "sfx" / (fx["id"] + ".wav")).is_file():
                needs.append("sfx/" + fx["id"] + ".wav")
    else:
        name = "audio/" + ("locked.mp4" if a["mode"] == "locked" else "master.wav")
        if not (p / name).is_file():
            needs.append(name)
    return list(dict.fromkeys(needs))
