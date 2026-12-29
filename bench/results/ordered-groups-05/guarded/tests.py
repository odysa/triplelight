"""Offline checks of actual measurements and rejected in-memory mutations."""

import argparse
from collections import Counter
from fractions import Fraction
from itertools import product
from math import prod
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import evidence
import headroom
import replay
import tables

SOURCE = ROOT / "source"


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive, cls.results = replay.run(SOURCE)
        cls.raw = {k: evidence.table(k) for k in ("calls", "sessions", "receipts", "markers")}
        cls.clocks = {(r["api"], int(r["sweep"]), int(r["block"]), r["arm"], r["key"]): int(r["ns"])
                      for r in cls.raw["calls"] if r["phase"] == "timed"}

    def validate(self, **overrides):
        a = self.archive
        data = self.raw | overrides
        evidence.verify_records(a.refs, a.geometry, data["calls"], data["sessions"],
                                data["receipts"], data["markers"], a.admission)

    def reject(self, name, index, **changes):
        altered = self.raw[name].copy()
        altered[index] = altered[index] | changes
        with self.assertRaises(ValueError):
            self.validate(**{name: altered})

    def test_pin_drift(self):
        for path in (SOURCE / "data" / "expected.tsv", evidence.MEASUREMENTS / "calls.tsv"):
            with self.assertRaises(ValueError):
                evidence.authenticate(path, "0" * 64)
        with self.assertRaises(ValueError):
            replay.verify_results(self.results | {"additional": []})

    def test_second_receipt_reader(self):
        totals = Counter()
        census = Counter()
        for q in self.raw["calls"]:
            phase, key, api = q["phase"], q["key"], q["api"]
            r = self.raw["receipts"][int(q["receipt"])]
            answer = self.archive.refs[key]
            self.assertEqual((r["api"], r["ok"], r["sha256"], r["size"]),
                             (api, "1", answer["sha256"], answer["body_bytes"]))
            transport = (r["native_rows"], r["http"], r["media"])
            if api == "ids":
                self.assertEqual(transport, (answer["rows"], "", ""))
            else:
                self.assertEqual(transport, ("", "200", "application/sparql-results+json"))
            totals[phase] += 1
            totals[phase + "_rows"] += int(answer["rows"])
            totals[phase + "_bytes"] += int(answer["body_bytes"])
            census[phase, api, q["arm"], q["sweep"], key] += 1
        self.assertEqual(totals["diagnostic"], 240)
        self.assertEqual(totals["diagnostic_rows"], 179577 * 20)
        self.assertEqual(totals["diagnostic_bytes"], 23525259 * 20)
        self.assertEqual(totals["timed"], 14400)
        self.assertEqual(totals["timed_rows"], 215492400)
        self.assertEqual(totals["timed_bytes"], 28230310800)
        for api, arm, s, k in product(("ids", "http"), "FTXZS", "01", self.archive.refs):
            self.assertEqual(census["diagnostic", api, arm, s, k], 1)
            self.assertEqual(census["timed", api, arm, s, k], 60)

    def test_order_swap_rejected_despite_matched_bag(self):
        for index in (0, 240):
            q = self.raw["calls"][index]
            key = q["key"]
            self.assertEqual(key, "strideok")
            late = self.archive.refs["stridelate"]
            self.assertEqual(self.archive.refs[key]["body_bytes"], late["body_bytes"])
            self.assertEqual(self.archive.geometry[key]["bag_sha256"],
                             self.archive.geometry["stridelate"]["bag_sha256"])
            wrong = next(r for r in self.raw["receipts"] if r["api"] == q["api"]
                         and r["sha256"] == late["body_sha256"])
            self.reject("calls", index, receipt=wrong["receipt"])

    def test_transport_failures(self):
        for replacement in ({"native_rows": "1"}, {"api": "http"}, {"ok": "0"},
                            {"size": "0"}, {"sha256": "0" * 64}):
            self.reject("receipts", 0, **replacement)
        i = next(i for i, r in enumerate(self.raw["receipts"]) if r["api"] == "http")
        for replacement in ({"native_rows": "1"}, {"http": "206"}, {"media": ""}):
            self.reject("receipts", i, **replacement)

    def test_assignment_and_duration_drift(self):
        for replacement in ({"sweep": "1"}, {"marker": "0"}, {"arm": "T"}, {"position": "1"},
                            {"block": "1"}, {"phase": "diagnostic"}, {"api": "http"},
                            {"ns": "0"}, {"ns": "1234"}, {"drop_ns": "-1"}):
            self.reject("calls", 240, **replacement)
        for replacement in ({"calls": "23"}, {"exit": "1"}, {"wall_ns": "1"}, {"peak_bytes": "0"},
                            {"lead": "http"}, {"samples_sha256": "0" * 64}):
            self.reject("sessions", 10, **replacement)
        all_calls = self.raw["calls"]
        for fewer in (all_calls[1:], all_calls[:-1], all_calls + [all_calls[-1]]):
            with self.assertRaises(ValueError):
                self.validate(calls=fewer)

    def test_marker_drift(self):
        for change in ({"route": "fallback"}, {"bridge": ""}, {"group": "0,0,0"}):
            self.reject("markers", 0, **change)
        # The expression for this query allows three or four packed passes.
        # The sample's exact marker stream records four.
        m = self.raw["markers"][0]
        lower = m["packed"][:-1] + "3"
        evidence.observed_signature(m | {"packed": lower}, self.archive.refs["strideok"], "F")
        self.reject("markers", 0, packed=lower)
        t = next(i for i, row in enumerate(self.raw["markers"]) if row["route"] == "weighted")
        self.reject("markers", t, group="16384,256,4224,160,5535")
        z = next(i for i, row in enumerate(self.raw["markers"]) if row["route"] == "guarded-packed")
        self.reject("markers", z, route="fallback", group="")
        self.reject("calls", 0, marker="")

    def test_limits_and_crossings(self):
        a = self.archive
        for keys, rows, pushes in [(evidence.PRIMARY, 89721, 41921),
                                   (evidence.SECONDARY, 89856, 16640)]:
            self.assertEqual(sum(int(a.geometry[k]["rows"]) for k in keys), rows)
            self.assertEqual(sum(int(a.geometry[k]["pushes"]) for k in keys), pushes)
        for key, changes in [("strideok", {"candidates": "524289"}),
                             ("stridelate", {"strict_crossings": "0"}),
                             ("fringelate", {"unique_keys": "960"}),
                             ("singleok", {"rows": str(2**20 + 1)}),
                             ("tightwide", {"inner": "128", "candidates": str(128 * 4064)})]:
            altered = a.geometry | {key: a.geometry[key] | changes}
            with self.assertRaises(ValueError):
                evidence.check_geometry(a.refs, altered)

    def test_position_crossing_and_mirrors(self):
        for api in evidence.APIS:
            all_rows = []
            crossings = Counter()
            for b in range(60):
                lead, arms, cases = evidence.layout(b)
                if api == "http":
                    arms = arms[::-1]
                all_rows.append((lead, arms, cases))
                for (i, a), (j, k) in product(enumerate(arms), enumerate(cases)):
                    crossings[a, i, k, j] += 1
            self.assertEqual((len(crossings), set(crossings.values())), (3600, {1}))
            for first, second in zip(all_rows[::2], all_rows[1::2], strict=True):
                self.assertEqual(second, (first[0], first[1][::-1], first[2][::-1]))
            for leading in (None, "http", "ids"):
                for index, total, split in [(1, {12}, {6}), (2, {5}, {2, 3})]:
                    orders = [r[index] for r in all_rows if leading is None or r[0] == leading]
                    positions = Counter((k, i) for row in orders for i, k in enumerate(row))
                    edges = Counter((x, y) for row in orders for x, y in zip(row, row[1:]))
                    expected = total if leading is None else split
                    self.assertEqual(set(positions.values()), expected)
                    self.assertEqual(set(edges.values()), expected)

    def check_mean(self, left, right, estimate):
        # Independent integer certificate for six-place rounding of a positive product root.
        n = len(left)
        numerator = prod(left) * 2000000**n
        denominator = prod(right)
        target = round(estimate * 10**6)
        lower = denominator * (2 * target - 1)**n
        upper = denominator * (2 * target + 1)**n
        if target % 2:
            self.assertTrue(lower < numerator < upper)
        else:
            self.assertTrue(lower <= numerator <= upper)

    def totals(self, api, s, keys):
        return {arm: [sum(self.clocks[api, s, b, arm, k] for k in keys) for b in range(60)]
                for arm in "FTXZS"}

    def test_all_overall_estimates(self):
        for r in self.results["ratios"]:
            if r["subset"] != "overall":
                continue
            keys = [k for k, info in self.archive.refs.items() if info["cohort"] == r["cohort"]]
            times = self.totals(r["api"], r["sweep"], keys)
            x, y = r["pair"]
            self.check_mean(times[x], times[y], r["gm"])
        for n in (1, 2, 30, 60):
            self.assertEqual(replay.mean([Fraction(2000001, 2000000)] * n), 1)
            self.assertEqual(replay.mean([Fraction(2000003, 2000000)] * n), 1.000002)

    def test_both_controls_and_symmetric_spread(self):
        for r in self.results["calibration"]:
            keys = (r["key"],) if r["key"] else replay.GROUPS[r["cohort"]][r["subset"]]
            clocks = self.totals(r["api"], r["sweep"], keys)
            v = clocks[r["arm"]]
            pairs = list(zip(clocks["F"], clocks["S"], strict=True))
            small = [min(p) for p in pairs]
            large = [max(p) for p in pairs]
            wins = sum(x < y for x, y in zip(v, small))
            losses = sum(x > y for x, y in zip(v, large))
            self.assertEqual((wins, losses, 60 - wins - losses), (
                r["faster_than_both"], r["slower_than_both"], r["between_or_tied"]))
            self.check_mean(large, small, r["gm_packed_spread"])
            self.check_mean(v, clocks["F"], r["gm_over_f"])
            self.check_mean(v, clocks["S"], r["gm_over_s"])

    def test_exact_loss_and_tie_ledgers(self):
        references = {r["table"]: r for r in evidence.table("references")}
        for table, kept, full, lost, ties in [("actions", "losses", 28800, 13467, 4),
                                              ("blocks", "block_losses", 21600, 10335, 0)]:
            data = self.results[table]
            self.assertEqual(len(data), full)
            self.assertEqual(sum(x["candidate_ns"] == x["control_ns"] for x in data), ties)
            selected = [x for x in data if x["candidate_ns"] > x["control_ns"]]
            self.assertEqual(selected, self.results[kept])
            self.assertEqual(len(selected), lost)
            with self.assertRaises(ValueError):
                replay.verify_table(references[kept], selected[1:])
            one = selected[0]
            changed = [one | {"candidate_ns": one["candidate_ns"] + 1}, *selected[1:]]
            with self.assertRaises(ValueError):
                replay.verify_table(references[kept], changed)

    def test_displayed_primary_values(self):
        README = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
        for api, sweep in replay.CELLS:
            ratios = {r["pair"]: r["gm"] for r in self.results["ratios"]
                      if (r["api"], r["sweep"], r["subset"], r["cohort"])
                      == (api, sweep, "overall", "primary")}
            row = [tables.label(api, sweep)]
            row.extend(f"{ratios[k]:.6f}" for k in ("TF", "ZT", "ZX", "XF", "SF", "TS", "ZF", "ZS"))
            self.assertEqual(README.count("| " + " | ".join(row) + " |"), 1)
            self.assertGreater(ratios["ZT"], 1)
        http = [r for r in self.raw["calls"] if r["phase"] == "timed" and r["arm"] == "Z"
                and r["sweep"] == "1" and r["api"] == "http" and r["key"] in evidence.PRIMARY]
        self.assertEqual(len(http), 360)
        top = sorted(http, key=lambda r: -int(r["ns"]))[:4]
        self.assertEqual([int(q["block"]) for q in top], [55, 55, 55, 26])
        self.assertEqual(int(top[-1]["ns"]), 8928000)

    def test_diagnostic_packed_agreement(self):
        matches = Counter()
        traces = self.archive.observed
        for api, s, key in product(evidence.APIS, evidence.PASSES, evidence.CASES):
            f, t, x, z, sham = [traces[api, s, arm, key] for arm in "FTXZS"]
            self.assertEqual(f, sham)
            matches["T"] += t["packed"] == f["packed"]
            self.assertEqual(t["group"].split(",")[-1], f["packed"].split(",")[1])
            if z["route"] == "guarded-packed":
                matches["Z"] += z["packed"] == f["packed"]
                matches["fallback"] += 1
                matches["replayed"] += x["packed"] == f["packed"]
                self.assertEqual(x["route"], "fallback")
                self.assertEqual(z["group"], t["group"])
            else:
                self.assertEqual(z["group"], x["group"])
                self.assertEqual(z["packed"], "")
        self.assertEqual(matches, Counter(T=48, Z=24, fallback=24, replayed=4))

    def test_static_choice_bounds(self):
        result = headroom.search(self.archive)
        self.assertEqual([len(result[k]) for k in ("policies", "folds", "summary")], [512, 480, 16])
        for row in result["summary"]:
            cohort, api, s = row["cohort"], row["api"], row["sweep"]
            keys = replay.GROUPS[cohort]["overall"]
            controls = self.totals(api, s, keys)
            options = {}
            for mask in range(64):
                pattern = "".join("Z" if mask & (2**i) else "T" for i in range(6))
                paired = range(0, 4 if cohort == "primary" else 6, 2)
                if row["rule"] == "counts" and any(pattern[j] != pattern[j+1] for j in paired):
                    continue
                options[mask] = [sum(self.clocks[api, s, b, m, k] for m, k in zip(pattern, keys))
                                 for b in range(60)]
            self.assertEqual(len(options), row["choices"])
            best = min(options, key=lambda k: prod(options[k]))
            self.assertEqual(row["mask"], best)
            held = []
            for i in range(0, 60, 2):
                k = min(options, key=lambda m: prod(options[m][:i] + options[m][i+2:]))
                held.extend(options[k][i:i+2])
            for arm in "FS":
                self.check_mean(options[best], controls[arm], row["over_" + arm.lower()])
                self.check_mean(held, controls[arm], row["omitted_" + arm.lower()])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "source")
    SOURCE = parser.parse_args().source
    unittest.main(argv=[sys.argv[0]], verbosity=2)
