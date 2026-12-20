"""Aggregate a selected range of local Codex turns. No prompt, path, output contents or IDs are exported."""

from __future__ import annotations
import argparse
import csv
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path


def by_code(source, name, images, audio, generated):
    """One main purpose per request. For mixed scripts this is a classification, never a billing tag."""
    if name == "wait":
        return "等待或取回结果"
    if name == "compact":
        return "压缩上下文"
    if name == "final":
        return "交付回复"
    if not name:
        return "其他模型请求"
    if name not in ("exec", "functions.exec"):
        return "其他工具"
    if (images and generated) or "image_gen__imagegen(" in source:
        return "发起原画生成"
    if audio:
        return "试听音频"
    if images:
        return "查看画面"
    if "web__run(" in source or "plugin_management" in source:
        return "检索资料与工具"
    if (
        "apply_patch(" in source
        or "*** Update File:" in source
        or ("Set-Content " in source and len(source) > 480)
    ):
        return "编写脚本与配置"
    if "tools.write_stdin(" in source:
        return "查询进度与状态"
    if re.search(
        r"(Get-Content .{0,170}(\.log\b|[-]Tail )|Get-Process |nvidia-smi|\.HasExited|Get-Job\b)",
        source,
        re.I,
    ) and not re.search(r"(scripts/[\w-]+\.py\b|pip install|uv (pip|venv)|Set-Content )", source, re.I):
        return "查询进度与状态"
    if re.search(
        r"(?:studio\.ps1|film\.py|tools[/\\][\w.-]+\.py|python(?:\.exe)? -c|uv (?:pip|venv)|\.venv[/\\]|winget |pip install|ffmpeg |git clone)",
        source,
        re.I,
    ):
        return "运行程序与环境配置"
    if "exec_command(" in source:
        return "其他本地命令"
    return "整理参数与其他操作"


def result_info(out):
    blocks = (
        out
        if isinstance(out, list)
        else [dict(type="input_text", text=out if isinstance(out, str) else "")]
    )
    texts = [
        x["text"]
        for x in blocks
        if isinstance(x, dict) and x.get("type") == "input_text" and isinstance(x.get("text"), str)
    ]
    ims = sum(isinstance(b, dict) and b.get("type") == "input_image" for b in blocks)
    aud = sum(isinstance(b, dict) and b.get("type") == "input_audio" for b in blocks)
    gen = int(bool(ims) and any("Generated images are saved to" in a for a in texts))
    head = texts[0] if texts else ""
    cell = re.search(r"Script running with cell ID (\d+)", head)
    body = bool("".join(texts[1:]).strip() or ims or aud or head.partition("Output:")[2].strip())
    only = bool(cell and not body)
    return dict(
        ims=ims,
        aud=aud,
        gen=gen,
        pending=bool(cell),
        cell=cell[1] if cell else None,
        body=body,
        chars=sum(map(len, texts)),
        empty=only,
    )


def gather(filename, first=1, last=2, offset=8):
    if first < 1 or last < first:
        raise ValueError("turn range must be positive and inclusive")
    entities = []
    callmap = {}
    uses = []
    seen = set()
    cur = 0
    active = None
    events = Counter()
    latest = None
    previous = None
    roots = {}
    serial = 0
    final = False

    def stamp(a):
        return (
            datetime.fromisoformat(a["timestamp"].replace("Z", "+00:00"))
            .astimezone(timezone(timedelta(hours=offset)))
            .strftime("%Y-%m-%d %H:%M:%S")
        )

    with Path(filename).open("rb") as fp:
        for line, raw in enumerate(fp, 1):
            if not raw.strip():
                continue
            a = json.loads(raw)
            kind = a.get("type")
            if kind not in ("event_msg", "response_item", "token_usage_record", "compacted"):
                continue
            p = a.get("payload", {})
            tag = p.get("type")
            if kind == "event_msg" and tag == "task_started":
                cur += 1
                active = latest = previous = None
                final = False
                if cur > last:
                    break
            if cur < first:
                continue
            if kind == "event_msg" and tag == "item_completed":
                j = p["item"]
                k = j.get("type")
                if k in (
                    "CommandExecution",
                    "FileChange",
                    "ImageView",
                    "Extension",
                    "McpToolCall",
                    "ContextCompaction",
                ):
                    sub = j.get("kind") or j.get("tool") or k
                    if sub == "web.search":
                        sub += "." + (j.get("action") or {}).get("type", "other")
                    events[(cur, sub, j.get("status") or "recorded")] += 1
            elif kind == "response_item" and tag in ("function_call", "custom_tool_call"):
                serial += 1
                name = p["name"]
                code = p.get("input") or p.get("arguments", "")
                cf = dict(
                    num=serial,
                    turn=cur,
                    stamp=stamp(a),
                    at=line,
                    name=name,
                    code=code,
                    output=None,
                    request=None,
                )
                if name == "wait":
                    try:
                        cf["origin"] = roots.get(str(json.loads(code)["cell_id"]))
                    except (KeyError, TypeError, ValueError):
                        pass
                entities.append(cf)
                callmap[p["call_id"]] = cf
                active = cf
            elif kind == "response_item" and tag in ("function_call_output", "custom_tool_call_output"):
                cf = callmap.get(p["call_id"])
                if not cf:
                    continue
                v = cf["output"] = result_info(p["output"])
                if cf["name"] == "exec" and v["cell"]:
                    roots[v["cell"]] = cf["num"]
                if cf is active:
                    active = None
                latest = cf
            elif (
                kind == "response_item"
                and tag == "message"
                and p.get("role") == "assistant"
                and p.get("phase") == "final_answer"
            ):
                final = True
            elif kind == "token_usage_record":
                if p["response_id"] in seen:
                    continue
                seen.add(p["response_id"])
                u = p["usage"]
                if (
                    u["total_tokens"] != u["input_tokens"] + u["output_tokens"]
                    or not 0 <= u["cached_input_tokens"] <= u["input_tokens"]
                    or u["output_tokens"] < 0
                ):
                    raise ValueError("unexpected usage structure")
                entry = dict(
                    idx=len(uses) + 1,
                    turn=cur,
                    stamp=stamp(a),
                    at=line,
                    model=p.get("model"),
                    request=active,
                    inbound=latest,
                    typ=active["name"] if active else "final" if final else "",
                    i=u["input_tokens"],
                    c=u["cached_input_tokens"],
                    w=u.get("cache_write_input_tokens", 0),
                    o=u["output_tokens"],
                    tot=u["total_tokens"],
                )
                entry["unc"] = entry["i"] - entry["c"]
                if active:
                    active["request"] = entry["idx"]
                previous = entry
                uses.append(entry)
                active = latest = None
                final = False
            elif kind == "compacted":
                if previous is not None and not previous["typ"]:
                    previous["typ"] = "compact"
                latest = None
    empty = result_info("")
    for c in entities:
        v = c.get("output") or empty
        c["action"] = by_code(c["code"], c["name"], v["ims"], v["aud"], v["gen"])
    for c in entities:
        if c.get("origin") and (c["output"] or empty)["gen"]:
            entities[c["origin"] - 1]["action"] = "发起原画生成"

    def group(c):
        if not c:
            return "起始或压缩后"
        v = c["output"] or empty
        if v["gen"]:
            return "生成图像回传"
        if v["ims"] and v["aud"]:
            return "影音混合回传"
        if v["ims"]:
            return "画面回传"
        if v["aud"]:
            return "音频回传"
        if v["empty"]:
            return "仅运行中状态"
        return "文本及其他回传"

    rows = []
    for u in uses:
        c = u.pop("request")
        b = u.pop("inbound")
        action = c["action"] if c else by_code("", u["typ"], 0, 0, 0)
        prior = group(b)
        if u["typ"] == "compact":
            prior = "上下文压缩"
        origin = c.get("origin") if c else None
        root = entities[origin - 1]["action"] if origin else ""
        v = (c or {}).get("output") or empty
        rows.append(
            dict(
                **u,
                action=action,
                prev=prior,
                call=c["num"] if c else None,
                incoming=b["num"] if b else None,
                ims=v["ims"],
                aud=v["aud"],
                char=v["chars"],
                root=root,
                awaiting="仅运行中状态"
                if v["empty"]
                else ("有结果且仍在运行" if v["pending"] else "返回结果")
                if c
                else "无工具",
            )
        )
    calls = [
        dict(
            num=c["num"],
            turn=c["turn"],
            stamp=c["stamp"],
            at=c["at"],
            typ=c["name"],
            request=c["request"],
            origin=c.get("origin"),
            action=c["action"],
            kind=group(c),
            **{
                k: (c["output"] or empty)[k] for k in ["ims", "aud", "gen", "chars", "pending", "empty"]
            },
        )
        for c in entities
    ]
    return dict(
        rows=rows,
        calls=calls,
        events=[dict(turn=k[0], event=k[1], status=k[2], count=v) for k, v in sorted(events.items())],
    )


def totals(rows, group):
    """One row per group, sorted by model tokens. A cached input is counted once."""
    summary = {}
    for r in rows:
        tag = r[group] or "其他"
        values = summary.setdefault(
            tag, {group: tag, "requests": 0, "total": 0, "cached": 0, "uncached": 0, "output": 0}
        )
        values["requests"] += 1
        for field, source in (("total", "tot"), ("cached", "c"), ("uncached", "unc"), ("output", "o")):
            values[field] += r[source]
    return sorted(summary.values(), key=lambda v: v["total"], reverse=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log", type=Path)
    p.add_argument("--first", type=int, default=1)
    p.add_argument("--last", type=int, required=True)
    p.add_argument("--offset", type=int, default=8)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        p.error("choose a fresh output directory")
    d = gather(a.log, a.first, a.last, a.offset)
    if not d["rows"]:
        p.error("No token_usage_record rows for these turns, cannot allocate by tool")
    for column in ("action", "turn", "prev", "typ"):
        d["by_" + column] = totals(d["rows"], column)
    a.out.mkdir(parents=True)
    (a.out / "usage.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf8")
    for k, v in d.items():
        if not v:
            continue
        with (a.out / (k + ".csv")).open("w", encoding="utf-8-sig", newline="") as f:
            cw = csv.DictWriter(f, fieldnames=list(v[0]))
            cw.writeheader()
            for r in v:
                cw.writerow(
                    {
                        k: ("'" + z if isinstance(z, str) and z.startswith(("=", "+", "-", "@")) else z)
                        for k, z in r.items()
                    }
                )
    print(
        "requests",
        len(d["rows"]),
        "tools",
        len(d["calls"]),
        "unmatched",
        sum(c["request"] is None for c in d["calls"]),
    )
    for k in ["tot", "c", "unc", "o"]:
        print(k, sum(r[k] for r in d["rows"]))
    print("A request is grouped by the action it launched. Do not add event counts to request usage.")


if __name__ == "__main__":
    main()
