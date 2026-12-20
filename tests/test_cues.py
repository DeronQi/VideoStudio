import unittest
import numpy as np
from pathlib import Path
from studio.plan import FOLEY, validate
from studio.common import SR
from studio.foley import build
from studio.sound import effects


class FoleyTests(unittest.TestCase):
    def test_all_generators(self):
        for sound in sorted(FOLEY):
            with self.subTest(sound=sound):
                v = build(sound, 0.7, 21)
                self.assertTrue(np.isfinite(v).all())
                self.assertGreater(np.max(np.abs(v)), 0.00001)
                self.assertEqual(v.shape[1], 2)
                np.testing.assert_array_equal(v, build(sound, 0.7, 21))

    def test_retiming(self):
        cue = dict(id="a", synth="cloth", duration=0.52, sync=dict(line="word", edge="end", delay=0.1))
        settings = dict(effects=[cue])

        def run(at):
            return effects(Path(), settings, SR * 4, [dict(id="word", at=0.02, end=at)])

        first = run(0.9)
        late = run(1.9)
        self.assertGreater(np.abs(first).max(), 0)
        np.testing.assert_array_equal(first[:-SR], late[SR:])
        np.testing.assert_array_equal(late[: 2 * SR], 0)
        with self.assertRaises(ValueError):
            run(4.2)

    def test_invalid_sync(self):
        data = dict(
            version=1,
            seconds=5,
            title="A",
            shots=[dict(id="s1", kind="still", begin=0, finish=5)],
            lines=[dict(id="one", text="雨停了。")],
            audio=dict(
                mode="compose",
                effects=[dict(id="water", synth="air", duration=1, sync=dict(line="wrong"))],
            ),
        )
        with self.assertRaisesRegex(ValueError, "台词不存在"):
            validate(data)
        data["audio"]["effects"][0]["sync"]["line"] = "one"
        validate(data)
        data["audio"]["effects"][0]["at"] = 1.0
        with self.assertRaisesRegex(ValueError, "二选一"):
            validate(data)
