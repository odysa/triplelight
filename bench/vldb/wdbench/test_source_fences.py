"""Exhaustive small completions, skewed subsets and anchored WDBench aggregates."""
from collections import defaultdict
from itertools import combinations, product
import json
from pathlib import Path
import unittest

from paired_geometry import Bounds
from prepare import Case, digest
from source_fences import NET_POOL, Posting, posting, sources, words
from source_screen import BASE, SEAL, groups
from source_subsets import constrained, enumerate_plans


MAX = (1 << 64) - 1
KEY = (2, 1)


def witness(values, offset, trailing, block):
    rows = [(1, 0, i) for i in range(offset)]
    rows += [(*KEY, v) for v in values]
    rows += [(3, 0, i) for i in range(trailing)]
    ends = [rows[min(i + block, len(rows))-1] for i in range(0, len(rows), block)]
    first = next((i for i, row in enumerate(ends) if row[:2] >= KEY), len(ends))
    stop = next((i+1 for i, row in enumerate(ends) if row[:2] > KEY), len(ends))
    selected = [ends[first-1] if first else (0, 0, 0), *ends[first:stop]]
    bounds = Bounds(offset, offset + len(values), first, stop)
    return bounds, tuple(x for row in selected for x in row), len(rows)


class Authority(unittest.TestCase):
    def test_tight_for_every_completion(self):
        cases = classes = 0
        for block in (2, 3, 4):
            for offset, trailing in product(range(2*block), (0, 1, block)):
                for start in (0, 61, MAX-7):
                    alternatives = defaultdict(list)
                    for n in range(block, 6):
                        for values in combinations(range(start, start+8), n):
                            alternatives[witness(values, offset, trailing, block)].append(values)
                            cases += 1
                    for (b, ends, count), choices in alternatives.items():
                        item = posting(KEY, b, ends, count, block=block, minimum=block)
                        low, high = max(t[0] for t in choices), min(t[-1] for t in choices)
                        self.assertIn((low, high), {(t[0], t[-1]) for t in choices})
                        self.assertEqual((item.low, item.high), (low, high))
                        self.assertEqual(item.width, min(words(t[0], t[-1]) for t in choices))
                        selected = item.enclosed(low, high)
                        f, g = selected.interior
                        self.assertEqual((selected.first, selected.stop), (b.lo//block, (b.hi+block-1)//block))
                        self.assertTrue(f <= g <= selected.stop)
                        classes += 1
        self.assertEqual((cases, classes), (26460, 4860))

    def test_every_closed_subinterval(self):
        values = tuple(range(0, 140, 7))
        for offset in range(8):
            b, ends, n = witness(values, offset, 1, 4)
            side = posting(KEY, b, ends, n, block=4, minimum=4)
            for lo in range(side.low, side.high+1):
                for hi in (lo, side.high):
                    core = side.enclosed(lo, hi)
                    rows = [j for j, value in enumerate(values, offset) if lo <= value <= hi]
                    self.assertTrue(all(core.first <= r//4 < core.stop for r in rows))
                    first, stop = core.interior
                    self.assertTrue(all(lo <= values[i-offset] <= hi
                                        for i in range(4*first, 4*stop)))
            with self.assertRaisesRegex(ValueError, "unproved"):
                side.enclosed(side.low, side.high+1)

    def test_invalid_observations_and_empty_final_prefix(self):
        for n in range(4):
            for lo, extra in product(range(8), repeat=2):
                self.assertIsNone(posting(KEY, *witness(range(n), lo, extra, 4), block=4, minimum=4))
        b, raw, total = witness(range(9), 0, 3, 4)
        for damaged, reason in (
            (raw[:-3], "missing boundary"),
            ((*raw[:5], 2, *raw[6:]), "infeasible"),
            ((*raw[:8], 6, *raw[9:]), "infeasible"),
            ((*raw[:8], MAX, *raw[9:]), "infeasible"),
            ((*raw[:6], 3, 2, 2, *raw[9:]), "matching"),
            ((*raw[:9], *KEY, 19), "upper"),
        ):
            with self.assertRaisesRegex(ValueError, reason):
                posting(KEY, b, damaged, total, block=4, minimum=4)

    def test_subsets_and_strict_skew(self):
        for sizes in product((512, 513, 8192, 8193, 8209), repeat=4):
            sides = [Posting(n, 0, 0, i*10, 9000-i*15, (), i, 256) for i, n in enumerate(sizes)]
            possible, interval = sources(sides)
            exact = set()
            for count in (2, 3, 4):
                for subset in combinations(sides, count):
                    lo = min(p.rows for p in subset)
                    if max(p.rows for p in subset) <= 16*lo:
                        continue
                    exact.update(p.origin for p in subset if p.rows == lo)
                    self.assertTrue(max(p.low for p in subset) <= interval[0] <= interval[1]
                                    <= min(p.high for p in subset))
            self.assertEqual({p.origin for p in possible}, exact)

    def test_independent_rank_offsets_and_ties(self):
        # An aligned pair, an aligned large target and an absent restriction.
        table = {1: Bounds(0, 512, 0, 3), 2: Bounds(512, 1024, 2, 5),
                 3: Bounds(1024, 1024+8193, 4, 37)}
        traces = {}
        for key, b in table.items():
            values = [200 + 3*(256*(i+1)-1-b.lo) for i in range(b.first, b.stop)]
            traces[key] = [0, 0, 0] + [x for tail in values for x in (2, key, tail)]
        self.assertEqual(constrained(table[1], traces[1], 10000), (512, 710, 1733))
        counts, placements = enumerate_plans([("test", [1, 2, 3, 4])], table, traces, 10000)
        self.assertEqual(dict(counts["counts"]), dict(tested=11, short_or_missing=7, balanced=1, skew=3))
        self.assertEqual((counts["placements"], counts["occurrences"]), (4, 2))
        self.assertEqual(placements, {(0, 0), (0, 512)})
        traces[1][8] = traces[1][5]
        with self.assertRaisesRegex(ValueError, "rank differences"):
            constrained(table[1], traces[1], 10000)

    def test_no_duplicate_or_optional_restrictions(self):
        query = (b"SELECT * WHERE { ?x1 <urn:p> <urn:o> . ?x1 <urn:p> <urn:o> . "
                 b"?x2 <urn:q> <urn:t> OPTIONAL { ?x1 <urn:q> <urn:u> } }")
        self.assertEqual(list(groups([Case("opts", 1, query)])), [])
        changed = query.replace(b"?x2", b"?x1")
        shape, = groups([Case("opts", 1, changed)])
        self.assertEqual(shape, ("opts", [(b"<urn:p>", b"<urn:o>"), (b"<urn:q>", b"<urn:t>")]))

    def test_wd_receipt(self):
        raw = (Path(__file__).resolve().parents[2] / "results/vldb-packed-source-fences/eligibility.json").read_bytes()
        self.assertEqual(digest(raw), "f09dd8752fefc1dc586475531620cb7b45f562733f61e0cd2df01f3fdedb0dbe")
        self.assertEqual(digest(BASE.read_bytes()), SEAL)
        report = json.loads(raw)
        self.assertEqual(report["source"]["baseline"], SEAL)
        self.assertEqual(report["groups_per_query"], {"0": 2362, "1": 294, "2": 2})
        for tool in ("source_screen.py", "source_fences.py", "source_subsets.py"):
            self.assertEqual(report["source"]["tools"][tool], digest(Path(__file__).with_name(tool).read_bytes()))
        self.assertEqual((report["queries"], report["shapes"]["all"]["groups"]), (2658, 298))
        operands = report["operands"]
        self.assertEqual((operands["possible_sources"], operands["density_possible"], operands["width_possible"]),
                         (184, 0, 0))
        self.assertEqual(report["keys"]["mask_limit"], NET_POOL//2)
        self.assertGreater(report["margins"]["min_common_words"], 1024)
        self.assertGreater(report["margins"]["min_density_deficit"], 0)
        self.assertEqual((operands["core_bytes"], operands["full_bytes"]), (21825861, 22465208))
        subsets = report["subsets"]
        self.assertEqual(subsets["counts"], dict(tested=431, short_or_missing=76, balanced=107, skew=248))
        self.assertEqual((subsets["possible_widths"], subsets["possible_densities"]), (0, 0))
