"""Guard the comparison population, percentile convention and rendered numbers."""

import csv
import unittest
import xml.etree.ElementTree as ET

import peer_charts as charts


class Comparisons(unittest.TestCase):
    def test_one_failure_removes_the_matching_slot_for_every_arm(self):
        def passed(ms):
            return ["completed", ms * 1_000_000, None, None]

        data = {
            "small": {
                "calls": {
                    "first": {"a": [passed(3)], "b": [passed(4)]},
                    "warm": {
                        "a": [passed(1), passed(9)],
                        "b": [["wrong", 5, None, None], passed(6)],
                    },
                }
            }
        }
        names = {"a": "A", "b": "B"}
        self.assertEqual(
            charts.embedded(data, names),
            [("A", "3/3", [9, 9, 9], None), ("B", "2/3", [6, 6, 6], None)],
        )
        self.assertEqual(charts.embedded(data, names, "first")[0][2], [3, 3, 3])
        data["small"]["calls"]["warm"]["b"].pop()
        with self.assertRaises(ValueError):
            charts.embedded(data, names)

    def test_first_and_repeat_medians_need_the_same_slots(self):
        # Equal counts can hide a different set of matched labels.
        ok = ["completed", 1_000_000, None, None]
        wrong = ["wrong", 2_000_000, None, None]
        phases = {
            "first": {"a": [ok, ok], "b": [ok, wrong]},
            "warm": {"a": [ok, ok], "b": [wrong, ok]},
        }
        data = {"suite": {"calls": phases}}
        names = {"a": "A", "b": "B"}
        with self.assertRaisesRegex(ValueError, "Different first and repeat support"):
            charts.first_medians(data, names)
        phases["warm"]["b"].reverse()
        self.assertEqual(charts.first_medians(data, names), [1, 1])
        del phases["first"]["a"]
        with self.assertRaisesRegex(ValueError, "Different first and repeat support"):
            charts.first_medians(data, names)

    def test_phase_labels_and_python_median_reversal(self):
        rendered = dict(charts.charts())
        texts = {
            name: [el.text for el in ET.fromstring(data).findall(".//{*}text")]
            for name, data in rendered.items()
        }
        embedded = texts["embedded"]
        self.assertEqual(embedded.count("Repeat p50"), 3)
        # The captured binding rows come after the generated controls.
        for title, first, repeat in [
            ("TripleLight Python", "5.797", "0.195"),
            ("PyOxigraph", "5.164", "0.705"),
        ]:
            i = max(j for j, text in enumerate(embedded) if text == title)
            self.assertEqual(embedded[i + 1 : i + 4], ["296/296", first, repeat])
        self.assertNotIn("First p50", texts["http"])
        self.assertIn("after warmup", texts["http"][0])

    def test_eligible_query_texts(self):
        # The receipt stores trials in sorted label order within each suite.
        with (charts.ROOT / "bench/vldb/value_study/oracle.tsv").open(encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
        panels = charts.read("embedded-controls-01/receipt.json")["panels"]
        for roster, expected in [
            (charts.GENERATED, (12, 5)),
            (charts.CAPTURED, (148, 72)),
        ]:
            passed = []
            for title, panel in panels.items():
                warm = panel["calls"]["warm"]
                if warm.keys() != roster.keys():
                    continue
                suite = title.removeprefix("embedded-")
                labels = {r["key"]: r["query_sha256"] for r in rows if r["suite"] == suite}
                for key, calls in zip(sorted(labels) * 2, zip(*warm.values(), strict=True), strict=True):
                    if all(c[0] == "completed" for c in calls):
                        passed.append(labels[key])
            self.assertEqual((len(passed), len(set(passed))), expected)

    def test_coverage_keeps_untimed_and_blocked_engines(self):
        svg = ET.fromstring(charts.coverage())
        fields = [el.text for el in svg.findall(".//{*}text")]
        for engine, status in [
            ("Blazegraph", "Checked"),
            ("Mulgara", "Stopped"),
            ("GraphDB, RDFox", "Excluded"),
        ]:
            i = fields.index(engine)
            self.assertEqual(fields[i + 2 : i + 4], [status, "—"])

    def test_nearest_rank(self):
        self.assertEqual(charts.percentiles(range(12_000_000, 0, -1_000_000)), [6, 12, 12])
        with self.assertRaises(ValueError):
            charts.percentiles([])

    def test_http_uses_common_service_times_only(self):
        report = charts.read("system-peers-01/repair/report.json")
        common = charts.read("system-peers-01/semantics.json")["repair"]["common"]
        rows = charts.http(report, common)
        self.assertEqual(
            rows[1],
            ("TripleLight candidate", "54/63", [0.739745, 6.542711, 7.765792], 664.359),
        )
        guide = (charts.ROOT / "docs/competitors.md").read_text(encoding="utf-8")
        for title, count, latencies, rate in rows:
            values = " | ".join(f"{n:.3f}" for n in latencies + [rate])
            self.assertIn(f"| {title} | {count} | {values} |", guide)
        common["keys"].pop()
        with self.assertRaises(ValueError):
            charts.http(report, common)

    def test_no_ratio_for_failed_explore_comparison(self):
        svg = ET.fromstring(charts.paired())
        self.assertEqual(len(svg.findall(".//{*}circle")), 11)
        self.assertIn("No timing. 13 of 20 queries", "".join(svg.itertext()))

    def test_published_charts_and_alternative_tables_agree(self):
        panels = charts.read("embedded-controls-01/receipt.json")["panels"]
        guide = (charts.ROOT / "docs/competitors.md").read_text(encoding="utf-8")
        for names in (charts.GENERATED, charts.CAPTURED):
            for phase in ("first", "warm"):
                for label, count, latency, _ in charts.embedded(panels, names, phase):
                    expected = " / ".join(f"{n:,.3f}" for n in latency)
                    self.assertTrue(
                        any(
                            f"| {label} | {count} |" in line and expected in line
                            for line in guide.splitlines()
                        ),
                        (label, phase, expected),
                    )
        for name, text in charts.charts():
            svg = ET.fromstring(text)
            self.assertEqual(svg.get("role"), "img")
            self.assertEqual((charts.ASSETS / f"comparison-{name}.svg").read_bytes(), text.encode())
