"""A pre-freeze same-mode substitution needs the independently observed INDEX."""

from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign as c
import index_link as link
import replay
import test_replay as fixtures
from origin import digest, encode


class Witness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.Audit.setUpClass()
        cls.addClassCleanup(fixtures.Audit.doClassCleanups)
        cls.base = fixtures.Audit
        cls.packs = cls.base.packs
        cls.origin = {k + "_sha256": digest(k.encode()) for k in ("time", "revision", "workers")}
        d = link.fields(cls.origin, cls.packs)
        for name in c.ORDER:
            d[name + ".log"] = digest(name.encode())
        cls.raw = "".join(f"{d[n]}  ./{n}\n" for n in sorted(d)).encode()
        cls.pin = digest(cls.raw)
        cls.origin["index_sha256"] = cls.pin

    def test_recover_producer_order_without_free_text(self):
        mapping = link.fields(self.origin, self.packs)
        proof = link.project(self.raw, mapping)
        self.assertEqual(len(proof["offsets"]), 117)
        self.assertNotIn(b".log", encode(proof))
        self.assertEqual(self.raw, link.rebuild(mapping, proof))
        for mutate in (
            lambda p: p["offsets"].pop(),
            lambda p: p["offsets"].reverse(),
            lambda p: p["log_sha256"].__setitem__(0, "f" * 64),
            lambda p: p.update(extra="private"),
            lambda p: p["offsets"].__setitem__(0, True),
        ):
            changed = deepcopy(proof)
            mutate(changed)
            with self.assertRaises(ValueError):
                link.verify(mapping, changed, self.pin)
        with self.assertRaises(ValueError):
            link.project(self.raw.replace(b"baseline-http.log", b"redacted.log"), mapping)

    def test_coherent_witness_swap(self):
        proof = link.project(self.raw, link.fields(self.origin, self.packs))
        for altered in (False, True):
            packs = deepcopy(self.packs)
            if altered:
                left, right = packs["forward-http"], packs["paired-http"]
                for field in (
                    "samples",
                    "samples_sha256",
                    "coverage_sha256",
                    "workers",
                    "cgroups_sha256",
                    "summary",
                ):
                    left[field], right[field] = right[field], left[field]
            with TemporaryDirectory() as tmp:
                root = Path(tmp) / "evidence"
                pin, summary = replay.freeze(self.base.api, self.base.facts, root, packs, self.origin)
                self.assertEqual(summary["problems"], {})
                _, evidence, redacted = link.read(self.base.api, self.base.facts, root, pin)
                mapping = link.fields(evidence, redacted)
                if altered:
                    with self.assertRaisesRegex(ValueError, "binding"):
                        link.verify(mapping, proof, self.pin)
                else:
                    link.verify(mapping, proof, self.pin)


if __name__ == "__main__":
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        fixtures.REPO = Path(sys.argv.pop(1)).resolve()
    unittest.main()
