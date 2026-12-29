"""Tiny integer and corruption checks for the two portable artifact readers."""

from contextlib import redirect_stdout, redirect_stderr
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path
from struct import pack, unpack_from, pack_into
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check as c
from fixtures import Toy, save, uleb, KEY, SEED


class FoldTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.graph = [(s, 2**61 + p, o) for s, p, o in (
            (0, 1, 0), (0, 1, 1), (0, 1, 2), (1, 2, 3), (2, 3, 3), (3, 4, 3), (4, 5, 2), (4, 6, 0))]
        self.toy = Toy(self.graph)

    def exercise(self, toy, cutoffs, bits=6):
        fold = c.moment(save(self.root, "moment", toy.moments(bits)), bits, KEY)
        self.assertEqual(fold.supports, [sum(k in r for r in toy.rows) for k in range(toy.width)])
        self.assertEqual(fold.squares, [sum(r[k]**2 for r in toy.rows) for k in range(toy.width)])
        for threshold in cutoffs:
            args = threshold, 16, *save(self.root, "arm", toy.gram(threshold))
            _, checks = c.gram(args, fold)
            self.assertEqual(checks, toy.projections())
        return fold

    def test_exhaustive_binary_graphs(self):
        universe = list(product((0, 1), repeat=3))
        for mask in range(256):
            g = Toy([t for i, t in enumerate(universe) if mask & (1 << i)])
            self.exercise(g, (0, 1, 2, 4))

    def test_more_than_one_tile_and_stream_chunk(self):
        # 260 slots, 33,670 strict values and a multi-byte gap across a 64 KiB boundary.
        self.exercise(Toy([(1, k, 1) for k in range(130)]), (0, 64))
        self.exercise(Toy([(i, 1, i) for i in range(1025)]), (1,))
        for bits in range(7):
            self.exercise(self.toy, (0, 1, 2, 4, 64), bits)

    def test_wide_counts(self):
        # An abstract one-to-all star with more triples than a u32 can count.
        n = (1 << 32) + 1
        header = KEY + pack("<Q", n)
        labels = pack("<QQ", 73, n)
        base = dict(complete=True, triples=n, tracked=[[73, n]], pivots=n+1, examined_predicates=1,
                    peak_touched_features=1, scanned_spo=n, scanned_osp=n)
        body = b"TLPIVOT1" + header + pack("<HBH", 1, 0, 1) + labels + pack("<QQQI", 1, n, 0, 2)
        body += pack("<IQQQ", 0, 1, n, n) + (n*n).to_bytes(16, "little")
        body += pack("<IQQQ", 5, n, n, 1) + n.to_bytes(16, "little")
        meta = dict(base, kind="summary", cap=1, bits=0, cells=[1, n, 0], other=0, matrix_bytes=576)
        fold = c.moment(save(self.root, "m", (body, meta)), bits=0)
        matrix = b"TLGRAM01" + header + pack("<HHHQ", 0, 1, 1, 0) + labels
        matrix += uleb(n*n) + b"\0" + uleb(n) + b"\0\0"
        info = dict(base, kind="gram", core_mib=1, core_bytes=248, threshold=0, diagonal_products=n+1,
                    deferred_pivots=0, deferred_features=0, deferred_pairs=0, explicit_pairs=0,
                    matrix_bytes=40, matrix_nonzero=0, posting_bytes=0)
        _, actual = c.gram((0, 1, *save(self.root, "g", (matrix, info))), fold)
        self.assertEqual(actual, [0, n*n, n, 0, n*n+4*n])

    def test_moment_rejection(self):
        def reject(body, report):
            with self.assertRaises(c.Reject):
                c.moment(save(self.root, "bad", (body, report)))
        raw, meta = self.toy.moments()
        offset = 53 + 16 * len(self.toy.labels) + 192 * 8 + 4
        stride = self.toy.width + 2
        for index in (0, 48, 50, 51, 53, 57, offset+4, offset+8, offset+12, offset+16):
            damaged = raw.copy()
            damaged[index] ^= 16
            reject(damaged, meta)
        first, = unpack_from("<I", raw, offset)
        for k, value in ((offset, (first // stride) * stride + stride - 1), (offset+24, first)):
            damaged = raw.copy()
            pack_into("<I", damaged, k, value)
            reject(damaged, meta)
        reject(raw, dict(meta, complete=False))
        reject(raw, dict(meta, tracked=list(reversed(meta["tracked"]))))
        reject(raw, dict(meta, pivots=meta["pivots"]+1))
        reject(raw, dict(meta, scanned_osp=True))
        reject(raw, dict(meta, cells=meta["cells"][::-1]))
        bad = save(self.root, "bad", self.toy.moments())
        with self.assertRaises(c.Reject):
            c.moment(bad, identity=b"\0"*32)
        bad[1].write_bytes(b'{"bits":6,'+bad[1].read_bytes()[1:])
        with self.assertRaisesRegex(c.Reject, "duplicate"):
            c.moment(bad)

    def test_gram_rejection(self):
        fold = c.moment(save(self.root, "m", self.toy.moments()))
        def reject(body, info, core=16, threshold=1, state=384):
            with self.assertRaises(c.Reject):
                c.gram((threshold, core, *save(self.root, "bad", (body, info))), fold, state)
        raw, meta = self.toy.gram(1)
        offset = 62 + len(self.toy.labels) * 16
        self.assertGreater(raw[offset], 0)
        for index in (0, 8, 40, 48, 50, 52, 54, 62, 70, offset, offset+1):
            damaged = raw.copy()
            damaged[index] ^= 16
            reject(damaged, meta)
        reject(raw[:offset] + b"\x80\0" + raw[offset+1:], meta)
        reject(raw[:offset] + b"\xff"*19 + raw[offset+1:], meta)
        reject(raw[:-1], meta)
        reject(raw+b"\0", meta)
        reject(raw, meta, threshold=0)
        reject(raw, meta, core=17)
        reject(raw, meta, state=0)
        for k in ("diagonal_products", "explicit_pairs", "deferred_pairs", "deferred_pivots",
                  "deferred_features", "matrix_nonzero", "matrix_bytes", "posting_bytes",
                  "core_bytes", "pivots", "peak_touched_features", "examined_predicates", "scanned_spo"):
            reject(raw, dict(meta, **{k: meta[k]+1}))
        paths = save(self.root, "bad", self.toy.gram(0))
        paths[0].write_bytes(paths[0].read_bytes()[:-32]+b"\0"*32)
        with self.assertRaisesRegex(c.Reject, "commitment"):
            c.gram((0, 16, *paths), fold)

    def test_cell_exclusion(self):
        # Regrouping leaves all label counts and diagonal products unchanged.
        g = Toy([(i//2, i, i+10) for i in range(6)])
        h = Toy([(i%3, i, i+10) for i in range(6)])
        fold = c.moment(save(self.root, "m", g.moments()))
        other = c.moment(save(self.root, "n", h.moments()))
        self.assertEqual((fold.supports, fold.squares), (other.supports, other.squares))
        zeros, positives = fold.relations(-1, -1)
        self.assertGreater(zeros, 0)
        self.assertGreater(positives, 0)
        for threshold in (0, 1):
            with self.assertRaisesRegex(c.Reject, "incompatible .* features"):
                c.gram((threshold, 16, *save(self.root, "bad", h.gram(threshold))), fold)

    def cli(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = c.main([str(a) for a in args])
        self.assertEqual(err.getvalue(), "")
        self.assertNotIn(str(self.root), out.getvalue())
        self.assertNotIn(str(2**61 + 1), out.getvalue())
        answer = json.loads(out.getvalue())
        self.assertEqual(status, int(not answer["ok"]))
        return answer

    def test_cli(self):
        m = save(self.root, "secret moment", self.toy.moments())
        a = save(self.root, "a", self.toy.gram(0))
        b = save(self.root, "b", self.toy.gram(1))
        def pins(paths):
            return [sha256(p.read_bytes()).hexdigest() for p in paths]
        manifest = self.root/"manifest"
        manifest.write_bytes(SEED)
        args = ("--manifest", manifest, "--identity", KEY.hex(), "--moment", *m, "--gram", 0, 16, *a,
                "--gram", 1, 16, *b, "--moment-sha256", *pins(m), "--gram-sha256", *pins(a))
        result = self.cli(*args, "--gram-sha256", *pins(b))
        self.assertTrue(result["cross_arm_checked"] and result["manifest_bound"])
        for tail in ((), ("--gram-sha256", *pins(a)), ("--identity", "a"*64)):
            self.assertFalse(self.cli(*args, *tail)["ok"])
        self.assertFalse(self.cli("--moment", "missing", *m)["ok"])
        self.assertFalse(self.cli("--moment-only", "--moment", self.root/"absent", m[1])["ok"])

    def test_cross_arm_limit(self):
        # With role cells alone, distinct perfect matchings can share all projections.
        def matching(pairs):
            return Toy([(j, k, k+10) for j, edge in enumerate(pairs) for k in edge])
        a = matching([(0, 1), (2, 5), (3, 4)])
        b = matching([(0, 3), (1, 2), (4, 5)])
        bad = matching([(0, 1), (2, 3), (4, 5)])
        self.assertEqual(a.moments(0), b.moments(0))
        self.assertNotEqual(a.gram(0)[0], b.gram(0)[0])
        self.assertEqual(a.projections(), b.projections())
        first = save(self.root, "a", a.gram(0))
        fixed = ("--bits", 0, "--moment", *save(self.root, "m", a.moments(0)), "--gram", 0, 16, *first)
        weights = self.root/"weights"
        weights.write_bytes(pack("<12I", 1, *range(1, 12)))
        fixed_probe = (*fixed, "--coefficients", weights)
        same = self.cli(*fixed_probe, "--gram", 1, 16, *save(self.root, "same", a.gram(1)))
        self.assertTrue(same["ok"] and same["probe"] == "supplied")
        mismatch = self.cli(*fixed_probe, "--gram", 1, 16, *save(self.root, "probe", b.gram(1)))
        self.assertEqual(mismatch["error"], "cross-arm conservation")
        weights.write_bytes(b"short")
        self.assertFalse(self.cli(*fixed_probe, "--gram", 1, 16, *first)["ok"])
        for obj, accepted in ((a, True), (b, True), (bad, False)):
            result = self.cli(*fixed, "--gram", 1, 16, *save(self.root, "b", obj.gram(1)))
            self.assertEqual(result["ok"], accepted)
            if not accepted:
                self.assertEqual(result["error"], "cross-arm conservation")


if __name__ == "__main__":
    unittest.main()
