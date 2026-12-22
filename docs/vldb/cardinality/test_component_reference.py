"""Check anonymous reference framing offline and Java semantics with pinned local jars."""
import os
from pathlib import Path
import tempfile
import unittest

from . import component_reference as cr, java


class Record(unittest.TestCase):
    VALID = b"C count 3 4 12 5 11 15 1 7 7 0 0 0\n"

    def test_prior_retained(self):
        _, _, record = cr.frozen()
        self.assertEqual(record["previous_seconds"], 4)
        self.assertEqual(record["query_seconds"], 90)
        self.assertGreater(record["previous_timeout"]["lookups"], 0)

    def test_exact(self):
        self.assertEqual(cr.decode(self.VALID, None)["rows"], 12)
        wide = f"C count {10**6} {10**14} {10**20} 5 11 21000006 1 7 7 0 0 0\n".encode()
        self.assertEqual(cr.decode(wide, None)["rows"], 10**20)

    def test_reject_corrupt(self):
        for raw in (self.VALID.replace(b"11 15", b"11 12"), self.VALID[:-1], self.VALID * 2, self.VALID.replace(b"12", b"13"),
                    self.VALID.replace(b"count", b"timeout"), self.VALID.replace(b"0 0 0", b"1 0 0"),
                    self.VALID.replace(b"11 15", b"11 150000001")):
            with self.assertRaises(ValueError):
                cr.decode(raw, None)
        with self.assertRaises(ValueError):
            cr.decode(self.VALID, dict(shared=6))

    def test_aborted(self):
        for status in ("overflow", "timeout", "frontier"):
            raw = self.VALID.replace(b"count 3 4 12", f"{status} - - -".encode())
            self.assertIsNone(cr.decode(raw, None)["rows"])


# A direct enumeration against the original triples, independent of any HDT lookup.
TRIPLES = (
    ("t", "a", "l"), ("r", "a", "l"), ("r", "a", "r"), ("q", "a", "l"),
    ("t", "s", "t"), ("r", "s", "t"), ("q", "s", "r"), ("r", "s", "q"),
    ("q", "s", "t"), ("u", "s", "u"), ("u", "a", "l"),
    ("m", "b", "v"), ("m", "b", "w"), ("n", "b", "v"), ("j", "b", "j"),
    ("a", "c", "m"), ("b", "c", "m"), ("z", "c", "n"), ("h", "c", "z"),
    ("x", "b", "y"), ("z", "c", "z"),
)


def factors(a, b, c, s, end):
    reached = {end}
    for _ in range(len(TRIPLES)):
        reached |= {x for x, p, y in TRIPLES if p == s and y in reached}
    active = sum(p == a and x in reached for x, p, _ in TRIPLES)
    chain = sum(p == b and q == c and x == y for x, p, _ in TRIPLES for _, q, y in TRIPLES)
    return active, chain


def request(a, b, c, s, end):
    return (f"SELECT * WHERE {{ ?x <urn:{a}> ?y . ?m <urn:{b}> ?z . "
            f"?i <urn:{c}> ?m . ?x (<urn:{s}>)* <urn:{end}> }}\n").encode()


@unittest.skipUnless(os.environ.get("COMPONENT_HDT_TOOL"), "requires the checksummed HDT libraries")
class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        private = tempfile.TemporaryDirectory()
        cls.addClassCleanup(private.cleanup)
        cls.folder = Path(private.name)
        runtime = cr.compile_worker(Path(os.environ["COMPONENT_HDT_TOOL"]), cls.folder)
        nt = cls.folder / "input.nt"
        cls.hdt = cls.folder / "fixture.hdt"
        nt.write_text("".join(f"<urn:{x}> <urn:{p}> <urn:{y}> .\n" for x, p, y in TRIPLES))
        java.execute(cls.folder, "fixture", [*runtime, "TinyHdt", nt, cls.hdt])
        cls.worker = [*runtime, "ComponentReference"]

    def test_enumeration(self):
        # Reverse cycle, repeated predicate, reflexive-only, missing leg and absent anchor.
        for i, args in enumerate(("abcst", "sbbst", "abcxt", "axsxt", "abcsx", "abcsf", "sssst")):
            with self.subTest(case=i):
                x, y = factors(*args)
                command = [*self.worker, self.hdt, str(len(TRIPLES)), "fixture"]
                out = cr.decode(java.execute(self.folder, f"valid{i}", command, request(*args)), None)
                self.assertEqual((out["anchored"], out["chain"], out["rows"]), (x, y, x * y))

    def test_dependence_and_scope(self):
        original = request(*"abcst")
        for i, (old, new) in enumerate(((b"?y", b"?i"), (b"?m", b"?x"), (b"?z", b"?m"),
                                        (b")*", b")+"), (b"}", b"} LIMIT 1"), (b"<urn:b>", b"?p"),
                                        (b"?i", b"<urn:i>"), (b"SELECT", b"SELECT DISTINCT"))):
            with self.assertRaises(ValueError):
                java.execute(self.folder, f"decline{i}", self.worker, original.replace(old, new))
            self.assertEqual((self.folder / f"decline{i}.out").read_bytes(), b"")


if __name__ == "__main__":
    unittest.main()
