"""Exhaustive tiny attribution checks and independent totals from the published slot ledger."""
from copy import deepcopy
import csv
import gzip
import io
from itertools import combinations, product
from types import SimpleNamespace
import unittest

import corpus
import corpus_influence as audit
import corpus_phases as phases
import corpus_sensitivity as limits
from corpus_order import SECOND, Sweep
from corpus_pack import RESULTS, digest, encoded, parse


def sample(wall, measured, status="ok", read=0, body=0, restart=0):
    return phases.Slot(status, wall, measured, body, read, 0, 0, 0, restart)


class Accounting(unittest.TestCase):
    def test_all_short_signed_omissions(self):
        for n in range(1, 7):
            for values in product((-2, 0, 1), repeat=n):
                total = sum(values)
                result = limits.omissions(dict(enumerate(values)))
                erase = lambda removed: (total - removed) * total <= 0
                size = next(r for r in range(n + 1) if any(erase(sum(s)) for s in combinations(values, r)))
                self.assertEqual(result["fewest_deleted"], size)
                self.assertEqual(result["single_deletion_range_ns"], [total - max(values), total - min(values)])
                if total:
                    block = min((length, i) for i in range(n) for length in range(1, n - i + 1)
                                if erase(sum(values[i:i+length])))
                    found = result["shortest_block"]
                    self.assertEqual((found["slots"], found["first"]), block)

    def test_read_price_threshold_and_orientation(self):
        cases = ([(6, 1), (9, 0)], [(4, 3), (8, 1)])
        for control, candidate in (cases, cases[::-1]):
            record = limits.read_bounds(control, candidate)
            floor = record["minimum_bytes_per_s_for_same_strict_sign"]
            self.assertEqual(floor, SECOND // 3 + 1)
            for r in (floor - 1, floor):
                x, y = (limits.stalls(c, r) for c in (control, candidate))
                shift = record["observed_delta_ns"]
                self.assertEqual(shift - y > 0 or shift + x < 0, r == floor)
            for rate, interval in record["adjusted_delta_ns_by_mib_s"].items():
                def possible(entries):
                    ranges = [range(t - limits.stalls([(t, b)], rate << 20), t + 1) for t, b in entries]
                    return list(map(sum, product(*ranges)))
                u, v = map(possible, (control, candidate))
                self.assertEqual(interval, [min(v) - max(u), max(v) - min(u)])
        for t, y, x, z in product((1, 3, 5), repeat=4):
            a, b = sample(t, t, read=x), sample(y, y, read=z)
            need = limits.read_bounds([(t, x)], [(y, z)])["minimum_bytes_per_s_for_same_strict_sign"]
            self.assertEqual(limits.slot_floor(a, b, y - t), need)

    def test_disposition_change_and_missing_meter(self):
        a = sample(12, 11, "timeout")
        b = sample(5, None, "oversized_bytes", restart=1)
        v = audit.changes(a, b)
        self.assertEqual((v["typed_ns"], v["unpaired_wall_ns"], v["triggers"]), (0, -7, 1))
        self.assertEqual(audit.changes(a, sample(4, 3))["unpaired_wall_ns"], -8)
        p = audit.changes(a, sample(14, 12, "timeout"))
        self.assertEqual((p["same_failure_ns"], p["meter_gap_ns"]), (1, 1))

    def test_unmeasured_restart_model(self):
        a = sample(100, 20, body=500)
        b = sample(200, 40, "oversized_rows", body=1000)
        ids = SimpleNamespace(slots={"a": a, "b": sample(140, 90, "oversized_rows")}, restarts=0,
                              post_budget=[10, 10])
        http = SimpleNamespace(slots={"a": a, "b": b}, restarts=2, post_budget=[100, 100])
        rates = limits.restart_sensitivity(http, ids)["common_restart_ns_by_validation_factor"]
        self.assertEqual(rates[0], [45, 45])
        self.assertEqual(rates[1], [35, 45])
        self.assertEqual(rates[16], [0, 45])

    def test_reciprocal_order_cancellation(self):
        def job(t):
            return SimpleNamespace(slots={"active": sample(t, t), "neutral": sample(4, 4)})
        pairs = {"ids": (job(8), job(1)), "http": (job(2), job(1))}
        result, rows = limits.orientation(pairs, ["active"], {"neutral": {"sites": []}})
        self.assertEqual(rows["active"]["combined_ppm"], 4_000_000)
        self.assertEqual(rows["active"]["ids_over_http_factor_ppm"], 2_000_000)
        self.assertEqual(result["controls"]["no_site"]["shifts"][95]["active_above"], ["active"])

    def test_observer_envelope_uses_a_separate_choice_per_case(self):
        def job(x, y):
            return SimpleNamespace(slots={"p": sample(x, x), "q": sample(y, y)})
        static = {"p": {"sites": ["star/both"]}, "q": {"sites": []}}
        data = limits.intervening(job(3, 9), job(8, 5), job(1, 4), ["p"], static)
        self.assertEqual(data["all"]["reference_range_ns"], [8, 17])
        self.assertEqual(data["all"]["delta_ns"], [-12, -3])
        self.assertEqual(data["all"]["strict_sign_until_factor"], (8, 5))
        self.assertEqual(data["no_site"]["delta_ns"], [-5, -1])


class PublishedAttribution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = RESULTS / "crj-corpus"
        cls.runs, cls.hashes = corpus.load(cls.root)

    def test_strict_phase_bindings(self):
        tag = corpus.BASE.format("http")
        run = self.runs[tag]
        raw = parse(gzip.decompress((self.root / "influence" / f"{tag}.json.gz").read_bytes()))
        sweep = Sweep(run)
        for field in ("binding", "clock", "bytes", "incomplete", "payload"):
            data = deepcopy(raw)
            if field == "binding":
                data["samples_sha256"] = "a" * 64
            elif field == "clock":
                data["incomplete_ns"][sweep.keys.index("c2rpqs/143")] = 10**14
            elif field == "bytes":
                data["body_bytes"][sweep.keys.index(sweep.typed[0])] = True
            elif field == "incomplete":
                data["body_bytes"].pop()
            else:
                data["query"] = "excluded"
            with self.subTest(field=field), self.assertRaises(ValueError):
                phases.validate(data, sweep, phases.binding(run))

    def test_every_slot_and_clock(self):
        result, ledgers = audit.analyze(self.root, self.runs, self.hashes, "meeting")
        location = self.root / "influence/meeting.json"
        if location.exists():
            self.assertEqual(location.read_bytes(), encoded(result))
        for mode, raw in ledgers.items():
            self.assertEqual(digest(raw), result["ledger_tsv_sha256"][mode])
            rows = list(csv.DictReader(io.StringIO(raw.decode()), delimiter="\t"))
            self.assertEqual(len(rows), 2658)
            self.assertEqual([int(r["position"]) for r in rows], list(range(1, 2659)))
            report = result["comparisons"][mode]
            checked = {r["case"] for r in rows if r["gate_jena_match"] == "1" or r["link_hdt_match"] == "1"}
            self.assertEqual(len(checked), report["answers"]["independent"])
            self.assertEqual(len(checked), 22)
            self.assertEqual(report["answers"]["rows_checked"], 87783)
            wire = 0
            for row in rows:
                diff = int(row["candidate_wall_ns"]) - int(row["control_wall_ns"])
                self.assertEqual(diff, sum(int(row["delta_" + field]) for field in audit.COMPONENTS))
                self.assertEqual(int(row["job_without_wall_ns"]), report["job_ns"] - diff)
                if row.get("candidate_minus_observer_ns"):
                    self.assertEqual(int(row["candidate_minus_observer_ns"]) + int(row["observer_minus_base_ns"]),
                                     int(row["delta_typed_ns"]))
                wire += diff
            self.assertEqual(wire + report["residual_ns"], report["job_ns"])
            for label, part in report["strata"].items():
                self.assertEqual(part["wall_gains_ns"] - part["wall_losses_ns"], -part["delta"]["wall_ns"], label)
        h = result["comparisons"]["http"]
        self.assertEqual(h["strata"]["witness"]["delta"]["triggers"], 1)
        self.assertEqual(h["omissions"]["all"]["typed_ns"]["fewest_deleted"], 6)
        self.assertEqual(h["omissions"]["all"]["typed_ns"]["shortest_block"]["slots"], 2224)
        self.assertEqual(h["strata"]["outside_no_reads"]["slots"], 2005)
        if not result["pending"]:
            self.assertEqual(result["cross_interface"]["first_modes"], ["ids", "http"])
            self.assertEqual(result["cross_interface"]["restart_models"]["control"]["extra_http_restarts"], 531)


if __name__ == "__main__":
    unittest.main()
