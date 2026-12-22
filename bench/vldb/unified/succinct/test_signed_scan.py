"""Preregistered packet, query limits, case ordering and meter guards."""
import csv
from io import BytesIO
import json
from operator import itemgetter
import unittest

from evidence import RESULTS
from fork_scan_panel import fingerprints
from signed_packet import ROW, TOP, canonical, specs, transpose
from signed_scan import ARMS, FIELDS, controls, eligible, prove, schedule


class SignedTest(unittest.TestCase):
    def test_partition_matches_independent_tuple_sorts(self):
        rows = sorted({(s, p, (s*k) % 71) for s in (*range(61), TOP)
                       for p in (0,1,17,TOP) for k in (1,2,3)})
        fixed = [r for r in rows if r[1] == TOP]
        scopes = [(0,None,len(rows)), (2,None,len(rows)), (2,TOP,len(fixed)), (2,2,0)]
        raw = b"".join(ROW.pack(*r) for r in rows)
        packet = transpose(canonical(BytesIO(raw)), scopes)
        for case in packet:
            key = case["fixed"]
            material = rows if key is None else [r for r in rows if r[1] == key]
            if case["order"] == 2:
                material = sorted(material, key=itemgetter(1,0,2))
            material = material[:case["limit"]]
            self.assertEqual(fingerprints(material), (case["rows"], case["fold"], case["sha256"]))
            self.assertEqual(len({t[:2] for t in material}), case["groups"])
            self.assertEqual(len({t[1] for t in material}), case["predicates"])
        with self.assertRaises(ValueError):
            transpose(canonical(BytesIO(raw[:-1])), scopes)
        with self.assertRaises(ValueError):
            transpose([rows[0], *rows], scopes)
        with self.assertRaises(ValueError):
            transpose(reversed(rows), scopes)

    def test_every_bulk_route_is_implemented_and_unaccelerated_calls_are_bounded(self):
        arms = list(ARMS)
        jobs = list(schedule())
        self.assertEqual(len(jobs), 3*len(arms))
        self.assertEqual(sum(len(job["args"]) for job in jobs), 780)
        self.assertEqual([job["arm"] for job in jobs], arms + arms + arms[::-1])
        for arm in arms:
            proof, first, second = [j for j in jobs if j["arm"] == arm]
            self.assertEqual(proof["args"], first["args"])
            self.assertEqual(proof["args"], second["args"][::-1])
            self.assertEqual(proof["flags"], controls(arm))
            for case in specs():
                if not eligible(arm, case):
                    continue
                if arm.endswith("-bulk"):
                    self.assertIsNone(case["fixed"])
                if arm == "hierarchy-window":
                    self.assertIsNotNone(case["fixed"])
                if arm.endswith("-scalar") or arm in ("moved-eager","moved-frontier","moved-ordinary"):
                    self.assertLessEqual(case["rows"], 16_384)
                    self.assertTrue(case["limit"] or not case["rows"])

    def test_prior_structural_receipts_obey_the_same_proof_and_timing_rules(self):
        directory = RESULTS/"credit-a69"
        methods = {"off":"moved-staged", "cached":"moved-cached",
                   "prepaid":"moved-prepaid", "refund":"moved-refund"}
        for graph in ("ontology", "citations", "pure", "holes", "shared", "burst"):
            expected = json.loads((directory/f"{graph}.json").read_text())["oracle"]
            with (directory/f"{graph}.csv").open() as fp:
                ledger = list(csv.DictReader(fp))
            proofs = {}
            packet = {}
            for mode, arm in methods.items():
                labels = []
                for raw_row in ledger:
                    if raw_row["window"] != mode:
                        continue
                    raw = dict(raw_row, ns="1")
                    row = {k: (v if k == "sha256" else int(v)) for k,v in raw.items() if k != "window"}
                    i = row["slot"]
                    spec, n, fold, stamp, groups, predicates = expected[i]
                    packet.setdefault(i, dict(spec=spec, rows=n, fold=fold, sha256=stamp,
                                              groups=groups, order=row["order"], predicates=predicates,
                                              repeated=row["started"], limit=1 if "/" in spec else None))
                    labels.append([row[k] for k in FIELDS])
                job = dict(mode="proof", cycle=0, args=[q[0] for q in expected], arm=arm)
                # Placeholder timing metadata tests parser logic only.
                entry = dict(rows=labels, timeout=False, stderr="", exit=0, rss=1, cpu_ns=1, wall_ns=1)
                prove(job, entry, packet, proofs)
                job.update(mode="timed", cycle=1)
                for row in labels:
                    row[FIELDS.index("sha256")] = ""
                prove(job, entry, packet, proofs)
                labels[0][FIELDS.index("read_bytes")] += 1
                with self.assertRaises(ValueError):
                    prove(job, entry, packet, proofs)


if __name__ == "__main__":
    unittest.main()
