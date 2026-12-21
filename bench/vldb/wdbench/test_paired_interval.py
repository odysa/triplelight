from collections import deque
from itertools import combinations, product
import json
from pathlib import Path
from random import Random
import unittest

from paired_cover import Cover, coverage
from paired_delta import Decisions, Starts, spacing
from paired_dual import certify, constraints
from paired_interval import backward, solve
from paired_interval_report import ORIGINAL
from paired_witness import brute
from prepare import digest


def diagonal(left, right):
    return [list(enumerate(values, 1)) for values in (left, right)]


class PackedDeques(unittest.TestCase):
    def test_reverse_varints_and_ring_wraparound(self):
        q = Starts(1 << 18, 16384, 6)
        expected = deque()
        rng = Random(149)
        for _ in range(1200):
            if not q:
                expected.append((5, 2, -10))
                q.append(expected[0])
            elif len(q) == 1 or (len(q) < 6 and rng.randrange(2)):
                delta = rng.choice([1, 126, 127, 128, 129, 16383, 16384, 16385])
                item = tuple(x + d for x, d in zip(expected[-1], (delta, delta, min(delta, 2000))))
                expected.append(item)
                q.append(item)
            elif rng.randrange(2):
                q.pop()
                expected.pop()
            else:
                q.popleft()
                expected.popleft()
            self.assertEqual(len(q), len(expected))
            if q:
                self.assertEqual((q[0], q[-1]), (expected[0], expected[-1]))
        while q:
            q.pop()
        self.assertEqual(q.used, 0)
        self.assertEqual(len(Starts(262144, 64, 1000).ring), 350)
        self.assertEqual(spacing(0, 0), 0)

    def test_spacings_match_every_short_threshold_allocation(self):
        # An encoding of length l requires at least 128**(l-1).
        for gaps in range(7):
            options = []
            for n in range(gaps + 1):
                for sizes in product(range(1, 4), repeat=n):
                    options.append((sum(128 ** (k - 1) for k in sizes), sum(sizes)))
            budgets = (gaps, 127, 128, 129, 253, 254, 255, 256, 16383, 16384, 16385, 65536, 262143)
            for limit in budgets:
                self.assertEqual(spacing(limit, gaps), max(n for cost, n in options if cost <= limit))
        for call in (0, 1, 64, 256):
            sizes = [len(Starts(262144, call, frames).ring) for frames in range(300)]
            self.assertEqual(sizes, sorted(sizes))

    def test_role_trace_in_both_directions(self):
        stream = Decisions()
        records = [(1, 3), (0, 0), (0, 2), (1, 3), (1, 15), (0, 320), (1, 19)]
        for r, i in records:
            stream.push(r, i)
        self.assertEqual(stream.bits, 2 * len(records) + 320 + 19)
        self.assertEqual([stream.pop() for _ in records], records[::-1])
        self.assertEqual(stream.bits, 0)
        with self.assertRaises(ValueError):
            stream.pop()


class CallCertificates(unittest.TestCase):
    def test_every_short_composition_and_tail(self):
        for size, total in [(2, 6), (3, 7), (4, 10)]:
            cap, call = total + size + 1, size + 1
            profiles = set()
            for cuts in combinations(range(1, total), size - 1):
                boundaries = (0, *cuts, total)
                a = [j - i for i, j in zip(boundaries, boundaries[1:])]
                profile = []
                for x in range(1, total):
                    tail = cap - total + x
                    columns = diagonal([cap, *a, tail], [1, *(w + 1 for w in a), cap])
                    columns[0].append((size + 2, total - x))
                    columns[1].append((size + 2, 1))
                    expected = 1 + total + tail + 2 * call + next(
                        i for i, end in enumerate(boundaries) if end >= x)
                    result = solve(columns, call, cap)
                    self.assertEqual(result.score, expected)
                    self.assertEqual(sum(v for _, v in columns[0]), 2 * cap + total)
                    self.assertEqual(sum(v for _, v in columns[1]), 2 * cap + 1)
                    profile.append(result.score)
                self.assertNotIn(tuple(profile), profiles)
                profiles.add(tuple(profile))

    def test_peak_queue_is_attained(self):
        for n in (1, 2, 3, 9, 64):
            cap = 2 * n + 1
            pair = diagonal([cap] + [1] * n + [cap - n], [1] + [2] * n + [cap])
            result = solve(pair, n, cap)
            self.assertEqual(result.stats["peak"], n + 1)

    def test_random_sparse_overlaps_and_all_masks(self):
        rng = Random(2718)
        for _ in range(600):
            cap, call = rng.randint(1, 8), rng.randrange(12)
            columns = [[(h, rng.randint(1, cap)) for h in sorted(rng.choices(range(8), k=rng.randrange(5)))]
                       for _ in range(2)]
            self.assertEqual(list(backward(columns)), list(reversed(list(coverage(columns)))))
            weights = []
            result = solve(columns, call, cap, emit=weights.append)
            plain = solve(columns, call, cap, packed=False)
            self.assertEqual(result.cover, plain.cover)
            self.assertEqual(result.score, brute(columns, call, cap))
            self.assertEqual(solve(columns, call, cap, trace=False).score, result.score)
            checks = certify(columns, result.cover, weights, call, cap)
            direct = sum(1 for order in columns for i in range(len(order)) for j in range(i, len(order))
                         if sum(x[1] for x in order[i:j + 1]) <= cap)
            self.assertEqual(checks, direct)

    def test_price_only_consumes_each_order_once(self):
        class Once:
            def __init__(self, frames):
                self.frames = frames
                self.read = False

            def __len__(self):
                return len(self.frames)

            def __iter__(self):
                if self.read:
                    raise AssertionError("unexpected second pass")
                self.read = True
                return iter(self.frames)

        columns = [[(0, 2), (3, 1), (8, 2)], [(1, 3), (4, 1), (5, 2)]]
        result = solve(list(map(Once, columns)), 2, cap=4, trace=False)
        self.assertEqual(result.score, brute(columns, 2, 4))
        self.assertEqual(result.stats["bits"], 0)
        self.assertIsNone(result.cover)
        with self.assertRaisesRegex(ValueError, "frame"):
            solve([[], [(1, 1), (0, 2)]], 0, trace=False)

    def test_no_credit_on_unsupported_windows(self):
        same = diagonal([1, 2, 1], [2, 1, 2])
        for bad in (-1, True, 0.1):
            with self.assertRaises(ValueError):
                solve(same, bad)
        with self.assertRaisesRegex(ValueError, "interval"):
            constraints(same[0], [2, 3, 1], 1, 3)
        with self.assertRaisesRegex(ValueError, "uncovered"):
            certify(same, Cover(0, ([0, 0, 0], [0, 0, 0])), [0] * 3, 1)
        cover = solve(same, 1).cover
        with self.assertRaisesRegex(ValueError, "invalid edge"):
            certify(same, cover, [cover.charge + 1, 0, -1], 1)
        with self.assertRaisesRegex(ValueError, "interval"):
            certify(same, cover, [0, 0, cover.charge], 1)

    def test_unproductive_cells_may_bridge_a_paid_run(self):
        cols = [[(1, 1), (1, 2), (2, 1)], [(1, 5), (2, 5)]]
        padded = solve(cols, 4, 5)
        self.assertEqual(padded.score, 8)
        self.assertEqual(padded.cover.chosen[0], b"\1\1\1")
        for price, cap in product((1, 2, 4, 5), (5, 6)):
            self.assertEqual(solve(cols, price, cap).score, brute(cols, price, cap))


class SingleOrderTie(unittest.TestCase):
    def check_requests(self, lengths, gaps, cap, call):
        # Mirror the Rust prefix recurrence and compare each step with
        # every possible final call in the independent interval DP.
        pending = deque()
        best = [(0, 0)]
        starts = []
        end = maximum = 0
        for i, width in enumerate(lengths):
            start = end + (gaps[i - 1] if i else 0)
            starts.append(start)
            end = start + width
            score, calls = best[-1]
            new = score - start, calls
            while pending and pending[-1][0] >= new:
                pending.pop()
            pending.append((new, start))
            maximum = max(maximum, len(pending))
            self.assertLessEqual(maximum, call + 2)
            while end - pending[0][1] > cap:
                pending.popleft()
            (key, count), _ = pending[0]
            current = min((price + call + end - offset, n + 1)
                          for offset, (price, n) in zip(starts, best) if end - offset <= cap)
            self.assertEqual(current, (key + end + call, count + 1))
            self.assertGreaterEqual(current[1], calls)
            best.append(current)
        return maximum

    def test_lexicographic_transient_bound(self):
        for lengths in product((1, 2), repeat=4):
            for gaps in product(range(4), repeat=3):
                for call in range(4):
                    for cap in (3, 8):
                        self.check_requests(lengths, gaps, cap, call)
        for c in (0, 1, 2, 4, 16, 64):
            widths = [1] * (c + 2)
            gaps = list(range(c, -1, -1))
            peak = self.check_requests(widths, gaps, sum(widths + gaps), c)
            self.assertEqual(peak, c + 2)


class PublicCover(unittest.TestCase):
    def test_exact_price_and_compressed_space(self):
        evidence = Path(__file__).resolve().parents[2] / "results"
        baseline = (evidence / "wd-native-routing" / "fences.json").read_bytes()
        self.assertEqual(digest(baseline), ORIGINAL)
        old = json.loads(baseline)
        data = json.loads((evidence / "wd-cover-frontier" / "deques.json").read_text())
        first = json.loads((evidence / "wd-cover-frontier" / "rounding.json").read_text())
        self.assertEqual(first["prices"][1]["maxima"]["reserved"], 984)
        for prior, updated in zip(first["prices"], data["prices"], strict=True):
            self.assertEqual(prior["totals"], updated["totals"])
            self.assertEqual(prior["parent_records"], updated["parent_records"])
            self.assertGreaterEqual(prior["maxima"]["reserved"], updated["maxima"]["reserved"])
        self.assertEqual(data["baseline"], ORIGINAL)
        self.assertEqual(data["manifest"], old["manifest"])
        self.assertEqual(data["cap"], old["cap"])
        for prev, row in zip(old["prices"], data["prices"], strict=True):
            call, total, peaks = row["call"], row["totals"], row["maxima"]
            stats = prev["distinct"]["activity"]
            self.assertEqual(row["keys"], prev["distinct"]["uses"])
            self.assertEqual(row["parent_records"], stats["states"])
            self.assertEqual(call, prev["call"])
            self.assertEqual(total["price"], prev["distinct"]["price"]["exact"])
            self.assertEqual(total["price"], total["dual"])
            self.assertEqual(total["price"], total["payload"] + call * total["calls"])
            self.assertEqual(total["calls"], stats["calls"] + total["more_calls"] - total["fewer_calls"])
            self.assertEqual(total["frames"], stats["pos_candidates"] + stats["osp_candidates"])
            self.assertEqual(total["edges"], stats["edges"])
            self.assertEqual(total["sample"], prev["sample"]["keys"])
            self.assertEqual(total["subjects"], prev["sample"]["subjects"])
            self.assertLessEqual(total["bits"], total["edges"] * 2 + total["frames"])
            self.assertLessEqual(total["bits"], total["trace_bytes"] * 8)
            self.assertLessEqual(total["trace_bytes"] * 8, total["bits"] + 7 * row["keys"])
            self.assertLessEqual(peaks["peak"], min(call + 1, data["cap"]))
            self.assertLessEqual(peaks["reserved"], 4 * spacing(data["cap"] - 1, call) + 2 * spacing(call, call))
            self.assertLessEqual(peaks["gap_peak"], peaks["reserved"])
