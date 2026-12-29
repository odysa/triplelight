"""Toy-only checks. Exhaust the two-ID universe and compare to raw relation products."""

from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rect
import rect_cases as cases
import rect_oracle as ref


def wire(rows):
    return b"".join(n.to_bytes(8, "little") for t in rows for n in t)


def digest(rows):
    return sha256(wire(rows)).hexdigest()


def rows(raw):
    assert len(raw) % 24 == 0
    return [tuple(int.from_bytes(raw[j:j+8], "little") for j in range(i, i+24, 8))
            for i in range(0, len(raw), 24)]


def degree_map(edges, reverse=False):
    out = {}
    for s, o in sorted(edges):
        a, b = (o, s) if reverse else (s, o)
        out.setdefault(a, []).append(b)
    return out


def direct(a, b, c):
    before = [(x, y, z) for x, y in a for j, z in b if y == j]
    return before, sorted(t for t in before if (t[2], t[0]) in c)


def pins(dirpath):
    yield "case\ttriples_sha256\texpected_sha256\tsolutions_sha256\tmanifest_sha256"
    for case in cases.FIXED + cases.SCALING:
        folder = dirpath/case
        rect.make(folder, case, "toy")
        files = ["triples.le", "expected.json", "solutions.le", "SHA256SUMS"]
        yield "\t".join([case] + [sha256((folder/f).read_bytes()).hexdigest() for f in files])


class Checks(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(td.cleanup)
        self.base = Path(td.name)

    def summary(self, metrics, sequence):
        counts = Counter(sequence)
        self.assertEqual(len(sequence), metrics["rows"])
        self.assertEqual(len(counts), metrics["distinct"])
        self.assertEqual(len(sequence)-len(counts), metrics["excess"])
        self.assertEqual(max(counts.values(), default=0), metrics["peak"])
        self.assertEqual(sorted(map(list, Counter(counts.values()).items())), metrics["hist"])

    def endpoints(self, metrics, bag):
        keys = [(s, o) for s, _, o in bag]
        self.summary(metrics, keys)
        if metrics["endpoint_sha256"] is None:
            starts = sorted({x for x, _ in keys})
            ends = sorted({z for _, z in keys})
            self.assertEqual(sorted(keys), list(product(starts, ends)))
            expected = [(len(starts), len(ends)), tuple(starts), tuple(ends)]
            self.assertEqual(digest(expected), metrics["product_sha256"])
        else:
            freq = Counter(keys)
            self.assertEqual(metrics["endpoint_sha256"], digest((s, o, freq[s, o]) for s, o in sorted(freq)))

    def from_raw(self, truth, raw):
        triples = rows(raw)
        self.assertEqual(sorted(set(triples)), triples)
        rel = tuple({(s, o) for s, k, o in triples if p == k} for p in truth["predicates"])
        self.assertEqual(len(triples), sum(map(len, rel)))
        for i, name in enumerate("PQR"):
            for rev, col in enumerate(("out", "in")):
                item = truth["degrees"][name][col]
                keys = degree_map(rel[i], rev)
                self.summary(item, [t[rev] for t in rel[i]])
                self.assertEqual(item["degree_sha256"], digest((k, len(keys[k])) for k in sorted(keys)))
                units = sum(1 for t in keys.values() for v in t if v-1 not in t)
                self.assertEqual(item["unit_runs"], units)
                classes = Counter(map(tuple, keys.values()))
                self.assertEqual(item["unique_payload"], sum(map(len, classes)))
                self.assertEqual(item["list_classes"], len(classes))
                self.assertEqual(item["peak_reuse"], max(classes.values(), default=0))
            pre, post = direct(rel[i], rel[(i+1) % 3], rel[(i+2) % 3])
            self.assertEqual(len(post), truth["count"])
            if i == 0:
                self.assertEqual(len(post), truth["distinct_xyz"])
                self.assertEqual(digest(post), truth["bag_sha256"])
            q = truth["joins"][("PQ", "QR", "RP")[i]]
            self.summary(q["hubs"], [m for _, m, _ in pre])
            self.summary(q["right_before"], [z for _, _, z in pre])
            self.summary(q["left_edge_before"], [(a, b) for a, b, _ in pre])
            self.summary(q["right_edge_before"], [(b, c) for _, b, c in pre])
            for key, bag in (("before", pre), ("after", post)):
                self.endpoints(q[key], bag)
                self.summary(q["left_"+key], [a for a, _, _ in bag])

    def test_toy_control_products(self):
        for case in cases.FIXED + cases.SCALING:
            with self.subTest(case=case):
                folder = self.base/case
                truth = rect.make(folder, case, "toy")
                self.assertEqual(rect.verify(folder, count=truth["count"]), truth)
                path = folder/"triples.le"
                raw = path.read_bytes()
                self.from_raw(truth, raw)
                for kind in ("expand", "bits"):
                    alternate, small = ref.oracle(path, truth["predicates"], force=kind)
                    self.from_raw(alternate, raw)
                    self.assertEqual(small, (folder/"solutions.le").read_bytes())
        self.assertTrue(rect.compare(self.base/"bridge", self.base/"switch")["before_bags_match_required"])
        uniform = rect.compare(self.base/"uniform", self.base/"parity")
        self.assertEqual(uniform["unique_payload"], [6*(4*8+2), 6*(16*8+2)])
        self.assertTrue(uniform["solution_identity_required"])
        live = rect.compare(self.base/"uniform-live", self.base/"parity-live")
        self.assertEqual(live["counts"], [1024, 1024])
        self.assertFalse(live["solution_identity_required"])
        self.assertTrue(rect.compare(self.base/"repeat", self.base/"scramble")["degree_match"])
        with self.assertRaises(ValueError):
            rect.compare(self.base/"fan", self.base/"miss")
        flip = dict(zip(cases.PREDICATES, cases.PREDICATES[::-1]))
        orig = rows((self.base/"uneven"/"triples.le").read_bytes())
        self.assertEqual(sorted((o, flip[p], s) for s, p, o in orig),
                         rows((self.base/"reverse"/"triples.le").read_bytes()))

    def test_all_two_id_graphs(self):
        ids = (0, 2**64-1)
        universe = tuple(product(ids, repeat=2))
        subsets = [{t for i, t in enumerate(universe) if mask >> i & 1} for mask in range(16)]
        index = [(degree_map(edges), degree_map(edges, True)) for edges in subsets]
        for i, j, k in product(range(16), repeat=3):
            pre, post = direct(subsets[i], subsets[j], subsets[k])
            for method in ("expand", "bits"):
                info, raw = ref.turn(index[i], index[j], index[k], True, method)
                self.assertEqual(len(pre), info["before"]["rows"])
                self.assertEqual(wire(post), raw)

    def test_regular_rewiring(self):
        for n in range(2, 14):
            for d in range(1, n):
                left, right = (list(cases.shuffled(n, d, "toy", flip)) for flip in (False, True))
                for choices in left, right:
                    self.assertTrue(all(len(set(t)) == d for t in choices))
                    self.assertEqual(len(set(map(tuple, choices))), n)
                self.assertEqual({(a,b) for a, group in enumerate(left) for b in group},
                                 {(b,a) for a, group in enumerate(right) for b in group})

    def test_non_power_of_two_rank(self):
        for m in range(2, 14):
            for mixed in (False, True):
                out, inc = (list(cases.parity_rows(4*m, "trial", mixed, flip)) for flip in (False, True))
                for choices in (out, inc):
                    self.assertTrue(all(len(set(t)) == 2*m for t in choices))
                    self.assertEqual(len(set(map(tuple, choices))), 2*m if mixed else 2)
                self.assertEqual({(a,b) for a, group in enumerate(out) for b in group},
                                 {(b,a) for a, group in enumerate(inc) for b in group})

    def test_external_and_invalid_input(self):
        source, dest = self.base/"raw", self.base/"out"
        edges = [(0, 0, 1), (1, 1, 2), (2, 2, 0)]
        raw = wire(edges)
        source.write_bytes(raw)
        truth = rect.make(dest, "external", None, source, (0, 1, 2))
        self.assertEqual(truth, rect.verify(dest, source, 1, dest/"solutions.le"))
        with self.assertRaises(ValueError):
            rect.verify(dest)
        for invalid in ((0, 0, 1), (1, 2, 3), (0, 1, -1), (0, 1, 2**64)):
            with self.assertRaises(ValueError):
                ref.oracle(source, invalid)
        for bad in (raw[:-1], raw+raw[-24:], wire(reversed(edges))):
            source.write_bytes(bad)
            with self.assertRaises(ValueError):
                ref.oracle(source, (0, 1, 2))
        with self.assertRaises(ValueError):
            ref.composer(range(17_000_000), {}, {1: []}, 41_000_000, None)

    def test_tampering_and_bags(self):
        where = self.base/"test"
        truth = rect.make(where, "bridge", "toy")
        raw = (where/"solutions.le").read_bytes()
        candidate = self.base/"bag"
        candidate.write_bytes(wire(reversed(rows(raw))))
        rect.verify(where, count=8, result=candidate)
        with self.assertRaises(ValueError):
            rect.verify(where, count=7)
        candidate.write_bytes(raw[:24]+raw[:-24])
        with self.assertRaises(ValueError):
            rect.verify(where, result=candidate)
        truth["count"] = 7
        for f, data in rect.files(truth, raw).items():
            (where/f).write_bytes(data)
        with self.assertRaises(ValueError):
            rect.verify(where)

    def test_bag_boundary(self):
        for side in (16, 17):
            source, dest = self.base/"source", self.base/str(side)
            source.write_bytes(wire(product(range(side), range(3), range(side))))
            rect.make(dest, "external", None, source, (0, 1, 2))
            stat = rect.verify(dest, source, side**3)
            self.assertEqual(stat["bag_sha256"] is None, side == 17)
            self.assertEqual((dest/"solutions.le").exists(), side == 16)
            if side == 17:
                with self.assertRaises(ValueError):
                    rect.verify(dest, source, result=source)

    def test_plans_and_pins(self):
        self.assertEqual((HERE/"plan.tsv").read_text(), "\n".join(rect.catalog())+"\n")
        self.assertEqual((HERE/"toy.tsv").read_text(), "\n".join(pins(self.base))+"\n")
        for name, size, spec in rect.plans():
            if size == "toy":
                continue
            self.assertTrue(1_000_000 <= spec.size() <= 5_000_000)
            if name == "hub":
                self.assertGreater(spec.wedges[0], 2**32)
                continue
            # Bound the work check using declared link lengths, without
            # visiting any large-profile edge or forming its adjacency.
            counts = [sum(len(link.left) for link in spec.links if link.role == i) for i in range(3)]
            for i in range(3):
                pairs = counts[i]*counts[(i+2) % 3]
                width = (counts[(i+1) % 3]+7)//8
                self.assertTrue(spec.wedges[i] <= 40_000_000 or
                                (pairs <= 16_000_000 and pairs*((width+7)//8) <= 512_000_000 and
                                 (2*width+160)*counts[(i+2) % 3] <= 64*1024**2))


if __name__ == "__main__":
    if sys.argv[1:] == ["--pins"]:
        with tempfile.TemporaryDirectory(dir=HERE) as scratch:
            print("\n".join(pins(Path(scratch))))
    else:
        unittest.main()
