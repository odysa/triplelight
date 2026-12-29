"""In-memory mutations only. No private inputs or live processes."""

from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify as v
from verify import e, p
import summary


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models, cls.plan = e.verify_inputs()
        cls.data = e.load("run03")
        cls.ans = v.Answers(cls.models)
        cls.smoke, cls.diagnostic, cls.timed = cls.data["phases"]
        cls.owned = next(x for x in cls.timed["workers"] if "open" in x)
        cls.http = next(x for x in cls.timed["workers"] if "ready" in x)
        cls.pilot = e.load("run02")["phases"][0]["workers"][1]

    def test_answers(self):
        counts = Counter()
        self.ans.check_worker(self.owned, counts)
        self.ans.check_worker(self.http, counts)
        self.assertEqual(counts, Counter(match=44, gates=4, arq_exact=44))

    def test_owned_single_tick(self):
        changed = deepcopy(self.owned)
        changed["receipt"]["rows"][-1]["native_ns"] += 1
        with self.assertRaisesRegex(ValueError, "owned timing"):
            self.ans.check_worker(changed, Counter())

    def test_http_shift(self):
        changed = deepcopy(self.http)
        changed["frames"][1]["end"] += 1
        with self.assertRaisesRegex(ValueError, "HTTP frame seal"):
            self.ans.check_worker(changed, Counter())

    def test_missing_pass(self):
        changed = deepcopy(self.owned)
        del changed["receipt"]["rows"][12:]
        with self.assertRaises(ValueError):
            self.ans.check_worker(changed, Counter())

    def test_missing_trace(self):
        entry = deepcopy(next(x for x in self.smoke["workers"] if x["receipt"]["job"]["arm"] == "A"))
        active = next(row for row in entry["receipt"]["rows"] if row.get("trace"))
        active["trace"] = None
        with self.assertRaises(ValueError):
            self.ans.check_worker(entry, Counter())

    def test_failed_graph_is_quarantined(self):
        self.assertEqual(self.ans.rejected("02", self.pilot), 56)
        bad = self.ans.fetch(self.pilot["frames"][0]["sha256"])
        model = self.models["small"]
        with self.assertRaisesRegex(ValueError, "blank count"):
            p.graph_check(model["graph"], bad)
        good = self.ans.fetch(self.smoke["workers"][1]["frames"][0]["sha256"])
        with self.assertRaisesRegex(ValueError, "now passes"):
            v.graph_failure(model, good)

    def test_changed_semantics(self):
        entry = deepcopy(self.owned)
        rows = entry["receipt"]["rows"]
        rows[1]["sha256"] = rows[0]["sha256"]
        with self.assertRaises(ValueError):
            self.ans.check_worker(entry, Counter())

    def test_sham_and_loader(self):
        stores, _ = e.setup("03", self.data, self.models)
        entry = deepcopy(next(x for x in self.timed["workers"] if x["receipt"]["job"]["arm"] == "U"))
        job = entry["receipt"]["job"]
        entry["launch"]["env"]["TL_PATH_UNION"] = "adaptive"
        with self.assertRaisesRegex(ValueError, "launch controls"):
            e.worker_start(entry, job, "timed", stores, 0)
        cmd = deepcopy(self.data["setup"])
        next(x for x in cmd if x["argv"][1] == "load")["stdin_sha"] = None
        with self.assertRaisesRegex(ValueError, "launch controls"):
            e.setup("03", dict(self.data, setup=cmd), self.models)

    def test_tails_and_contrasts(self):
        self.assertEqual(summary.q(list(range(1, 133))), [66, 126, 131])
        _, obs = summary.observed(self.timed)
        key = ("small", "http", "repeat")
        _, _, cell = summary.cell(obs[key])
        report = e.load("reference")["stages"]["/".join(key)]
        summary.compare(cell, report)
        report["comparison"]["SU"]["blocks"][0] += 0.1
        with self.assertRaisesRegex(ValueError, "producer estimate"):
            summary.compare(cell, report)
        self.assertLess(cell["comparison"]["UA"]["labels"]["blank_mixed"]["block_gm"], 1)

    def test_svg_integrity(self):
        for name in ("throughput", "increment"):
            graphic = ElementTree.fromstring((e.HERE / (name + ".svg")).read_bytes())
            allowed = {"svg", "title", "desc", "g", "rect", "circle", "text"}
            self.assertTrue(all(node.tag.split("}")[-1] in allowed for node in graphic.iter()))
            self.assertIn("Embedded Rust", "".join(graphic.itertext()))
            self.assertIn("HTTP", "".join(graphic.itertext()))


if __name__ == "__main__":
    unittest.main()
