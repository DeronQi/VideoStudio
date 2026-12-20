import json
import tempfile
import unittest
from pathlib import Path
from tools.usage import gather, totals


class AuditTests(unittest.TestCase):
    def test_duplicate_unmatched_and_privacy(self):
        entries = []

        def add(kind, **payload):
            entries.append(dict(type=kind, timestamp="2026-12-01T02:11:25Z", payload=payload))

        def bill(r):
            add(
                "token_usage_record",
                response_id=r,
                usage=dict(
                    input_tokens=100, cached_input_tokens=90, output_tokens=15, total_tokens=115
                ),
            )

        add("event_msg", type="task_started")
        add(
            "response_item",
            type="custom_tool_call",
            name="exec",
            call_id="secret-ID",
            input="sensitive raw input",
        )
        bill("secret-01")
        bill("secret-01")
        add(
            "response_item",
            type="custom_tool_call_output",
            call_id="secret-ID",
            output="Script running with cell ID 77",
        )
        add(
            "response_item",
            type="function_call",
            name="wait",
            call_id="secret-w",
            arguments='{"cell_id":"77"}',
        )
        add("response_item", type="function_call_output", call_id="secret-w", output="sensitive return")
        add("response_item", type="message", role="assistant", phase="final_answer")
        bill("secret-02")
        add("event_msg", type="task_started")
        bill("third")
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "mock.jsonl"
            f.write_text("".join(json.dumps(x) + "\n" for x in entries), encoding="utf8")
            data = gather(f, 1, 1)
        self.assertEqual(len(data["rows"]), 2)
        self.assertEqual(data["calls"][1]["origin"], 1)
        self.assertIsNone(data["calls"][1]["request"])
        self.assertEqual(
            totals(data["rows"], "turn")[0],
            dict(turn=1, requests=2, total=230, cached=180, uncached=20, output=30),
        )
        for word in ("secret", "sensitive"):
            self.assertNotIn(word, json.dumps(data))

    def test_synthetic_conservation(self):
        rows = [
            {
                "turn": 1,
                "typ": "exec",
                "action": "render",
                "prev": "text",
                "tot": 400,
                "c": 320,
                "unc": 65,
                "o": 15,
            },
            {
                "turn": 1,
                "typ": "wait",
                "action": "poll",
                "prev": "empty",
                "tot": 455,
                "c": 400,
                "unc": 41,
                "o": 14,
            },
            {
                "turn": 2,
                "typ": "exec",
                "action": "review",
                "prev": "image",
                "tot": 535,
                "c": 410,
                "unc": 95,
                "o": 30,
            },
        ]
        for col in ("action", "turn", "prev", "typ"):
            values = totals(rows, col)
            self.assertEqual(sum(r["total"] for r in values), 1390)
            self.assertEqual(sum(r["requests"] for r in values), 3)
            for r in values:
                self.assertEqual(r["total"], r["cached"] + r["uncached"] + r["output"])
