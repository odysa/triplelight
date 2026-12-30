"""Tiny numeric oracles only. Optional hdt-java round trip uses six generated triples."""
import argparse
import hashlib
import io
import itertools
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import raw
import relations


def sha(data):
    return hashlib.sha256(data).hexdigest()


def wire(rows):
    return b"".join(x.to_bytes(8, "little") for row in rows for x in row)


def pin(rows):
    return dict(rows=len(rows), bytes=24 * len(rows), sha256={"SPO": sha(wire(rows))})


class Tiny(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.file = self.root / "rows.bin"

    def test_ranks(self):
        # Floor increments form an independent oracle for the inverse-rank sampler.
        for n in range(1, 19):
            rows = [(255 + i, 900, 2**63 + i) for i in range(n)]
            full = wire(rows)
            for k in range(1, n + 1):
                counts = [(i * k + n // 2) // n for i in range(n + 1)]
                wanted = [r for i, r in enumerate(rows) if counts[i] < counts[i + 1]]
                sample = dict(pin(wanted), native_spo_sha256=sha(full))
                raw.sample(io.BytesIO(full), self.file, n, sample, block=k % 5 + 1)
                self.assertEqual(self.file.read_bytes(), wire(wanted))
                raw.check(self.file, sample, "SPO", {})
                self.file.unlink()

    def test_stream_errors(self):
        full = wire([(1, 1, 1), (2, 2, 2)])
        panel = dict(pin([(1, 1, 1)]), native_spo_sha256=sha(full))
        for damaged in (full[:-1], full + b"x", full[:-1] + b"x"):
            with self.assertRaises(ValueError):
                raw.sample(io.BytesIO(damaged), self.file, 2, panel)
            self.file.unlink()
        data = dict(schema="native-feed-v1", order="spo", encoding="u64le[3]", rows=2,
                    sha256=sha(full), sample=1, sample_sha256=panel["sha256"]["SPO"])
        encoded = json.dumps(data)
        self.file.write_text(encoded)
        raw.feed_receipt(self.file, 2, panel)
        for changed in (encoded[:-1] + ', "rows":2}', json.dumps(dict(data, sample=True)),
                        json.dumps(dict(data, sha256="bad")), json.dumps(dict(data, order="pos"))):
            self.file.write_text(changed)
            with self.assertRaises(ValueError):
                raw.feed_receipt(self.file, 2, panel)

    def test_all_orders(self):
        triples = [(255, 7, 92), (256, 9, 34), (12, 7, 92)]
        panel = pin(triples)
        for order in itertools.permutations("SPO"):
            rows = sorted(tuple(t["SPO".index(role)] for role in order) for t in triples)
            data = wire(rows)
            name = "".join(order)
            panel["sha256"][name] = sha(data)
            self.file.write_bytes(data)
            raw.check(self.file, panel, name, {})
            for bad in (rows[:1] * 3, rows[::-1], [(0, 1, 2)] + rows[1:]):
                self.file.write_bytes(wire(bad))
                with self.assertRaisesRegex(ValueError, "physical tuple"):
                    raw.check(self.file, panel, name, {})

    def test_panel(self):
        # One shared term c, two subject-only terms a,b and object-only terms x,y.
        # Raw HDT IDs 2 and 3 collide across roles. Mapped object IDs are 5 and 6.
        expected = {106: [(1, 5), (2, 1), (2, 6)], 279: [(2, 1), (3, 5)]}
        tables = self.root / "so"
        if args.jdk:
            relations.tables(args.jdk, args.lib, tables)
        else:
            tables.mkdir()
        pins = {"tables": {}, "graph": {"domains": {"subjects": 3, "objects": 3, "shared": 1}}}
        for p, rows in expected.items():
            data = b"".join(o.to_bytes(4, "little") + s.to_bytes(4, "little") for s, o in rows)
            table = tables / f"P{p}.so"
            if args.jdk:
                self.assertEqual(table.read_bytes(), data)
            else:
                table.write_bytes(data)
            pins["tables"][str(p)] = dict(rows=len(rows), sha256=sha(data))
        for props in ([106, 106], [106, 279]):
            want = sorted((s, p, o) for p, rows in expected.items() if p in props for s, o in rows)
            panel = dict(pin(want), properties=props)
            raw.export(tables, self.file, panel, pins)
            self.assertEqual(self.file.read_bytes(), wire(want))
            raw.check(self.file, panel, "SPO", pins)
            with self.assertRaises(FileExistsError):
                raw.export(tables, self.file, panel, pins)
            with self.assertRaises(ValueError):
                raw.check(self.file, panel, "PSO", pins)
            self.file.unlink()
        for invalid in (0, 2, 3, 4, 7):
            with self.assertRaises(ValueError):
                raw.valid_pair(1, invalid, pins["graph"]["domains"])
        table = tables / "P106.so"
        correct = table.read_bytes()
        for bad in (correct[:-1], correct[:8] * 3, correct[:-8] + correct[8:16],
                    bytes([6]) + correct[1:]):
            table.write_bytes(bad)
            with self.assertRaises(ValueError):
                list(raw.pairs(tables, 106, pins))

    def test_frozen_shape(self):
        panels = raw.PINS["panels"]
        self.assertEqual(set(panels["linux100"]["sha256"]),
                         {"".join(p) for p in itertools.permutations("SPO")})
        self.assertEqual(panels["linux100"]["rows"], 100_000_000)
        for panel in panels.values():
            self.assertEqual(panel["bytes"], 24 * panel["rows"])
            if "properties" in panel:
                self.assertEqual(panel["rows"], sum(raw.PINS["tables"][str(p)]["rows"]
                                                    for p in set(panel["properties"])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path)
    parser.add_argument("--lib", type=Path)
    args = parser.parse_args()
    if bool(args.jdk) != bool(args.lib):
        parser.error("specify both --jdk and --lib or neither")
    print("Generated fixtures only. Java round trip " + ("enabled" if args.jdk else "skipped"), flush=True)
    unittest.main(argv=[sys.argv[0]], verbosity=2)
