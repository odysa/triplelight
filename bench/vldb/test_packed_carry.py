import unittest

from packed_carry import reconcile


class Replay(unittest.TestCase):
    def test_saved_visits_and_check_failures(self):
        old = "packed_filter mode=fence input_rows=1234 target_blocks=40 visits=42 direct_frames=20"
        new = "packed_filter mode=carry input_rows=1234 target_blocks=40 visits=39 direct_frames=19"
        replay = "packed_carry replays=3"
        result = reconcile([old], [replay, new], "filter", "fence")
        self.assertEqual(result, {"calls": 1, "requested": 42, "checked": 39, "replays": 3,
                                  "direct_saved": 1, "blocks": 40})
        for lines in ([new], [replay], [], [replay, new.replace("39", "40")],
                      [replay, new.replace("19", "15")], [replay, new.replace("1234", "123")]):
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                reconcile([old], lines, "filter", "fence")
