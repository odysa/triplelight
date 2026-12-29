"""Small source and exactness tests. No snapshot or executable required."""

from collections import Counter
from itertools import permutations
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "synthetic")]
import changes
import fixtures
import reference
import verify


class Source(unittest.TestCase):
    def test_lineage(self):
        meta = verify.packet()
        stock, changed, outputs = verify.reconstruct(meta)
        self.assertEqual((len(stock), len(changed)), (632, 11))
        self.assertEqual(len(outputs["gram.patch"]), 87588)
        self.assertEqual(meta["cutoffs"], {"E": 0, "T": 64, "H": 16})
        self.assertCountEqual(meta["schedule"], ["".join(row) for row in permutations("EHT")])

    def test_bad_diff_and_inventory(self):
        meta = verify.packet()
        for key in ("trace_delta", "exact_patch", "measured_patch", "stock", "combined"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify.reconstruct(meta | {key: "0" * 64})
        archive = (HERE / "lineage.xz").read_bytes()
        with self.assertRaises(ValueError):
            changes.expand(archive + archive)
        first = changes.expand(archive).split(b"\0")[0]
        for old, new in [(b"100644", b"100755"), (b"@@ -0,0", b"@@ -1,0"),
                         (b"a/examples", b"a/../examples"), (b"000000000..", b"000000001..")]:
            self.assertIn(old, first)
            with self.subTest(old=old), self.assertRaises(ValueError):
                changes.apply({}, first.replace(old, new, 1))
        with self.assertRaises(ValueError):
            verify.index(("0" * 64 + "  ../escape\n").encode())

    def test_no_overwrite(self):
        with TemporaryDirectory() as root:
            dst = Path(root) / "capture"
            verify.export(dst, {"gram.patch": b"a"})
            with self.assertRaises(FileExistsError):
                verify.export(dst, {"gram.patch": b"b"})
            self.assertEqual((dst / "gram.patch").read_bytes(), b"a")


class Model(unittest.TestCase):
    def test_exhaustive(self):
        result = reference.small()
        self.assertEqual((result["cases"], result["answers"]), (1280, 20480))

    def test_exact_boundaries(self):
        # Repeated predicates increase degree without increasing directional support.
        widths = [16, 17, 64, 65]
        raw = []
        for width in widths:
            for j in range(width):
                raw.append((f"urn:root:{width}", f"urn:p:{j}", f"urn:leaf:{width}:{j}"))
            raw.append((f"urn:root:{width}", "urn:p:0", f"urn:extra:{width}"))
        raw.extend([raw[0], ("urn:loop", "urn:loop", "urn:loop")])
        labels = ("urn:p:0", "urn:p:16", "urn:p:64", "urn:loop", "urn:root:16", "urn:missing")
        graph = fixtures.Graph(tuple(raw), labels, ())
        arcs = [(s, ("out", p)) for s, p, o in graph.rows] + [(o, ("in", p)) for s, p, o in graph.rows]
        direct = Counter((a, b) for x, a in arcs for y, b in arcs if x == y)
        for cutoff, deferred in ((0, 0), (16, 3), (64, 1)):
            build, answers, _ = reference.expected(graph, cutoff, 1600, bytes(32))
            self.assertEqual(build["deferred_pivots"], deferred)
            self.assertEqual(build["deferred_pairs"], sum(
                n * (n - 1) // 2 for n in widths if 0 < cutoff < n))
            self.assertEqual([a["lower"] for a in answers], [direct[p] for p in graph.pairs])
            self.assertTrue(all(a["lower"] == a["upper"] for a in answers))

    def test_gate(self):
        graph = fixtures.corners(False)
        manifest = b"test"
        raw = reference.sha256(manifest).digest()
        build, answers, body = reference.expected(graph, 1, 16, raw)
        build.update(core_bytes=1024, matrix_bytes=16)
        reference.gate(graph, manifest, build, answers, body)
        for b, a, data in [(build, answers, body[:-1]), (build | {"complete": 1}, answers, body),
                           (build | {"threshold": True}, answers, body),
                           (build, [answers[0] | {"row": True}, *answers[1:]], body),
                           (build | {"threshold": 64}, answers, body), (build, answers[1:], body)]:
            with self.assertRaises(ValueError):
                reference.gate(graph, manifest, b, a, data)


if __name__ == "__main__":
    unittest.main()
