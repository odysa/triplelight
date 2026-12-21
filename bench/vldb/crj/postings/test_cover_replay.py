import json
import unittest

from .cover_replay import FILE, verify


class CoverReplay(unittest.TestCase):
    def test_every_layout_preserves_each_schedule(self):
        replay = json.loads(FILE.read_bytes())
        self.assertEqual(verify(replay), dict(attempts=126, controls=18, cases=6))
        for field in ("order", "ordered_raw", "typed", "counters"):
            row = replay["runs"][-1]
            saved = row[field]
            if field == "counters":
                row[field] = dict(saved, events=saved["events"] + 1)
            elif field == "typed":
                row[field] = [saved[0] + 1, saved[1]]
            else:
                row[field] = "0" * 64
            with self.assertRaises(ValueError):
                verify(replay)
            row[field] = saved
        replay["runs"].pop()
        with self.assertRaises(ValueError):
            verify(replay)
