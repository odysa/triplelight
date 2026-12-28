"""Fast, deterministic controls for the public replay. Run beside replay.py with python3 -B."""

import itertools
import math
from statistics import median_high, median_low
import unittest

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay
from scoring import Pair, Paired, Ranks, ranked


def reference(values):
    ordered = sorted(values)
    n = len(ordered)
    result = {"n": n, "sum": sum(ordered)}
    if n:
        result.update(
            min=min(ordered),
            max=max(ordered),
            twice_median=median_low(ordered) + median_high(ordered),
        )
        for p in (50, 95, 99):
            result[f"p{p}"] = ordered[math.ceil(p * n / 100) - 1]
    return result


def drop_oracle(records, n, width):
    # Brute-force each physical window against original manifest ordinals.
    choices = (
        (sum(r.a - r.b for r in records if lo <= r.ordinal <= hi), -lo, -hi)
        for lo in range(1, n + 1)
        for hi in range(lo, n + 1)
        if hi - lo < width
    )
    saved, neg_lo, neg_hi = max(choices)
    rest = [r for r in records if not -neg_lo <= r.ordinal <= -neg_hi]
    return saved, -neg_lo, -neg_hi, rest


class Arithmetic(unittest.TestCase):
    def check_score(self, got, records):
        for field, values in (
            ("a", [p.a for p in records]),
            ("b", [p.b for p in records]),
            ("difference", [p.b - p.a for p in records]),
        ):
            self.assertEqual(got[field], reference(values))
        self.assertEqual(got["output_rows"], sum(p.size for p in records))
        a, b = sum(p.a for p in records), sum(p.b for p in records)
        self.assertEqual(got["sum_ratio_a_b"], [a, b] if b else None)

    def test_order_statistics(self):
        for n in (0, 1, 2, 3, 19, 20, 21, 99, 100, 101):
            # Large enough to catch a float conversion in sorting or summing.
            data = [(i * 23 % 17 - 8) * (10**16 + 4) for i in range(n)]
            by_id = [(v, 5 * i + 2) for i, v in enumerate(data)]
            ranks = Ranks(by_id[::-1])
            for i in range(-1, n):
                want = reference(v for j, v in enumerate(data) if j != i)
                self.assertEqual(ranks.summarize(None if i < 0 else 5 * i + 2), want)
        self.assertEqual(ranked([2, 9])["p50"], 2)
        self.assertEqual(ranked([2, 9])["twice_median"], 11)

    def test_intervals_and_deletions(self):
        # None is a hole. Include all-negative runs, ties, zero clocks and one-sided wins.
        for values in itertools.product((None, -3, 0, 4), repeat=4):
            rows = [
                Pair(i, max(0, g), max(0, -g), 7 * i)
                for i, g in enumerate(values, 1)
                if g is not None
            ][::-1]
            p = Paired(rows)
            self.check_score(p.score(), rows)
            for row in rows:
                self.check_score(p.score(row.ordinal), [q for q in rows if q != row])
            for width in (1, 2, 3, 10):
                saved, lo, hi, rest = drop_oracle(rows, 4, width)
                got = p.interval(4, width)
                self.assertEqual(
                    (got["saved_ns"], got["first"], got["last"]), (saved, lo, hi)
                )
                self.check_score(got["remaining"], rest)

    def test_transition_denominators_and_strict_cutoff(self):
        def row(i, ns):
            if ns is None:
                return dict(
                    case=str(i), mode="ids", status="timeout", reference="incomplete"
                )
            return dict(
                case=str(i),
                mode="ids",
                status="ok",
                reference="unverified" if i == 7 else "match",
                ids_ns=ns,
                typed=[3, i],
            )

        left = [row(i, ns) for i, ns in enumerate((10, 10, 15, 16, None, 1, 10), 1)]
        right = [row(i, ns) for i, ns in enumerate((15, 16, 10, 10, 1, None, 40), 1)]
        mask = {r["case"] for r in left}
        summary = replay.delta(left, right, mask)
        self.assertEqual(summary["regressions"], [2])
        self.assertEqual(summary["improvements"], [4])
        self.assertEqual(summary["common"]["a"]["n"], 4)
        sides = summary["transitions"]
        self.assertEqual(sides["complete"]["both"], 5)
        self.assertEqual(sides["verified"]["neither"], 1)
        self.assertEqual(sides["verified_one_side"], [[5, "B"], [6, "A"]])
        self.assertEqual(sides["changes"], [5, 6])
        for replacement, reason in (
            (right[:-1], "unaligned arms"),
            (right[::-1], "arm order"),
            ([dict(right[0], mode="http")] + right[1:], "arm order"),
            ([dict(right[0], typed=[3, 2])] + right[1:], "inconsistent matches"),
        ):
            with self.assertRaisesRegex(ValueError, reason):
                replay.pairs(left, replacement, mask)

    def test_invalid_pairs(self):
        row = Pair(3, 1, 2, 8)
        with self.assertRaisesRegex(ValueError, "repeated"):
            Paired([row, row])
        for n, width in ((2, 1), (3, 0), (3, -1)):
            with self.assertRaises(ValueError):
                Paired([row]).interval(n, width)

    def test_service_preserves_denominators(self):
        rows = [
            dict(
                mode="http",
                status="ok",
                reference="match",
                typed=[17, 1],
                wall_ns=4,
                http_ns=0,
            ),
            dict(
                mode="http",
                status="ok",
                reference="unverified",
                typed=[4, 2],
                wall_ns=6,
                http_ns=5,
            ),
            dict(
                mode="http",
                status="timeout",
                reference="incomplete",
                wall_ns=50,
                http_ns=40,
            ),
            dict(
                mode="http", status="oversized_bytes", reference="incomplete", wall_ns=8
            ),
        ]
        window = replay.window({"window": [100, 130, 90, 2, 50]}, rows)
        totals = {
            "reasons": {"complete": 1, "oversized_bytes": 1},
            "peak_by_segment": {"max": 50},
            "worker_events": {},
        }
        got = replay.service(rows, totals, window)
        self.assertEqual(window["verified_rows"], 17)
        self.assertEqual(got["attempted_per_s"], [4_000_000_000, 100])
        self.assertEqual(got["verified_per_s"], [1_000_000_000, 100])
        self.assertEqual(got["bracket_verified_per_s"], [1_000_000_000, 130])
        self.assertEqual(got["restarts"], 1)
        self.assertEqual(got["native_zero"], 1)
        self.assertEqual(got["refused_native_missing"], 1)
        self.assertEqual(got["all_wall_ns"], reference([4, 6, 50, 8]))
        self.assertEqual(got["available_native_ns"], reference([0, 5, 40]))
        self.assertEqual(got["by_status"]["ok"], reference([4, 6]))
        for bad in (
            [100, 99, 90, 2, 50],
            [100, 101, 110, 2, 50],
            [100, 101, 90, 0, 50],
            [100, 101, 90, 2, (12 << 30) + 1],
        ):
            with self.assertRaisesRegex(ValueError, "window"):
                replay.window({"window": bad}, rows)


class Disclosed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.records = replay.read()
        cls.order = [r["case"] for r in cls.records]
        cls.basis = {
            cls.order[int(i) - 1]: n for i, n in cls.data["reference_rows"].items()
        }
        cls.jobs = {j["name"]: j for j in cls.data["series"]}

    def test_published_pairs(self):
        for api, a, b, interval, refused in (
            ("ids", 398805836205, 350858183223, (596, 602, 10267508355), 0),
            ("http", 352207108601, 319741670564, (589, 598, 9971345285), 531),
        ):
            seen, sides = {}, []
            for arm in ("M", "S"):
                job = self.jobs[f"full-{arm}-{api}"]
                rows = [
                    replay.decode(r, self.order, api, "full", arm, self.basis, seen)
                    for r in job["samples"]
                ]
                sides.append(rows)
            # The service window is the second arm. Missing HTTP clocks count as attempts.
            stats = replay.service(rows, job["service"], replay.window(job, rows))
            self.assertEqual(stats["attempts"], 2658)
            self.assertEqual(stats["refused_native_missing"], refused)
            self.assertEqual(stats["available_native_ns"]["n"], 2658 - refused)
            self.assertEqual(stats["verified_per_s"], [1236 * 10**9, job["window"][0]])
            common = Paired(replay.pairs(*sides, set(self.order)))
            self.assertEqual(len(common.pairs), 1236)
            self.assertEqual(common.score()["sum_ratio_a_b"], [a, b])
            run = common.interval(2658, 10)
            self.assertEqual((run["first"], run["last"], run["saved_ns"]), interval)

    def test_bad_samples(self):
        for label, pos, field, bad, reason in (
            ("full-M-ids", 0, 0, True, "manifest position"),
            ("full-M-ids", 0, 3, 2, "reference grade"),
            ("full-M-ids", 0, 8, 0, "ID export"),
            ("full-M-ids", 0, 6, 0, "wall clock"),
            ("full-M-http", 1, 5, 0, "aborted HTTP clock"),
            ("full-M-http", 2, 5, None, "native clock"),
            ("full-M-http", 1, 2, "match", "incomplete grade"),
            ("diagnostic-M-ids", 0, 5, [["eligible", 1]], "unexpected batch"),
            ("diagnostic-S-ids", 0, 5, [["eligible", -1]], "dispatch summary"),
        ):
            phase, arm, api = label.split("-")
            sample = self.jobs[label]["samples"][pos].copy()
            sample[field] = bad
            with (
                self.subTest(label=label, field=field),
                self.assertRaisesRegex(ValueError, reason),
            ):
                replay.decode(sample, self.order, api, phase, arm, self.basis, {})

    def test_cross_session_delivery(self):
        seen = {}
        first = self.jobs["full-M-ids"]["samples"][0]
        replay.decode(first, self.order, "ids", "full", "M", self.basis, seen)
        second = self.jobs["full-S-ids"]["samples"][0].copy()
        second[4] += 1
        with self.assertRaisesRegex(ValueError, "inconsistent delivery"):
            replay.decode(second, self.order, "ids", "full", "S", self.basis, seen)

    def test_bad_protocol(self):
        series = self.data["series"]
        changed = [*series]
        changed[0], changed[1] = changed[1], changed[0]
        with self.assertRaisesRegex(ValueError, "session order"):
            replay.score(dict(self.data, series=changed), self.records)
        swapped = [dict(series[0], samples=series[0]["samples"][::-1])] + series[1:]
        with self.assertRaisesRegex(ValueError, "assignment order"):
            replay.score(dict(self.data, series=swapped), self.records)
        full = next(j for j in series if j["name"] == "full-M-ids")
        for key, bad in (("reasons", {"complete": 2}), ("peak_by_segment", {"max": 1})):
            corrupt = dict(full, service=dict(full["service"], **{key: bad}))
            changed = [corrupt if j is full else j for j in series]
            with self.assertRaisesRegex(ValueError, "service counters"):
                replay.score(dict(self.data, series=changed), self.records)

    def test_unreviewed_fields_cannot_enter_public_projection(self):
        for extra in ({"comment": "extra"}, {"builds": {"trial": "extra"}}):
            with self.assertRaisesRegex(ValueError, "metadata"):
                replay.validate(dict(self.data, **extra), self.records)
        for bad in ({"case": "paths/extra"}, {"compiled": "yes"}, {"note": 3}):
            records = [dict(self.records[0], **bad), *self.records[1:]]
            with self.assertRaises(ValueError):
                replay.validate(self.data, records)
        job = self.jobs["full-M-ids"]
        for key, value in (("oom", "0"), ("max_events", True), ("notes", "extra")):
            counters = dict(job["service"]["worker_events"], **{key: value})
            changed = dict(job, service=dict(job["service"], worker_events=counters))
            with self.assertRaisesRegex(ValueError, "counter"):
                replay.validate(dict(self.data, series=[changed]), self.records)


if __name__ == "__main__":
    unittest.main()
