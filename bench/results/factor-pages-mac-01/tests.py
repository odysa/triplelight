"""Run offline. No worker, graph, Cargo, network or result body is required."""

from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
from statistics import median
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r
import extract
import make
import trial

SEAL = "292e038c622fc610c4e2bd94b271381dedc239b5ca03f9faf4ce3ef4e25f3a19"
p = r.p


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p.proof(SEAL)
        cls.data = r.load(r.HERE / "data")
        cls.pins = json.loads((r.HERE / "pins.json").read_bytes())
        cls.results = r.render(cls.data, cls.pins)

    def test_frozen_protocol(self):
        self.assertEqual(self.pins["historical_kit"], extract.KIT)
        self.assertEqual(list(self.pins["panels"]), list(r.PANELS))
        for name, conf in r.REG["templates"].items():
            self.assertEqual(self.pins["panels"][name]["report"], extract.REPORTS[name])
            big = conf["dataset"] == "trillion"
            spec, queries = make.metadata(make.select(big), big)
            graph = r.REG["datasets"][conf["dataset"]]
            self.assertEqual(spec["triples"], conf["limits"]["expected_triples"])
            self.assertEqual(p.digest(make.encoded(queries)), graph["inputs"]["queries.json"])
            self.assertEqual(p.digest(make.encoded(spec)), graph["inputs"]["spec.json"])
            self.assertEqual(p.sha(trial.ORACLE), conf["oracle"])
            cells = p.roster(queries, conf["scope"], conf["subset"])
            builds = {}
            for role, info in self.pins["builds"].items():
                tree = extract.TREES[role]
                self.assertEqual(tree, info["tree"])
                builds[role] = dict(pin=info["seal"], members={"tree": p.digest((tree + "\n").encode())})
            plan = dict(
                conf,
                version=p.V,
                kit=SEAL,
                builds=builds,
                cases=cells,
                jobs=p.schedule(cells, conf["modes"], conf["blocks"]),
            )
            for field, table in graph.items():
                plan[field] = {k: dict(sha=v) for k, v in table.items()}
            params = name, SEAL, builds["stock"]["pin"], builds["candidate"]["pin"]
            trial.check_plan(plan, *params)
            with self.assertRaisesRegex(ValueError, "build changed"):
                trial.check_plan(plan, name, SEAL, "0" * 64, builds["candidate"]["pin"])
            builds["stock"]["members"]["tree"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "stock tree"):
                trial.check_plan(plan, *params)

    def test_released_tables(self):
        with tempfile.TemporaryDirectory() as root:
            out = Path(root) / "results"
            r.write(out, self.results)
            refs = r.HERE / "results"
            self.assertEqual(
                sorted(p.name for p in out.iterdir()), sorted(p.name for p in refs.iterdir())
            )
            for f in out.iterdir():
                self.assertEqual(f.read_bytes(), (refs / f.name).read_bytes(), f.name)

    def test_report_tables(self):
        lines = (r.HERE / "README.md").read_text(encoding="utf8").splitlines()
        for row in self.results["arms"]:
            if row["panel"] != "stress01" or row["cohort"] != "full":
                continue
            fields = [dict(ids="IDs", owned="Owned", http="HTTP")[row["api"]], row["arm"]]
            for q in ("p50", "p95", "p99"):
                ms = Decimal(row["all_api_" + q + "_ns"]) / 1_000_000
                fields.append(str(ms.quantize(Decimal(".001"), rounding=ROUND_HALF_UP)))
            for k in ("all_api_sequential_qps", "worker_lifetime_qps"):
                fields.append(format(row[k], ".2f" if row[k] < 100 else ".0f"))
            fields.append(format(row["peak_rss_bytes"] / (1 << 20), ".2f"))
            self.assertIn("| " + " | ".join(fields) + " |", lines)
        for label, table, n in (
            ("Small eligible", "small_strata", 84),
            ("Stress matched", "matched", 36),
        ):
            for trial_name, base in (("on", "off"), ("rank", "on"), ("adaptive", "on")):
                fields = [label, trial_name + " / " + base]
                for api in r.APIS:
                    row = next(
                        x
                        for x in self.results[table]
                        if x["trial"] == trial_name
                        and x["control"] == base
                        and x["api"] == api
                        and x["blocks"] == n
                    )
                    ratio = row["api_median_case"]
                    fields.append(
                        format(ratio, ".6f" if ratio < 0.01 else ".3f")
                        + " · "
                        + str(row["api_block_losses"])
                    )
                self.assertIn("| " + " | ".join(fields) + " |", lines)

    def test_failure_boundaries(self):
        rows = self.results["arms"]
        self.assertEqual(len(rows), 75)
        self.assertEqual(sum(z["planned"] for z in rows), 14580)
        self.assertEqual(sum(z["valid"] for z in rows), 13050)
        self.assertEqual(sum(z["diagnostic_memory"] for z in rows), 42)
        self.assertEqual(sum(z["http_503"] for z in self.results["refusals"]), 14)
        for z in rows:
            empty = z["cohort"] == "excluded" or (
                z["cohort"] == "partial" and z["arm"] in ("stock", "off")
            )
            self.assertEqual(z["issued"], 0 if empty else z["planned"])
            self.assertEqual(z["all_api_p50_ns"] == "", empty)
            self.assertEqual(z["worker_lifetime_qps"] == "", empty)
        pairs = self.results["contrasts"]
        self.assertEqual(len(pairs), 840)
        self.assertFalse(any(z["panel"] == "trillion01" or z["case"] == "scatter-in" for z in pairs))
        self.assertEqual(sum(z["panel"] == "stress01" for z in pairs), 180)

    def test_direct_count_and_ratio(self):
        for api in r.APIS:
            clocks = {}
            for slot in self.data["slots"]:
                if slot["case"] == "singletons" and slot["block"] >= 0 and slot["api"] == api:
                    clocks[slot["arm"], slot["block"]] = sum(map(int, slot["api_ns"].split("|")))
            ratios = [clocks["adaptive", b] / clocks["on", b] for b in range(6)]
            row = next(
                z
                for z in self.results["contrasts"]
                if z["control"] == "on"
                and z["trial"] == "adaptive"
                and z["api"] == api
                and z["case"] == "singletons"
            )
            self.assertEqual(row["api_median"], median(ratios))
            self.assertEqual(row["api_p99"], max(ratios))
            self.assertEqual(row["api_losses"], 0)

    def reject(self, source, match, updates, reason):
        rows = self.data[source].copy()
        i = next(i for i, row in enumerate(rows) if all(row[k] == v for k, v in match.items()))
        panel = rows[i]["panel"]
        rows[i] = dict(rows[i], **updates)
        with self.assertRaisesRegex(ValueError, reason):
            r.evaluate(panel, dict(self.data, **{source: rows}), self.pins["panels"][panel])

    def test_reject_corruption(self):
        self.reject("slots", dict(slot=0), dict(api_ns="0"), "clock")
        self.reject("slots", dict(slot=1), dict(position=2), "slot identity")
        self.reject("slots", dict(status="unissued"), dict(rss=0), "blocked")
        self.reject("slots", dict(http_error=503), dict(http_error=200), "worker outcome")
        self.reject("cases", dict(oracle="bag"), dict(bag_sha="0" * 64), "bag disagreement")
        self.reject("cases", dict(oracle="exact"), dict(order_sha="0" * 64), "sequence disagreement")
        self.reject("diagnostics", dict(arm="adaptive", active=1), dict(active=0), "activation")
        self.reject("diagnostics", dict(arm="on", active=1), dict(page_rank_reads=1), "rank work")
        self.reject("diagnostics", dict(case="scatter-in"), dict(cohort="partial"), "unbalanced")
        self.reject("witnesses", dict(family="large"), dict(ranks=133), "joint rank")


if __name__ == "__main__":
    unittest.main()
