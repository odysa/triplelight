"""Bind the local WDBench attempts to the independent graph and answers."""
from collections import Counter
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from open_check import IDS, WD, digest
from probe import audit

DATA = HERE.parents[3] / "results/crj-open"


class OpenEvidence(unittest.TestCase):
    def test_original_and_expanded_hdt_receipts(self):
        ref = json.loads((DATA / "work-700k.json").read_bytes())
        self.assertEqual(set(ref["answers"]), set(IDS))
        sources = (WD / "jena/HdtVariant.java", HERE / "HdtOpen.java", HERE / "open_check.py")
        self.assertEqual(ref["sources"], {p.name: digest(p.read_bytes()) for p in sources})
        # Earlier runs lack counters and only the wide one materialized paths/155.
        for tag, cap in (("independent", 100_000), ("independent-700k", 700_000)):
            base = json.loads((DATA / (tag + ".json")).read_bytes())
            for key in ("query_sha256", "graph_variant", "mapping_sha256", "hdt_sha256",
                        "source_sha256", "source_commit", "expected_triples", "index_sha256"):
                self.assertEqual(base[key], ref[key])
            for name, expected in ref["answers"].items():
                answer = {k: v for k, v in expected.items() if k != "work"}
                if answer["rows"] > cap:
                    answer.pop("bag", None)
                self.assertEqual(base["answers"][name], answer)

    def test_review_every_complete_binding_and_work_counter(self):
        ref = json.loads((DATA / "work-700k.json").read_bytes())
        common = {}
        for mode in ("ids", "http"):
            oversized = "oversized_rows" if mode == "ids" else "oversized_bytes"
            cohorts = {"": dict(memory_limit=26, ok=14, unsupported_bnode=4, **{oversized: 4}),
                       "lazy": dict(memory_limit=14, ok=40),
                       "orbit": dict(ok=55, unsupported_bnode=1)}
            if mode == "ids":
                cohorts["compact"] = dict(ok=36)
            for phase, expected in cohorts.items():
                outcomes = Counter()
                for path in sorted((DATA / phase / mode).glob("*.jsonl")):
                    with path.open() as stream:
                        info = json.loads(next(stream))
                    self.assertEqual(info["mode"], mode)
                    if phase == "orbit":
                        token = ("binary", mode)
                        self.assertEqual(common.setdefault(token, info["binary_sha256"]), info["binary_sha256"])
                        if path.stem in ("expanded", "bnodes"):
                            self.assertEqual(info["arms"], ["orbit"])
                            self.assertEqual(info["forms"], ["select"])
                        else:
                            self.assertEqual(info["arms"], ["compact", "chain", "cover", "recover", "reciprocal", "orbit"])
                            self.assertEqual(info["forms"], ["count"])
                            self.assertEqual(info["query_sha256"], ref["query_sha256"])
                            self.assertEqual(path.stem, str(info["memory_mib"]) + "m")
                    self.assertEqual(info["source_hdt_sha256"], ref["hdt_sha256"])
                    for key in ("graph_variant", "mapping_sha256", "source_sha256",
                                "source_commit", "expected_triples"):
                        self.assertEqual(info[key], ref[key])
                    for key in ("store_sha256", "cache_mib", "threads"):
                        self.assertEqual(common.setdefault(key, info[key]), info[key])
                    original = "independent-700k" if path.stem == "expanded" else "independent"
                    source = "work-700k" if phase else original
                    self.assertEqual(info["reference_sha256"], digest((DATA / (source + ".json")).read_bytes()))
                    for name, value in info["query_sha256"].items():
                        self.assertEqual(value, ref["query_sha256"][name])
                    for row in audit(path, ref):
                        name = row["id"]
                        query = row["query_sha256"]
                        if row["form"] == "select":
                            self.assertEqual(query, ref["query_sha256"][name])
                        else:
                            self.assertEqual(row["form"], "count")
                            self.assertEqual(common.setdefault(("count", name), query), query)
                            self.assertNotEqual(query, ref["query_sha256"][name])
                        outcomes[row["status"]] += 1
                self.assertEqual(outcomes, expected)
