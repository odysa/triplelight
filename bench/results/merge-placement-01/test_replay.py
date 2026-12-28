"""Offline controls exercise the content checks independently of the outer digests."""
from copy import deepcopy
from itertools import combinations_with_replacement
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r
from geometry import early, fixture, forecast


class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        receipt = r.parse(r.committed(r.HERE / "receipt.json", r.RECEIPT))
        cls.reg, cls.plan, cls.oracle = r.sources(receipt)
        cls.predicted = r.answers(cls.oracle)
        cls.gate = r.parse(r.committed(r.HERE / "qualification.json", receipt["qualification"]))
        body = r.committed(r.HERE / "timed.jsonl", receipt["timed"])
        cls.rows = [r.parse(line) for line in body.splitlines(keepends=True)]

    def test_encoding(self):
        for malformed in (b'{"x":0,"x":1}\n', b'{"x": 1}\n', b'{}\n\n', b'{}'):
            with self.assertRaises(ValueError):
                r.parse(malformed)

    def test_qualification(self):
        r.qualification(self.gate, self.reg, self.plan, self.predicted)
        for fault in ("explain", "bag", "reference", "missing"):
            gate = deepcopy(self.gate)
            if fault == "explain":
                gate["explain"][-1]["got"] = []
            elif fault == "bag":
                gate["sessions"][1]["proofs"][2]["bag_sha256"] = "0" * 64
            elif fault == "reference":
                gate["references"][1]["sha256"] = gate["references"][0]["sha256"]
            else:
                gate["sessions"].pop()
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                r.qualification(gate, self.reg, self.plan, self.predicted)

    def test_changed_call_or_proof(self):
        for fault in ("wrong_pair", "digest", "slot", "query", "body_size", "status", "row_type"):
            rows = [deepcopy(self.rows[0]), *self.rows[1:]]
            call = rows[0]["report"]["calls"][0]
            proof = rows[0]["proofs"][0]
            if fault == "wrong_pair":
                rows[0]["proofs"][0] = rows[0]["proofs"][1]
            elif fault == "digest":
                proof["sha256"] = call["sha256"] = "0" * 64
            elif fault == "slot":
                call["slot_file_ok"] = False
            elif fault == "query":
                call["query_sha256"] = call["input_sha256"]
            elif fault == "body_size":
                call["bytes"] += 1
            elif fault == "status":
                rows[0]["report"]["process_ok"] = False
            else:
                proof["rows"] = 40960.0
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                r.observations(rows, self.plan, self.predicted)

    def test_registered_merger_withholds_analysis(self):
        clean = r.observations(self.rows, self.plan, self.predicted)
        for fault in ("duplicate", "missing", "clock", "switch", "cpu", "timeout", "wrong_arm"):
            rows = [deepcopy(clean[0]), *clean[1:]]
            worker = rows[0]["report"]
            if fault == "duplicate":
                rows[1] = rows[0]
            elif fault == "missing":
                rows.pop()
            elif fault == "clock":
                worker["calls"][0]["wall_ns"] = 1
            elif fault == "switch":
                worker["controls"] = {"TL_MERGE_SIP": "fence"}
            elif fault == "cpu":
                worker["cpu_us"] += 3
            elif fault == "wrong_arm":
                worker["mode"] = "http"
            else:
                worker["calls"][0]["status"] = "timeout"
            grade = r.pso_merge.merge(self.plan, rows, self.oracle)
            with self.subTest(fault=fault):
                self.assertFalse(grade["gate"]["passed"])
                self.assertIsNone(grade["analysis"])

    def test_mirror_products(self):
        from fractions import Fraction
        ratios = list(map(Fraction, (4, 4, 16, 4, 1, 4)))
        stats = r.tables.mirror(ratios)
        self.assertEqual((stats["mirror_0_4"], stats["mirror_1_3"], stats["mirror_2_5"]), (2, 4, 8))
        self.assertAlmostEqual(stats["ratio"], 4)
        self.assertAlmostEqual(stats["omit_max"], 32 ** .5)

    def test_equal_fences_and_half_coverage(self):
        self.assertEqual(forecast([10, 10, 20, 30], [10])["selected"], 3)
        self.assertTrue(forecast([10, 20, 30, 40], [5, 35])["accepted"])
        self.assertFalse(forecast([10, 20, 30, 40], [5, 25, 35])["accepted"])
        self.assertFalse(forecast(list(range(4097)), [0, 4096])["accepted"])
        u = list(range(100, 1601, 100))
        a = forecast(u, [1, 2, 3, 4, 5, 6, 7, 8, 9, 1599])
        b = forecast(u, [1, 101, 201, 301, 401, 501, 601, 701, 801, 1599])
        self.assertEqual((a["selected"], b["selected"]), (2, 10))

    def test_early_decline(self):
        values = [v for n in range(1, 6) for v in combinations_with_replacement(range(1, 5), n)]
        for u in values:
            for k in values:
                truth = forecast(u, k)
                accepted, _, marked = early(u, k)
                self.assertEqual(accepted, truth["accepted"])
                if accepted:
                    self.assertEqual(marked, truth["selected"])
        for layout in r.fixture.LAYOUTS:
            for phase in r.fixture.PHASES:
                degree, placement = layout.split("_")
                result = early(*fixture(degree, placement, phase))
                self.assertEqual(result, {"alternate": (False, 4096, 301),
                                          "partial": (True, 8192, 253),
                                          "cluster": (True, 8192, 203)}[placement])


if __name__ == "__main__":
    unittest.main()
