"""Check the public walkthrough without depending on installed voices or model downloads."""

import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from studio import common
from studio.common import ROOT, read
from studio.demo import create_demo, music_only
from studio.plan import validate


class PublicExampleTests(unittest.TestCase):
    def test_documented_timelines(self):
        doc = ROOT / ".agents/skills/produce-video/references/manifest.md"
        snippets = re.findall(r"```json\n(.*?)\n```", doc.read_text(encoding="utf8"), re.S)
        specs = [json.loads(s) for s in snippets]
        plans = [validate(d) for d in specs if isinstance(d, dict)]
        self.assertEqual([p["seconds"] for p in plans], [8, 9])
        plans[0]["audio"]["effects"] = next(d for d in specs if isinstance(d, list))
        validate(plans[0])

    def test_demo_refuses_existing_project(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(common, "PROJECTS", Path(folder)):
            existing = Path(folder) / "beacon"
            existing.mkdir()
            original = existing / "film.json"
            original.write_text("untouched", encoding="utf8")
            with self.assertRaisesRegex(ValueError, "已存在"):
                create_demo("beacon")
            self.assertEqual(original.read_text(encoding="utf8"), "untouched")

    def test_music_fallback_keeps_dialogue(self):
        d = read(ROOT / "examples/beacon/film.json")
        dialogue = "".join(line["text"] for line in d["lines"])
        with patch("studio.sound.normalise_mix") as encode:
            music_only(Path("unused"), d)
            self.assertEqual(encode.call_args.args[1].shape, (12 * common.SR, 2))
        self.assertEqual(validate(d)["audio"]["mode"], "master")
        self.assertEqual("".join(c[2] for c in d["captions"]), re.sub(r"[。|，]", "", dialogue))

    def test_interrupted_demo_does_not_occupy_project(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(common, "PROJECTS", Path(folder)),
            patch("studio.demo.record_takes", return_value=True),
            patch("studio.beacon.render_clip", side_effect=RuntimeError("encoder unavailable")),
        ):
            with self.assertRaisesRegex(RuntimeError, "encoder unavailable"):
                create_demo("beacon")
            self.assertFalse(list(Path(folder).iterdir()))
