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

    @unittest.skipUnless(os.environ.get("RELATION_TRIAL"), "requires the trial binary")
    def test_adaptive_layer(self):
        binary = os.environ["RELATION_TRIAL"]
        image = self.root / "strips"
        request = self.root / "owners"
        source = set(SPO.iter_unpack(self.path.read_bytes()))

        def execute(tag, args, status="ok"):
            folder = self.root / tag
            receipt = run(folder, [binary, *args], {}, 20, sample=False)
            self.assertEqual(receipt["status"], status, (folder / "stderr").read_text())
            if status == "ok":
                return json.loads((folder / "stdout").read_bytes())

        execute("create", ["E-anchors", "build", str(self.path), str(image)])
        lane = [
            [[10, 0, 0], [MAX, 10, 9, 9]],
            [[], [10]],
            [[MAX, 10], [1, 9]],
            [[9], [10]],
        ]
        command = ["E", "layer", str(image), str(request)]
        configs = {
            "local": ["neighbors", "split", "exact", "density"],
            "handles": ["neighbors", "exact"],
            "links": ["neighbors"],
        }
        for pred in (1, 3, MAX):
            lanes = lane * 15 + lane[:3] + [[[MAX, 0], [MAX]]]
            counts = [
                sum(p == pred and s in xs and o in ys for s, p, o in source)
                for xs, ys in lanes
            ]
            mask = sum((n > 0) << i for i, n in enumerate(counts))
            for access, modes in configs.items():
                for mode in modes:
                    for bounded in (False, True):
                        conf = dict(
                            predicate=pred,
                            lanes=lanes,
                            bounded=bounded,
                            access=access,
                            expansion=mode,
                        )
                        request.write_text(json.dumps(conf))
                        row = execute(f"{pred}-{access}-{mode}-{bounded}", command)
                        self.assertEqual(row["counts"], counts)
                        self.assertEqual(row["existence"], [mask, mask])
        for n, change in enumerate(
            (
                dict(lanes=[]),
                dict(lanes=lane * 17),
                dict(expansion="split"),
                dict(access="bad"),
            )
        ):
            request.write_text(json.dumps({**conf, **change}))
            execute(f"misuse-{n}", command, "failed")


class Focus(unittest.TestCase):
    def test_exact_postings_and_triangles(self):
        from random import Random

        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "sample"
            graph = [
                (s, p, o) for s in range(11) for p in (4, 7, MAX) for o in range(13)
            ]
            graph.extend([(MAX, 4, MAX), (0, 4, 1 << 63), (7, 7, MAX)])
            for seed in range(20):
                rng = Random(seed)
                rows = sorted(rng.sample(graph, 150))
                path.write_bytes(b"".join(SPO.pack(*r) for r in rows))
                full = Reference(path, 7, seed)
                subset = Reference(path, 7, seed, len(rows))
                self.assertLess(len(subset.rows), len(rows))
                self.assertEqual(full.sample, subset.sample)
                for ref in (full, subset):
                    ref.ordered()
                    ref.neighbors()
                    ref.triangles()
                keep = [
                    (q, dict(a, slot=None))
                    for q, a in zip(full.questions, full.answers)
                    if not a["cohort"].startswith("full-")
                    and a["cohort"] not in {"mask-0", "mask-1", "mask-2", "mask-4"}
                ]
                self.assertEqual(
                    keep,
                    [
                        (q, dict(a, slot=None))
                        for q, a in zip(subset.questions, subset.answers)
                    ],
                )

    def test_invalid_or_over_budget(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "sample"
            r = SPO.pack(0, 1, 2)
            for raw in (
                b"",
                r + r,
                r + b"!",
                r + SPO.pack(0, 1, 3),
                r + SPO.pack(0, 1, 0),
            ):
                path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    Reference(path, 2, 31, 1)
