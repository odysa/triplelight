"""Arithmetic and qualification controls for the post hoc Explore analysis."""
import contextlib
import csv
from decimal import Decimal
from hashlib import sha256
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import horizons as h
import horizon_chart as chart


class Arithmetic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = h.inputs()
        cls.results = h.study(cls.data)

    def test_aggregate_from_calls(self):
        # Independently filter engine totals by ordinal, without the running label sums.
        for (api, pair), tables in self.results.items():
            calls = [r for r in self.data[api][1] if r["pair"] == pair and r["suite"] == "Explore"]
            self.assertEqual(len(calls), 240)
            for p in tables["prefixes"]:
                chosen = [r for r in calls if r["ordinal"] < p["k"]]
                for engine, key in ((h.TL, "tl_ns"), (h.OX, "ox_ns")):
                    times = [r["elapsed_ns"] for r in chosen if r["engine"] == engine]
                    self.assertEqual(len(times), p["calls_each"])
                    self.assertEqual(sum(times), p[key])
                for omit, key in (({"q010"}, "without_q010_ns"), ({"q013"}, "without_q013_ns"),
                                  ({"q010", "q013"}, "without_both_ns")):
                    diff = sum(r["elapsed_ns"] * (1 if r["engine"] == h.OX else -1)
                               for r in chosen if r["label"] not in omit)
                    self.assertEqual(diff, p[key])

    def test_prefixes_and_losses(self):
        expected = {
            ("owned", 1): ([8, 8, 8, 8, 10, 11], 107689338, -5337212, "q006", -8788835),
            ("owned", 2): ([8, 8, 8, 8, 9, 11], 94477183, -10179200, "q006", -8898185),
            ("http", 1): ([6, 8, 8, 11, 13, 13], 88100908, 49435410, "q008", -5429609),
            ("http", 2): ([7, 8, 9, 11, 12, 12], 78125340, 21232710, "q008", -5881802),
        }
        self.assertEqual(self.results.keys(), expected.keys())
        for key, (wins, floor, omit, worst, loss) in expected.items():
            p, rows = self.results[key]["prefixes"], self.results[key]["labels"]
            self.assertEqual([r["tl_lower"] for r in p], wins)
            self.assertEqual([r["tl_lower_at_k"] for r in p], [wins[0]] + [20] * 5)
            self.assertEqual([r["tl_lower"] + r["ox_lower"] for r in p], [20] * 6)
            self.assertEqual(p[0]["delta_ns"], floor)
            self.assertEqual(p[-1]["without_both_ns"], omit)
            minima = sum(min(r["delta_ns"] for r in rows if r["label"] == q) for q in h.NAMES)
            self.assertEqual(minima, floor)
            self.assertEqual(min((r["delta_ns"], r["label"]) for r in rows if r["k"] == 6), (loss, worst))
            for row in rows:
                self.assertEqual(row["without_label_ns"] + row["delta_ns"], p[row["k"] - 1]["delta_ns"])
        self.assertEqual(self.results["http", 1]["prefixes"][3]["without_both_ns"], 1183)
        common = set.intersection(*({r["label"] for r in t["labels"] if r["k"] == 6 and r["delta_ns"] < 0}
                                    for t in self.results.values()))
        self.assertEqual(common, {"q002", "q003", "q005", "q006", "q008", "q009", "q016"})

    def test_leave_one_out(self):
        reversals = [(api, pair, r["label"], r["k"], r["without_label_ns"])
                     for (api, pair), group in self.results.items() for r in group["labels"]
                     if r["without_label_ns"] <= 0]
        self.assertEqual(reversals, [("owned", 2, "q010", 1, -6349014)])

    def test_rust_charges_from_observations(self):
        with (h.ROOT / "startup/observations.csv").open(encoding="ascii") as f:
            opening = {(int(r["pair"]), r["engine"]): Decimal(r["open_ms"]) * 10**6
                       for r in csv.DictReader(f) if r["worker"] == "owned"}
        for pair in (1, 2):
            for p in self.results["owned", pair]["prefixes"]:
                cost = {}
                for engine in (h.TL, h.OX):
                    selected = [r for r in self.data["owned"][1] if r["pair"] == pair
                                and r["engine"] == engine and r["ordinal"] < p["k"]]
                    cost[engine] = opening[pair, engine] + sum(r["elapsed_ns"] + r["drop_ns"] for r in selected)
                self.assertEqual(cost[h.OX] - cost[h.TL], p["charged_delta_ns"])

    def test_charges_and_order(self):
        expected = {1: (-44127905, 183505039, 609241361, 624770009),
                    2: (-94144843, 128791049, 526779722, 541264624)}
        for (mode, pair), tables in self.results.items():
            p, order = tables["prefixes"], tables["order"]
            self.assertEqual((len(p), len(order)), (6, 120))
            self.assertEqual(max(r["slot"] for r in order if r["delta_ns"] <= 0), 27)
            self.assertEqual((order[27]["label"], order[27]["k"]), ("q010", 1))
            if mode == "http":
                for key in ("destruction_delta_ns", "opening_delta_ns", "charged_delta_ns", "process_delta_ns"):
                    self.assertTrue(all(r[key] is None for r in p + order))
                continue
            self.assertEqual(tuple(r["charged_delta_ns"] for r in (p[2], p[3], p[5])) +
                             (p[5]["process_delta_ns"],), expected[pair])
            self.assertTrue(all(r["process_delta_ns"] is None for r in p[:-1] + order[:-1]))
            self.assertEqual(max(r["slot"] for r in order if r["charged_delta_ns"] <= 0), 87)
            self.assertEqual((order[87]["label"], order[87]["k"]), ("q010", 4))

    def test_reports(self):
        # Independent reconstruction from the ordered calls and the opening table.
        expected = {
            "prefixes": (24, "f46959c34f4447a03ab9ae1b663cde338b9c8933ee5a3c058e74ead3522f7332"),
            "labels": (480, "74cc5337fa118db9fa4dc85eb1dffe1ab212ac1b8917b699e4c6e9e9936bd35b"),
            "order": (480, "2f13407078bf96e16e42d56ef052cf0cd95b66f98632f02072dd38ac34e7e16d"),
        }
        for name, (count, pin) in expected.items():
            with contextlib.redirect_stdout(io.StringIO()) as out:
                h.write_table(self.results, name)
            rows = list(csv.DictReader(io.StringIO(out.getvalue()), delimiter="\t"))
            self.assertEqual(len(rows), count)
            self.assertEqual(sha256(out.getvalue().encode("ascii")).hexdigest(), pin)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            h.report(self.results)
        self.assertEqual(out.getvalue().count("100/100 repeat calls"), 4)

    def test_chart(self):
        graphic = chart.figure(self.results)
        self.assertEqual(graphic, (h.ROOT / "horizons.svg").read_bytes())
        tree = ElementTree.fromstring(graphic)
        self.assertEqual(tree.get("aria-labelledby"), "title description")
        for name in ("title", "description"):
            self.assertTrue(tree.find(f"./*[@id='{name}']").text)
        self.assertFalse(any(e.tag.split("}")[-1] not in {"svg", "title", "desc", "g", "rect", "text"}
                             for e in tree.iter()))


class Controls(unittest.TestCase):
    def test_pins(self):
        for api in h.PINS:
            with self.subTest(api=api), patch.dict(h.PINS, {api: "0" * 64}), self.assertRaises(ValueError):
                h.inputs()
        with patch.object(h, "OPENINGS", "0" * 64), self.assertRaises(ValueError):
            h.inputs()

    def test_attempt_faults_after_pin_check(self):
        for api, i, key, val in (("owned", 0, "status", "wrong"), ("http", 0, "ordinal", 1),
                                 ("owned", 1, "elapsed_ns", 1), ("owned", 2, "drop_ns", 1),
                                 ("http", 501, "status", "completed")):
            data = h.inputs()
            with self.subTest(api=api, key=key):
                self.assertNotEqual(data[api][1][i][key], val)
                data[api][1][i][key] = val
                with self.assertRaises(ValueError):
                    h.study(data)

    def test_failed_start_or_probe(self):
        for field in ("stages", "probes"):
            data = h.inputs()
            with self.subTest(field=field), self.assertRaises(ValueError):
                data["http"][0]["runs"][4][field][0]["status"] = "failed"
                h.study(data)

    def test_truncated_or_duplicated_attempts(self):
        for api in h.PINS:
            for length in (-1, 1):
                data = h.inputs()
                rows = data[api][1]
                with self.subTest(api=api, length=length), self.assertRaises(ValueError):
                    rows[:] = rows[:-1] if length < 0 else rows + rows[-1:]
                    h.study(data)


if __name__ == "__main__":
    unittest.main()
