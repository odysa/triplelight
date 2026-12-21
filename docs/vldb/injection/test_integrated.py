"""Cross-release replay of the frozen scope and compatibility panels."""
from collections import Counter
import unittest

from . import nested
from .matrix_archive import controls, load, results
from .test_scope import ROOT, read
from ..cardinality.volume_probe import LIMITS
from prepare import digest

EARLY = "4f8e296d3c7aba9f972e68018217c4f593dc7f16"
REVISED = "5fb726bc8dbf9309d6bd26a6edef24455a36da2e"
STRUCTURAL = "21b20ce9b388f4c7cdcbf27126a7e0c0274c3597"


class Integration(unittest.TestCase):
    def verify_release(self, stem, revision, modes):
        directory = ROOT / "integrated"
        packet = load(directory / f"{stem}-scope.json")
        grid = load(directory / f"{stem}-matrix.json")
        self.assertEqual(packet["suite"], nested.PIN)
        self.assertEqual(packet["limits"], LIMITS)
        self.assertEqual(packet["revision"], revision)
        self.assertEqual(packet["binaries"]["revision"], digest((revision + "\n").encode()))
        self.assertEqual(grid["controls"], {name: packet[name] for name in ("revision", "binaries", "limits")})
        reference = read("arq")["cases"]
        labels = []
        for group in packet["trials"].values():
            for name, record in group["cases"].items():
                labels.append(name)
                self.assertEqual(group["dataset"], reference[name]["graph_sha256"])
                self.assertEqual(record["query"], reference[name]["query_sha256"])
                self.assertEqual(record["expected"], reference[name]["expected"])
                self.assertEqual(record["expected"], reference[name]["actual"])
                self.assertEqual(set(record["outcomes"]), modes)
                for item in record["outcomes"].values():
                    self.assertEqual(item, {"status": "match", "observed": record["expected"]})
        self.assertEqual(sorted(labels), sorted(reference))
        self.assertEqual(len(labels), 47)
        self.assertEqual(set(grid["modes"]), modes)
        for _, rows in results(grid, controls()):
            self.assertEqual(Counter(r[0] for r in rows.values()), {"match": 1092})

    def test_revised_embedded(self):
        self.verify_release("embedded", REVISED, {"ids", "owned"})
        previous = read("fixed-embedded")
        current = load(ROOT / "integrated/embedded-scope.json")
        self.assertEqual(previous["revision"], EARLY)
        self.assertNotEqual(previous["binaries"], current["binaries"])
        self.assertEqual(previous["trials"], current["trials"])
        before = load(ROOT / "matrix/fixed-embedded.json")
        after = load(ROOT / "integrated/embedded-matrix.json")
        self.assertEqual(before["modes"], after["modes"])

    def test_full_release(self):
        self.verify_release("full", STRUCTURAL, {"http", "ids", "owned"})

    def test_volatile_release(self):
        self.verify_release("volatile", "474dde0c41a6da0a47fcd615e8b4559ccaf54444", {"http", "ids", "owned"})
        for panel, field in (("matrix", "modes"), ("scope", "trials")):
            base = load(ROOT / f"integrated/full-{panel}.json")
            current = load(ROOT / f"integrated/volatile-{panel}.json")
            self.assertEqual(current[field], base[field])
