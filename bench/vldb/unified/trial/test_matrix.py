"""Check the process harness, order-sensitive oracle and explicit failure path."""

import json
from pathlib import Path
import os
import sys
import tempfile
import unittest

import matrix
from questions import MAX, Reference, SPO
from resources import cache, identity, run


class Cases(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "rows.bin"
        self.suite = self.root / "packet"
        data = [
            (0, 1, 9),
            (0, 1, 9),
            (0, 1, 10),
            (0, 1, MAX),
            (9, 1, 10),
            (10, 1, 10),
            (10, 2, MAX),
            (MAX, MAX, MAX),
        ]
        self.path.write_bytes(b"".join(SPO.pack(*t) for t in data))
        Reference(self.path, 8, 110).generate(self.suite)

    def test_unique_mirrors(self):
        self.assertEqual(list(matrix.schedule("ABC", 4)), ["ABC", "CBA", "BCA", "ACB"])
        with self.assertRaises(ValueError):
            list(matrix.schedule("AA", 2))

    def test_reject_missing_duplicate_and_falsified_bags(self):
        _, gold, _ = matrix.packet(self.suite, identity(self.path))
        log = self.root / "reply"

        def write(rows, proof=True):
            body = [{"queries": len(gold), "proof": proof}, *rows]
            log.write_text("".join(json.dumps(x) + "\n" for x in body))

        write(gold)
        matrix.validate(log, gold, True)
        for broken in [gold[1:], gold + [gold[-1]], [gold[1], *gold[1:]]]:
            write(broken)
            with self.assertRaises(ValueError):
                matrix.validate(log, gold, True)
        write([dict(gold[0], sha256="0" * 64), *gold[1:]])
        with self.assertRaises(ValueError):
            matrix.validate(log, gold, True)
        write([dict(gold[0], fold=MAX), *gold[1:]], False)
        with self.assertRaises(ValueError):
            matrix.validate(log, gold, False)

    def test_nonzero_child_and_timeout_survive(self):
        for name, code, limit in (
            ("failed", "import sys;print('bad',file=sys.stderr);sys.exit(3)", 10),
            ("timeout", "import time;time.sleep(60)", 0.1),
        ):
            r = run(
                self.root / name, [sys.executable, "-c", code], {}, limit, sample=True
            )
            self.assertEqual(r["status"], name)
            self.assertGreater(r["wall_ns"], 0)
            self.assertGreaterEqual(r["temporary_samples"], 1)
        self.assertEqual((self.root / "failed/stderr").read_text(), "bad\n")

    def test_no_inferred_page_residency(self):
        self.assertEqual(cache([self.path], "unknown"), {"state": "unknown"})
        with self.assertRaises(ValueError):
            cache([self.path], "first")

    @unittest.skipUnless(
        os.getenv("RELATION_TRIAL"), "supply the trial binary for live checks"
    )
    def test_every_build_reads_actual_bytes_and_checks_all_answers(self):
        q, gold, _ = matrix.packet(self.suite, identity(self.path))

        class Args:
            binary = Path(os.environ["RELATION_TRIAL"])
            source = self.root
            timeout = 30
            input_cache = "unknown"
            cache = ["unknown"]

        for arm in (*matrix.PRIMARY[1:], *matrix.ABLATIONS):
            with self.subTest(arm=arm):
                dst = self.root / arm
                ok = matrix.trial(Args, arm, dst, q, gold, identity(self.path))
                info = json.loads((dst / "receipt.json").read_bytes())
                self.assertTrue(ok, info)
                build, proof, timed = info["phases"]
                self.assertEqual(build["image"], identity(dst / "image"))
                self.assertTrue(proof["header"]["proof"])
                self.assertFalse(timed["header"]["proof"])
                self.assertEqual(timed["header"]["size"], build["header"]["size"])
