"""Offline checks of actual measurements and rejected in-memory mutations."""

import argparse
from collections import Counter
from fractions import Fraction
from itertools import combinations, product
from math import prod
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import evidence
import sensitivity
import replay
import tables

SOURCE = evidence.SOURCE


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
        for api, arm, s, k in product(("ids", "http"), "TZBDS", "01", self.archive.refs):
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
        for replacement in ({"sweep": "1"}, {"marker": "0"}, {"arm": "B"}, {"position": "1"},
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
        evidence.observed_signature(m | {"packed": lower}, self.archive.refs["strideok"], "T")
        self.reject("markers", 0, packed=lower)
        t = next(i for i, row in enumerate(self.raw["markers"]) if row["route"] == "weighted")
        self.reject("markers", t, group="16384,256,4224,160,5535")
        z = next(i for i, row in enumerate(self.raw["markers"]) if row["route"] == "guarded-packed")
        self.reject("markers", z, route="fallback", group="")
        self.reject("calls", 0, marker="")
        for i, row in enumerate(self.raw["markers"]):
            if row["route"] == "binned":
                g, n = row["group"].rsplit(",", 1)
                self.reject("markers", i, group=g + (",0" if n != "0" else ",2116"))
            if row["route"] == "binned-packed":
                self.reject("markers", i, route="binned", group="16377,513,4193,129,513,0,0")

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
                for arm in "TZBDS"}

    def test_all_estimates(self):
        for r in self.results["ratios"] + self.results["keys"]:
            keys = [k for k, info in self.archive.refs.items() if info["cohort"] == r["cohort"]]
            if r.get("key"):
                keys = [r["key"]]
            else:
                if "nonuniform" in r["subset"]:
                    keys = [k for k in keys if k.startswith(("stride", "fringe"))]
                if r["subset"].endswith("legal"):
                    keys = [k for k in keys if k.endswith("ok")]
                if r["subset"].endswith("declined"):
                    keys = [k for k in keys if not k.endswith("ok")]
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
            pairs = list(zip(clocks["T"], clocks["S"], strict=True))
            small = [min(p) for p in pairs]
            large = [max(p) for p in pairs]
            wins = sum(x < y for x, y in zip(v, small))
            losses = sum(x > y for x, y in zip(v, large))
            self.assertEqual((wins, losses, 60 - wins - losses), (
                r["faster_than_both"], r["slower_than_both"], r["between_or_tied"]))
            self.check_mean(large, small, r["gm_weighted_spread"])
            self.check_mean(v, clocks["T"], r["gm_over_t"])
            self.check_mean(v, clocks["S"], r["gm_over_s"])

    def test_exact_loss_and_tie_ledgers(self):
        references = {r["table"]: r for r in evidence.table("references")}
        for table, kept, full, lost, ties in [("actions", "losses", 28800, 13397, 2),
                                              ("blocks", "block_losses", 21600, 8917, 0)]:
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
        text = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
        for scope, pairs in (("nonuniform_declined", ("BT", "BS", "BZ", "ST")),
                             ("nonuniform", ("DB", "DT", "DS", "ST"))):
            for api, sweep in replay.CELLS:
                data = {r["pair"]: r for r in self.results["ratios"] if
                        (r["api"], r["sweep"], r["subset"]) == (api, sweep, scope)}
                row = [tables.label(api, sweep)]
                row.extend(f"{data[k]['gm']:.6f}" for k in pairs)
                row.extend(str(data[pairs[0]][k]) for k in ("faster", "slower"))
                self.assertEqual(text.count("| " + " | ".join(row) + " |"), 1)
                if scope == "nonuniform":
                    self.assertLess(data["DB"]["gm"], 1)
                elif api == "ids":
                    self.assertGreater(min(data[k]["gm"] for k in ("BT", "BS")), 1)

    def test_diagnostic_agreement_and_scatter(self):
        counts = Counter()
        traces = self.archive.observed
        for api, s, key in product(evidence.APIS, evidence.PASSES, evidence.CASES):
            t, z, b, d, sham = (traces[api, s, arm, key] for arm in "TZBDS")
            self.assertEqual(t, sham)
            self.assertEqual(t["group"].split(",")[-1], t["packed"].split(",")[1])
            if z["route"] == "guarded-packed":
                self.assertEqual(z["packed"], t["packed"])
                self.assertEqual(z["group"], t["group"])
                counts["recovered"] += 1
            else:
                self.assertEqual(z["packed"], "")
                self.assertTrue(key.endswith("ok"))
            if key == "tightwide":
                for candidate in (b, d):
                    self.assertEqual(candidate["packed"], t["packed"])
                    self.assertEqual(candidate["group"], t["group"])
                counts["capacity"] += 1
            else:
                self.assertEqual(b["packed"], d["packed"])
                self.assertEqual(b["packed"], "")
                prefix, bins = d["group"].rsplit(",", 1)
                self.assertEqual(b["group"], prefix)
                slots = 2116 if key.startswith("stride") else 1849 if key.startswith("fringe") else 0
                self.assertEqual(int(bins), slots)
                counts[slots] += 1
        self.assertEqual(counts, {"capacity": 4, 0: 28, 2116: 8, 1849: 8, "recovered": 24})

    def test_model_and_history_drift(self):
        for key, changes in (("singleok", {"bins": "2304"}), ("tightwide", {"capacity": "0"}),
                             ("fringelate", {"rows": "0"}), ("strideok", {"bins": "0"}),
                             ("strideok", {"direct": "1"}), ("strideok", {"queued": "0"})):
            ref = self.archive.refs[key].copy()
            with self.assertRaises(ValueError):
                evidence.bind_model(ref, self.archive.geometry[key], ref["model"] | changes)
        cases = evidence.table("w3c")
        for mode in ("base", "weighted", "guarded", "banded", "binned"):
            altered = [c | {mode: "pass"} for c in cases]
            with self.assertRaises(ValueError):
                evidence.check_history(altered)

    def test_derived_tables_and_summary(self):
        raw = replay.additions(self.archive, self.results)
        self.assertEqual(set(raw), {"summary.json", "errors.json", "diagnostic_processes.tsv",
                                    "timed_processes.tsv"})
        self.assertEqual(raw["errors.json"], b"[]\n")
        for phase in ("diagnostic", "timed"):
            rows = self.results[phase]
            changed = [rows[0] | {"model_band_queued": "449"}, *rows[1:]]
            with self.assertRaises(ValueError):
                replay.verify_results(self.results | {phase: changed})
        shortened = self.results | {"latency": self.results["latency"][:-1]}
        with self.assertRaises(ValueError):
            replay.verify_results(shortened)
        with self.assertRaises(ValueError):
            replay.additions(self.archive, self.results | {"losses": self.results["losses"][:-1]})

    def independent_extrema(self, times):
        # Enumerate three of the six reversed pairs per shift. Dynamic programming
        # keeps both extremes and the number of assignments for each API lead count.
        states = {0: (1, 1, 1)}
        for shift in range(5):
            group = tuple(range(shift, 30, 5))
            update = {}
            for chosen in combinations(group, 3):
                ids = sum(self.archive.sessions["ids", 2*i, "T"]["lead"] == "ids" for i in chosen)
                if ids in (0, 3):
                    continue
                cost = prod(times["S" if i in chosen else "T"][2*i+j] for i in group for j in (0, 1))
                for n, (low, high, count) in states.items():
                    old, top, ways = update.get(n + ids, (cost * low, cost * high, 0))
                    update[n + ids] = (min(cost * low, old), max(cost * high, top), ways + count)
            states = update
        self.assertEqual(states[7][2] + states[8][2], 1180980)
        return min(states[i][0] for i in (7, 8)), max(states[i][1] for i in (7, 8))

    def test_all_balanced_control_extrema(self):
        rows = list(sensitivity.measure(self.results))
        self.assertEqual(len(rows), 24)
        for row in rows:
            keys = ("stridelate", "fringelate")
            if row["subset"] == "nonuniform":
                keys += ("strideok", "fringeok")
            times = self.totals(row["api"], row["sweep"], keys)
            low, high = self.independent_extrema(times)
            for endpoint, expected, value in (("lower_s", high, "low"), ("upper_s", low, "high")):
                selected = set(map(int, row[endpoint].split(",")))
                self.assertEqual(len(selected), 15)
                self.assertEqual(Counter(i % 5 for i in selected), {k: 3 for k in range(5)})
                denom = [times["S" if b//2 in selected else "T"][b] for b in range(60)]
                self.assertEqual(prod(denom), expected)
                self.check_mean(times[row["arm"]], denom, row[value])

    def test_displayed_ranges(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
        values = {(r["subset"], r["api"], r["sweep"], r["arm"]): r
                  for r in sensitivity.measure(self.results)}
        for api, sweep in replay.CELLS:
            row = [tables.label(api, sweep)]
            for group, arm in (("nonuniform_declined", "B"), ("nonuniform", "D")):
                bounds = values[group, api, sweep, arm]
                row.append(f"{bounds['low']:.6f}–{bounds['high']:.6f}")
            self.assertEqual(text.count("| " + " | ".join(row) + " |"), 1)

    def test_paired_sham(self):
        rows = list(sensitivity.primary_sensitivity(self.results))
        self.assertEqual(len(rows), 8)
        for row in rows:
            times = self.totals(row["api"], row["sweep"],
                                replay.GROUPS["primary"][row["subset"]])
            counts = Counter()
            for i in range(0, 60, 2):
                def pair_cost(arm):
                    return times[arm][i] * times[arm][i + 1]
                x, y = map(pair_cost, row["pair"])
                low, high = sorted(map(pair_cost, "ST"))
                counts["faster" if x < y else "slower" if x > y else "tied"] += 1
                counts["below" if x*high < y*low else "above" if x*low > y*high else "inside"] += 1
            for key in ("faster", "slower", "tied", "below", "above", "inside"):
                self.assertEqual(row[key], counts[key])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=evidence.SOURCE)
    SOURCE = parser.parse_args().source
    unittest.main(argv=[sys.argv[0]], verbosity=2)
