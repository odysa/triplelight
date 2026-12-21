import gzip
from itertools import accumulate, product
import json
from pathlib import Path
import unittest

from paired_report import CALLS, signature
from paired_scan import slices, typed
from paired_stress import CAPS, GAP, GROUPS, REVISION, WIDTH, designs, fixture
from prepare import digest

EVIDENCE = Path(__file__).resolve().parents[2] / "results" / "wd-cover-frontier"


class PhaseControls(unittest.TestCase):
    def test_match_input_dimensions(self):
        cases = list(designs())
        self.assertEqual(len(cases), 6)
        self.assertEqual(len({(shift, tuple(groups)) for _, shift, groups in cases}), 6)
        for _, shift, groups in cases:
            self.assertEqual(sum(groups), 6144)
            self.assertTrue(all(n > 0 for n in groups))
            self.assertIn(shift, (WIDTH // 2, WIDTH))
            self.assertEqual(len(groups), GROUPS)
            self.assertEqual(sum(groups) + GAP * (len(groups) - 1), 53248)

    def test_pread_caps_and_unbought_frames(self):
        required = [1, 1, 1, 0, 1, 1]
        widths = [2, 1, 2, 1, 2, 2]
        self.assertEqual(list(slices(widths, required, 4)), [(0, 2, 3), (2, 3, 2), (4, 6, 4)])
        self.assertEqual(list(slices(widths, required, 5)), [(0, 3, 5), (4, 6, 4)])
        with self.assertRaises(ValueError):
            list(slices(widths, required, 1))

    def test_bag_retains_only_true_multiplicity(self):
        a, b = b"<urn:s:a>", b"<urn:s:b>"
        self.assertEqual(typed([a, b]), typed([b, a]))
        self.assertNotEqual(typed([a, a, b]), typed([a, b]))


def interval_table(orders, cap, call):
    """Materialize all feasible calls and solve the interval cover by prefix enumeration."""
    bounds = [[0] + [high for high, _ in order["fences"]] for order in orders]
    a, b = bounds
    edges = [(i, j) for i in range(len(a) - 1) for j in range(len(b) - 1)
             if max(a[i], b[j]) < min(a[i + 1], b[j + 1])]
    calls = []
    for r, order in enumerate(orders):
        offsets = list(accumulate((w for _, w in order["fences"]), initial=0))
        for i in range(len(offsets) - 1):
            for j in range(i + 1, len(offsets)):
                width = offsets[j] - offsets[i]
                if width <= cap:
                    start = sum(e[r] < i for e in edges)
                    stop = sum(e[r] < j for e in edges)
                    calls.append((start, stop, call + width))
    price = [0]
    for t in range(len(edges)):
        price.append(min(price[i] + cost for i, j, cost in calls if i <= t < j))
    return price[-1], len(calls), edges


class ScanReceipts(unittest.TestCase):
    def test_allocation_fix_preserves_every_scan(self):
        versions = []
        for name in ("stress-rounding.json.gz", "stress.json.gz"):
            panel = json.loads(gzip.decompress((EVIDENCE / name).read_bytes()))
            reservations = [run["stats"].pop("reserved") for graph in panel["graphs"]
                            for build in graph["builds"] for run in build["prices"]]
            versions.append((panel, reservations))
        (initial, old), (updated, new) = versions
        self.assertEqual(initial, updated)
        self.assertEqual(sum(x > y for x, y in zip(old, new, strict=True)), 48)
        self.assertTrue(all(x >= y for x, y in zip(old, new, strict=True)))

    def check_reads(self, orders, common, run, plan, row, edges):
        self.assertEqual(row["rows"], 6144)
        self.assertEqual(signature(row["requests"]), row["requests_sha256"])
        self.assertEqual(len(row["requests"]), row["calls"])
        self.assertEqual(sum(n for _, _, n, _ in row["requests"]), row["payload"])
        bought = [bytes.fromhex(x) for x in row["masks"]]
        self.assertEqual([sum(m) for m in bought], row["frames"])
        self.assertTrue(all(bought[0][i] or bought[1][j] for i, j in edges))
        for r, order in enumerate(orders):
            # Expand each issued call to its whole native frames. Enforce
            # exact coverage of the mask, including paid padding.
            offsets = list(accumulate((w for _, w in order["fences"]), initial=order["offset"]))
            issued = []
            for role, start, size, fingerprint in row["requests"]:
                self.assertTrue(0 < size <= run["cap"])
                self.assertEqual(len(bytes.fromhex(fingerprint)), 32)
                self.assertIn(role, (0, 1))
                if r == role:
                    issued.extend(range(offsets.index(start), offsets.index(start + size)))
            self.assertEqual(len(bought[r]), len(offsets) - 1)
            self.assertEqual(issued, [i for i, yes in enumerate(bought[r]) if yes])
        n = 1 if plan in ("pos", "osp") else 2
        self.assertEqual(row["directory_bytes"], n * (24 + 208 * 36 + 32))
        self.assertEqual(row["directory_calls"], n * 2)
        self.assertEqual(row["warm"], row["payload"] + run["call"] * row["calls"])
        self.assertEqual(row["role_open"], row["warm"] + row["directory_bytes"] + run["call"] * n * 2)
        self.assertEqual(row["with_open"], row["role_open"] + common["bytes"] + run["call"] * 5)

    def test_all_issued_requests(self):
        data = json.loads(gzip.decompress((EVIDENCE / "stress.json.gz").read_bytes()))
        self.assertEqual(data["builder"], REVISION)
        hashes = set()
        for graph, (name, shift, groups) in zip(data["graphs"], designs(), strict=True):
            source, subjects = fixture(shift, groups)
            self.assertEqual([graph["name"], graph["shift"], graph["groups"]], [name, shift, groups])
            self.assertEqual(graph["source_sha256"], digest(source))
            answer = typed(subjects)
            for adaptive, build in zip((False, True), graph["builds"], strict=True):
                self.assertIs(adaptive, build["adaptive"])
                self.assertEqual(answer, build["answer"])
                hashes.add(build["files"]["dictionary.unified"]["sha256"])
                common = build["common"]
                self.assertEqual(common["calls"], 5)
                self.assertEqual(common["bytes"], 170 + 8 + 40 + common["directory"] + common["key_block"])
                for (cap, call), run in zip(product(CAPS, CALLS), build["prices"], strict=True):
                    self.assertEqual((cap, call), (run["cap"], run["call"]))
                    exact, size, edges = interval_table(build["orders"], cap, call)
                    self.assertEqual((exact, size), (run["dual"], run["constraints"]))
                    plans = run["plans"]
                    self.assertEqual(set(plans), {"pos", "osp", "cheapest", "cover"})
                    self.assertEqual(exact, plans["cover"]["warm"])
                    self.assertEqual(min(plans[r]["warm"] for r in ("pos", "osp")), plans["cheapest"]["warm"])
                    self.assertLessEqual(exact, plans["cheapest"]["warm"])
                    for k, row in plans.items():
                        self.check_reads(build["orders"], common, run, k, row, edges)
        self.assertEqual(len(hashes), 1)
