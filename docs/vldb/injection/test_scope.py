"""Offline validation of accepted bags, earlier mismatches and the immutable W3C control pin."""
import unittest

from . import mutations, nested, scope_probe
from ..cardinality.capture import canonical
from ..cardinality.volume_packet import typed
from ..rescore import RESULTS
from audit_pack import parse
from prepare import digest

ROOT = RESULTS / "wd-injection-bounds"


def read(name):
    return parse((ROOT / f"scope/{name}.json").read_bytes())


class Scope(unittest.TestCase):
    def test_mutations(self):
        data = read("mutations")
        peers = {"arq": {"term-lexical", "predicate-only"}, "native": {"nested-conflict", "two-omissions"}}
        records = data["cases"]
        self.assertEqual(len(records), 18)
        for key, graph, a, b, x, y in mutations.examples():
            row = records[key]
            self.assertEqual([list(t) for t in graph], row["graph"])
            self.assertEqual([a, b], row["queries"])
            self.assertEqual([x, y], row["expected"])
            self.assertEqual(x > y, key != "plain-projection")
            for name, differences in peers.items():
                self.assertEqual([r["status"] for r in row[name]], ["ok", "ok"])
                self.assertEqual([r["typed"][0] for r in row[name]] == [x, y], key not in differences)

    def test_w3c(self):
        self.assertEqual(digest((ROOT / "w3c.sha").read_bytes()), nested.PIN)
        for name in ("arq", "native-main", "native-fixed"):
            data = read(name)
            self.assertEqual(data["suite"], nested.PIN)
            self.assertEqual(data["cases"]["nested-opt-1"]["expected"][0], 1)
            self.assertEqual(data["cases"]["nested-opt-2"]["expected"][0], 2)

    def test_hand_answers(self):
        anchor = read("arq")
        for _, graph, _, probes in scope_probe.packets(None):
            for label, text, cols, rows in scope_probe.companions(probes):
                receipt = anchor["cases"][label]
                self.assertEqual(receipt["graph_sha256"], digest(graph))
                self.assertEqual(receipt["query"], text)
                self.assertEqual(receipt["query_sha256"], digest(text.encode()))
                desired = dict(head=dict(vars=cols), results=dict(bindings=rows))
                self.assertEqual(receipt["answers"], desired)
                self.assertEqual(receipt["expected"], typed(canonical(desired), False))
        self.assertEqual(anchor["outcomes"], {"match": 47})

    def test_differential(self):
        before, after = read("native-main"), read("native-fixed")
        peer = read("arq")["cases"]
        self.assertEqual(before["outcomes"], {"different": 17, "match": 30})
        self.assertEqual(after["outcomes"], {"match": 47})
        self.assertEqual(len(peer), 47)
        for key, record in peer.items():
            for sample in (before["cases"][key], after["cases"][key]):
                self.assertEqual(sample["expected"], record["actual"])
                self.assertEqual(sample["query_sha256"], record["query_sha256"])
                self.assertEqual(sample["graph_sha256"], record["graph_sha256"])
                self.assertEqual(sample["status"] == "match", sample["actual"] == record["expected"])
                if "observed" in sample:
                    self.assertEqual(typed(canonical(sample["observed"]), False), sample["actual"])
            self.assertEqual(after["cases"][key]["actual"], record["expected"])

    def test_disk(self):
        for name, count in (("nested-historical", 8), ("disk-historical", 47), ("fixed-embedded", 47)):
            corrected = name == "fixed-embedded"
            expected = read("native-fixed" if corrected else "native-main")["cases"]
            modes = ["ids", "owned"] if corrected else ["http", "ids", "owned"]
            packet = read(name)
            cases = {k: v for group in packet["trials"].values() for k, v in group["cases"].items()}
            self.assertEqual(len(cases), count)
            for key, row in cases.items():
                control = expected[key]
                self.assertEqual(row["query"], control["query_sha256"])
                self.assertEqual(row["expected"], control["expected"])
                self.assertEqual(sorted(row["outcomes"]), modes)
                for item in row["outcomes"].values():
                    self.assertEqual(item["status"], control["status"])
                    self.assertEqual(item["observed"], control["actual"])

    def test_interrupted(self):
        failed = read("startup")
        self.assertEqual(failed["binaries"], read("fixed-embedded")["binaries"])
        self.assertEqual(failed["credited"], 0)
        self.assertEqual(digest(failed["stderr"].encode()), failed["stderr_sha256"])
        self.assertIn("--features server", failed["stderr"])
