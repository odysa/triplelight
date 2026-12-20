"""Check public receipts without requiring a local copy of WDBench."""
from collections import Counter
import json
import unittest

from closure_check import HERE, WD, digest
from run import TRIPLES, graph, unique_object


def receipt(name):
    return HERE.parents[2] / "results" / "crj-closed" / f"oversize-{name}.json"


def read(name):
    return json.loads(receipt(name).read_bytes(), object_pairs_hook=unique_object)


class PathCounts(unittest.TestCase):
    def test_same_inputs_and_counters(self):
        hdt, disk = read("hdt"), read("rust")
        for field in ("source_commit", "source_sha256", "query_sha256", "dataset",
                      "graph_variant", "mapping_sha256"):
            self.assertEqual(hdt[field], disk[field], field)
        for field, value in graph(False).items():
            self.assertEqual(disk[field], value, field)
        self.assertEqual(hdt["hdt_sha256"], disk["source_hdt_sha256"])
        self.assertEqual(disk["reference_sha256"], digest(receipt("hdt").read_bytes()))
        for path in (WD / "jena/HdtVariant.java", HERE / "HdtPathCounts.java"):
            self.assertEqual(hdt["sources"][path.name], digest(path.read_bytes()))
        self.assertEqual(disk["source_sha256_counter"], digest((WD / "examples/path_counts.rs").read_bytes()))
        self.assertEqual(disk["counts"]["triples"], TRIPLES)
        self.assertEqual(hdt["expected_triples"], TRIPLES)
        for name in ("subjects", "objects", "shared", "domain", "nonidentity", "joint_subjects",
                     "direct_bound", "fan_total"):
            self.assertEqual(hdt["counts"][name], disk["counts"][name], name)
        self.assertTrue(disk["agrees"])
        self.assertEqual(disk["mismatch"], [])

    def test_results_exceed_caps_and_attempts_remain_failures(self):
        controls = read("controls")
        run = controls["manifest"]
        disk = read("rust")
        self.assertEqual(run["query_sha256"], disk["query_sha256"])
        self.assertEqual(run["store"], disk["store_manifest_sha256"])
        self.assertEqual(run["graph"], disk["graph_variant"])
        c = disk["counts"]
        self.assertEqual(c["subjects"] + c["objects"] - c["shared"], c["domain"])
        self.assertLessEqual(c["direct_bound"], c["fan_total"])
        self.assertGreater(min(c["domain"], c["direct_bound"]), run["max_rows"])
        want = {"paths/152": c["domain"] + c["nonidentity"], "c2rpqs/304": c["fan_total"]}
        for checker in (disk, read("hdt")):
            self.assertEqual(checker["rows"], want)
        self.assertEqual(Counter((r["arm"], r["id"]) for r in controls["attempts"]),
                         Counter((arm, key) for arm in ("baseline", "disabled") for key in want))
        for row in controls["attempts"]:
            self.assertEqual(row["status"], "memory_limit")
            self.assertEqual(row["query_sha256"], disk["query_sha256"][row["id"]])
        self.assertEqual([entry["status"] for entry in controls["checker_attempts"]],
                         ["no_cardinality", "heap_exhausted", "ok", "failure"])
