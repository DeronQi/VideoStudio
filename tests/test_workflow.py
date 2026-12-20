import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio import common
from studio.plan import initialise, load, validate, validate_captions, missing, queue
from studio.media import motion_job, voice_job
from studio.compose import bounds, caption_file
from studio.sound import cues, music_events
from studio.pipeline import publish, preflight
from studio.common import read, write, sha, key, project, ident, ROOT


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        env = patch.object(common, "PROJECTS", Path(self.folder.name))
        env.start()
        self.addCleanup(env.stop)
        self.p = initialise("check", "晴天", 10, 3)
        self.d = load(self.p)
        self.d["lines"] = [dict(id="n1", text="看见那座桥了吗？")]
        self.shots = self.d["shots"]
        for j in self.shots:
            j["draw"] = "黄昏，雨刚停。"
            j["action"] = "水波漫开。"
            (self.p / "art" / (j["source"] + ".png")).write_bytes(b"test-fixture")

    def test_frame_budget(self):
        p = initialise("feature", "片名", 300, 70)
        data = load(p)
        edges = bounds(data["shots"], 300)
        self.assertEqual(edges[-1], 7200)
        self.assertEqual(len(data["shots"]), 70)
        self.assertEqual(sum(e - b for b, e in zip(edges, edges[1:])), 7200)
        with self.assertRaises(ValueError):
            initialise("short", "title", 5.01, 1)
        with self.assertRaises(FileExistsError):
            initialise("feature", "覆盖", 300, 70)

    def test_reject_escape_and_reserved(self):
        for s in ("..", "p/../q", r"D:\tmp", "..\\media", "a:b", "con", "Com7", "--x", "foo.mp4", ""):
            with self.subTest(name=s), self.assertRaises(ValueError):
                project(s)
        self.assertEqual(ident("beacon-v2"), "beacon-v2")

    def test_validate_public_sample(self):
        d = validate(read(ROOT / "examples/beacon/film.json"))
        self.assertEqual((d["seconds"], len(d["lines"]), len(d["shots"])), (12, 3, 3))
        self.assertEqual(sum(len(j.get("roi", [])) for j in d["shots"]), 2)
        self.assertTrue(all(j["kind"] == "clip" for j in d["shots"]))
        self.assertEqual(bounds(d["shots"], d["seconds"])[-1], 288)

    def test_reject_invalid_timeline(self):
        for amendment in [
            {"begin": 4.2},
            {"id": "S001"},
            {"source": "../missing"},
            {"options": {"n": 96}},
            {"options": {"w": 1279}},
            {"options": {"filename": "../unsafe"}},
            {"lens": [0.9, 1]},
            {"point": [0, 1.2]},
            {"roi": [{"box": [1920, 1000, 1, 5]}]},
            {"rate": [[0, 0], [1, 0.6]]},
        ]:
            d = copy.deepcopy(self.d)
            d["shots"][1].update(amendment)
            with self.subTest(patch=amendment), self.assertRaises(ValueError):
                validate(d)
        self.shots[0]["finish"] = 6.9
        self.shots[1]["finish"] = 7.1
        with self.assertRaises(ValueError):
            validate(self.d)

    def test_valid_dissolve(self):
        self.shots[0]["finish"] += 0.38
        validate(self.d)
        self.assertEqual(bounds(self.shots, 10), [0, 80, 160, 240])

    def test_queue_and_missing(self):
        self.shots[0]["source"] = "pair:a"
        self.shots[1]["source"] = "pair:b"
        self.assertEqual(queue(self.p, self.d)["pending"], 1)
        self.assertEqual(missing(self.p, self.d), ["art/pair.png"])
        self.assertEqual(len(read(self.p / "build/art-queue.json")["images"][0]["prompts"]), 2)

    def test_wan_cache_follows_bytes_and_action(self):
        j = self.shots[0]

        def fingerprint():
            return motion_job(self.p, self.d, j, "final")["id"]

        first = fingerprint()
        self.assertNotEqual(first, motion_job(self.p, self.d, j, "preview")["id"])
        j["lens"] = [1, 1.05]
        self.assertEqual(first, fingerprint())
        j["action"] += "光线变暗。"
        changed = fingerprint()
        self.assertNotEqual(first, changed)
        (self.p / "art/s001.png").write_bytes(b"replaced")
        self.assertNotEqual(changed, fingerprint())
        self.assertEqual(motion_job(self.p, self.d, j, "final")["n"] % 4, 1)

    def test_per_line_seed_and_voice_cache(self):
        line = self.d["lines"][0]
        base = voice_job(self.d, line)
        line.update(at=2)
        self.assertEqual(base, voice_job(self.d, line))
        line.update(direction="带一点笑意")
        self.assertNotEqual(base["id"], voice_job(self.d, line)["id"])

    def test_subtitles_and_arbitrary_hours(self):
        sub = cues("一天，|过去了。", 1, 3, "n1", {"marks": {2: 1.32}})
        validate_captions(sub, 4)
        self.assertEqual(sub[1][0], 2.32)
        path = self.p / "demo.srt"
        caption_file([[3599.9997, 3601, "时间", "a"]], path)
        self.assertIn("01:00:00,000", path.read_text(encoding="utf-8-sig"))
        for cues_bad in (
            [[0, 2, "a", "x"], [1.9, 3, "b", "y"]],
            [[1, 4.001, "a", "n"]],
            [[0, 1, " ", "a"]],
        ):
            with self.assertRaises(ValueError):
                validate_captions(cues_bad, 4)

    def test_confirm_before_release(self):
        with self.assertRaisesRegex(ValueError, "复核"):
            publish(self.p)

    def test_locked_captions(self):
        self.d.update(audio=dict(mode="locked"), captions=[[0, 1, "第一句", "a"]])
        (self.p / "audio/locked.mp4").write_bytes(b"fixture")
        write(
            self.p / "revision.json",
            dict(
                locked=True,
                timeline=key(10, self.d["captions"], self.d["lines"]),
                sha256=sha(self.p / "audio/locked.mp4"),
            ),
        )
        preflight(self.p, self.d)
        self.d["captions"][0][2] = "另一句"
        with self.assertRaisesRegex(ValueError, "锁定"):
            preflight(self.p, self.d)

    def test_musical_events_repeat_by_seed(self):
        self.assertEqual(list(music_events(15, 123)), list(music_events(15, 123)))
        self.assertNotEqual(list(music_events(15, 123)), list(music_events(15, 124)))


if __name__ == "__main__":
    unittest.main()
