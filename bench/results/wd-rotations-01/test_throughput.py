"""Check the chart independently from the session records and the published report."""
from collections import Counter
import csv
import json
from pathlib import Path
from statistics import geometric_mean
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import throughput

SVG = "{http://www.w3.org/2000/svg}"
MODES = ("ids", "http")
CACHES = ("cold", "repeat")
POLICIES = ("baseline", "forward", "heuristic", "meeting", "reverse", "paired", "independent")


def rounded(numerator, denominator, places=3):
    """Exact nearest integer, ties to even, then insert the decimal point."""
    scale = 10**places
    q, r = divmod(numerator * scale, denominator)
    if 2*r > denominator or (2*r == denominator and q % 2):
        q += 1
    return f"{q // scale}.{q % scale:0{places}d}"


class Throughput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = (ROOT / "sessions.jsonl").read_bytes()
        cls.sessions = [json.loads(row) for row in cls.raw.splitlines()]
        cls.stats = throughput.measure(cls.raw)
        cls.image = (ROOT / "throughput.svg").read_bytes()
        cls.svg = ET.fromstring(cls.image)

    def test_projection_is_pinned(self):
        with self.assertRaises(ValueError):
            throughput.measure(self.raw + b"\n")

    def test_one_cold_and_one_repeat_per_assignment(self):
        self.assertEqual(len(self.sessions), 196)
        seen = set()
        for i in range(0, 196, 2):
            first, second = self.sessions[i:i+2]
            self.assertEqual((first["cache"], second["cache"]), CACHES)
            self.assertEqual(first["before"], [0]*6)
            self.assertIs(first["advice"], True)
            self.assertIs(second["advice"], False)
            for col in ("policy", "mode", "slot", "block"):
                self.assertEqual(first[col], second[col])
            for s in (first, second):
                key = s["policy"], s["mode"], s["cache"], s["block"]
                self.assertNotIn(key, seen)
                seen.add(key)
                self.assertEqual(len(s["samples"]), 10)
                self.assertEqual(len({r["case"] for r in s["samples"]}), 10)
                self.assertGreater(s["elapsed_ns"], sum(r["wall_ns"] for r in s["samples"]))

    def test_all_clocks_and_completion(self):
        heading, *rows = csv.reader(throughput.table(self.stats), delimiter="\t")
        self.assertEqual(heading[6:], ["elapsed_ns", "verified_per_second", "exchange_ns", "outside_exchange_ns"])
        self.assertEqual(len(rows), 28)
        self.assertEqual(len(self.svg.findall(SVG+"g")), 28)
        for policy in POLICIES:
            for mode in MODES:
                for cache in CACHES:
                    key = policy, mode, cache
                    sessions = [s for s in self.sessions if (s["policy"], s["mode"], s["cache"]) == key]
                    self.assertEqual(sorted(s["block"] for s in sessions), list(range(7)))
                    elapsed = sum(s["elapsed_ns"] for s in sessions)
                    samples = [r for s in sessions for r in s["samples"]]
                    failures = [(r["case"], r["status"], r["reference"]) for r in samples if r["status"] != "ok"]
                    n = 7 if policy == "baseline" else 0
                    self.assertEqual(failures, [("c2rpqs/143", "timeout", "incomplete")]*n)
                    good = sum(r["status"] == "ok" and r["reference"] == "match" for r in samples)
                    self.assertEqual(good, 70 - n)
                    numerator = good * 10**9
                    exchange = sum(r["wall_ns"] for r in samples)
                    expected = [*key, str(good), "70", str(n), str(elapsed), rounded(numerator, elapsed, 9),
                                str(exchange), str(elapsed-exchange)]
                    self.assertIn(expected, rows)
                    cell_id = "-".join(key)
                    group = self.svg.find(f"{SVG}g[@id='{cell_id}']")
                    self.assertEqual(group.findtext(SVG+"text"), rounded(numerator, elapsed))
                    # The 132-pixel interval runs from zero to 0.50 verified answers per second.
                    self.assertEqual(group.find(SVG+"rect").get("width"), rounded(numerator*132*2, elapsed))

    def test_response_sizes_and_session_boundaries(self):
        caption = (ROOT / "throughput.md").read_text(encoding="utf-8")
        for session in self.sessions:
            sizes = {r["case"]:r["typed_rows"] for r in session["samples"] if r["reference"] == "match"}
            if session["policy"] != "baseline":
                self.assertEqual(sizes.pop("c2rpqs/143"), 709993)
            self.assertEqual(sum(sizes.values()), 22082)
        for base, expected in [(True, ("1.9", "2.8")), (False, ("48.2", "58.0"))]:
            shares = [rounded(100*(v.elapsed_ns-v.exchange_ns), v.elapsed_ns, 1)
                      for k,v in self.stats.items() if (k[0] == "baseline") == base]
            self.assertEqual((min(shares, key=float), max(shares, key=float)), expected)
            for x in expected:
                self.assertIn(x+"%", caption)

    def test_caption_latency_subsets(self):
        # These ratios use the Rust ID query clock. The plotted rates use the full session.
        caption = (ROOT / "throughput.md").read_text(encoding="utf-8")
        with (ROOT / "sensitivity.tsv").open(encoding="utf-8", newline="") as stream:
            rows = {r["subset"]: r for r in csv.DictReader(stream, delimiter="\t")
                    if (r["api"], r["cache"], r["control"]) == ("ids", "cold", "heuristic")}
        for subset, count in (("common", 9), ("all", 10)):
            sums = {}
            for s in self.sessions:
                if s["mode"] == "ids" and s["cache"] == "cold" and s["policy"] in ("heuristic", "meeting"):
                    ts = [r["ids_ns"] for r in s["samples"] if count == 10 or r["case"] != "c2rpqs/143"]
                    self.assertEqual(len(ts), count)
                    sums[s["block"], s["policy"]] = sum(ts)
            mean = geometric_mean(sums[b, "heuristic"] / sums[b, "meeting"] for b in range(7))
            self.assertEqual(f"{mean:.9f}", rows[subset]["speedup"])
            self.assertIn(f"{mean:.3f}", caption)

    def test_report_agreement(self):
        reported = {}
        for line in (ROOT / "report.md").read_text(encoding="utf-8").splitlines():
            if line.startswith(("## IDS ", "## HTTP ")):
                _, mode, cache = line.lower().split()
            if line.startswith("| "):
                fields = line[2:-2].split(" | ")
                if fields[0] in POLICIES:
                    reported[fields[0], mode, cache] = tuple(fields[1:5])
        self.assertEqual(reported, {k: (str(v.matches), str(v.timeouts), "0", f"{v.rate:.3f}")
                                    for k, v in self.stats.items()})

    def test_accessible_self_contained_svg(self):
        self.assertEqual(self.image, throughput.figure(self.stats))
        self.assertEqual(self.svg.get("aria-labelledby"), "title description")
        self.assertTrue(self.svg.findtext(SVG+"title"))
        self.assertTrue(self.svg.findtext(SVG+"desc"))
        labels = Counter(node.text for node in self.svg.iter(SVG+"text"))
        self.assertEqual((labels["63/70"], labels["70/70"]), (1, 6))
        self.assertTrue(any("1,932 of 1,960" in text for text in labels))
        for node in self.svg.iter():
            self.assertIn(node.tag, {SVG+x for x in ("svg", "title", "desc", "text", "rect", "line", "g")})
            self.assertFalse(any("href" in k or "url(" in v or k.startswith("on") for k, v in node.items()))


if __name__ == "__main__":
    unittest.main()
