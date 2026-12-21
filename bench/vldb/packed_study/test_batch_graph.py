"""Bound checks for the isolated one-batch profile, independent of the local allocator."""
import unittest

from batch_collect import FIXED
from batch_graph import domains, forecast, registration
import batch_io
from batch_verify import split, validate
from role_checks import records
from role_layout import Prefix
from role_release import digest


class OneBatch(unittest.TestCase):
    def test_schedule(self):
        pinned = registration()
        self.assertEqual(digest(pinned), FIXED)
        self.assertEqual(len(set(pinned["assignment"])), 128)
        self.assertEqual(pinned["triples"], sum(map(len, domains().values())))

    def test_limits(self):
        lengths = dict.fromkeys(domains(), 20000)
        for n in (31, 32, 768, 769, 1024, 1025):
            for case in ("first", "all", "three", "empty"):
                legacy = forecast(11, n, case, "roles", lengths)
                changed = forecast(11, n, case, "single", lengths)
                self.assertEqual(legacy["expected"], changed["expected"])
                if n in (31, 1025):
                    self.assertEqual(legacy, changed)
                else:
                    self.assertFalse(legacy["accepted"])
                    self.assertTrue(changed["accepted"])
                    self.assertEqual(changed["debit"], 56 * n + 4096 + 12288 + 20000)
                oracle = 0 if case == "empty" else n if case == "all" else min(n, 263)
                self.assertEqual(changed["expected"], oracle)

    def test_counter_separation(self):
        model = dict(n=32, **forecast(64, 32, "first", "single", dict.fromkeys(domains(), 1000)))
        events = records([
            "packed_batch words=32 source=13288 target=13288 fixed=5888",
            "packed_scratch source=local requested=19176",
            "packed_filter mode=fence",
        ])
        result = dict(mode="collect", accepted=1, count=32, callbacks=32, output=256, peak=9000,
                      requested=10000, callback_peak=7000, end=256, final=0)
        measured = validate(result, "collect", events, model)
        self.assertEqual(measured["prepaid"], 19176)
        self.assertEqual(measured["peak"], 9000)
        self.assertEqual(measured["output"], 256)
        for bad in (dict(output=0), dict(peak=12000), dict(callbacks=31), dict(accepted=0)):
            with self.assertRaises(ValueError):
                validate({**result, **bad}, "collect", events, model)
        events["packed_batch"][0]["words"] += 1
        with self.assertRaises(ValueError):
            validate(result, "collect", events, model)

    def test_partial_phase_refused(self):
        with self.assertRaises(ValueError):
            split(["probe_begin mode=warm"])
        with self.assertRaises(ValueError):
            split(["probe_begin mode=count"] * 4)

    def test_candidate_seam_and_repeated_frame(self):
        # The source's first full rolling batch ends after 769 candidates.
        first = tuple(range(0, 1024 * 64, 64))
        side = Prefix("pos", 255, 1279, first, 1400)
        self.assertEqual(list(map(len, batch_io.partitions(side, False))), [769, 255])
        self.assertEqual(list(map(len, batch_io.partitions(side, True))), [1024])
        edge = batch_io.physical(side, {("pos", 0)}, [513])
        self.assertEqual((edge["matched_rows"], edge["decoded_rows"]), (1, 256))
        event = records(["packed_filter visits=1 direct_frames=0"])
        event["packed_access"] = [edge, edge]
        batch_io.check(event, [edge, edge])
        event["packed_access"].pop()
        with self.assertRaisesRegex(ValueError, "direct read mismatch"):
            batch_io.check(event, [edge, edge])


if __name__ == "__main__":
    unittest.main()
