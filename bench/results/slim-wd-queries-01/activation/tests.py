"""Public negative controls and synthetic boundary checks. No private inputs required."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r  # noqa: E402
import rebuild  # noqa: E402


class Aggregates(unittest.TestCase):
    def setUp(self):
        self.raw = {name: (r.HERE / name).read_bytes() for name in r.SCHEMA}
        self.tables = {name: r.decode(name, data) for name, data in self.raw.items()}

    def test_frozen_census(self):
        report = r.verify(self.raw).splitlines()
        self.assertEqual(len(report), 10)
        self.assertEqual(report[-1], "Recorded 2528 verified answers in 1264 pairs from 8 workers.")
        rows = [dict(zip(report[0].split(), line.split(), strict=True)) for line in report[1:-1]]
        self.assertEqual([int(row["net_calls"]) for row in rows], [2, -8, 5, -8, 0, 0, 0, 0])
        self.assertEqual([int(row["net_B"]) for row in rows], [3158, 7240, 7367, 7240, 0, 0, 0, 0])
        self.assertEqual(
            [int(row["hits_without_decrease"]) for row in rows], [37, 59, 35, 59, 86, 172, 86, 172]
        )

    def test_omitted_duplicated_reordered_or_identifying_columns(self):
        for name, data in self.raw.items():
            h, a, b, *rest = data.splitlines(keepends=True)
            for malformed in (
                [h, a, *rest],
                [h, a, a, *rest],
                [h, b, a, *rest],
                [b"case\t" + h, a, b, *rest],
            ):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    r.decode(name, b"".join(malformed))

    def test_semantic_failures_before_digest_check(self):
        worker = ("mini", "0", "reuse", "embedded")
        vectors = self.tables["vectors.tsv"]
        outcomes = self.tables["outcomes.tsv"]
        # Exercise semantic checks in memory, independently of the fixed file digests.
        for row, fields in [
            (
                self.tables["workers.tsv"][worker],
                "enabled requested worker_exit start_pages timeout events",
            ),
            (vectors[*worker, "startup"], "Pair"),
            (
                vectors[*worker, "fresh"],
                "planned ok verified rows Pair Eligible ColdFirst ColdNext Hit "
                "HitEof ReadCalls ReadBytes ReadError Retry Clear OffsetError",
            ),
            (vectors["counts", "0", "offsets", "http", "repeat"], "Hit"),
            (
                outcomes["mini", "0", "embedded", "repeat"],
                "shape_changes increase_B decrease_B calls_same "
                "decrease_calls hits_more hit_more nohit_less",
            ),
        ]:
            for field in fields.split():
                row[field] += 1
                with self.subTest(field=field), self.assertRaises(ValueError):
                    r.replay(self.tables)
                row[field] -= 1

    def test_plausible_but_wrong_rank_span(self):
        name = "vectors.tsv"
        self.tables[name]["counts", "0", "reuse", "http", "repeat"]["HitRows"] += 1
        r.replay(self.tables)
        self.raw[name] = r.encode(name, self.tables[name])
        with self.assertRaisesRegex(ValueError, "digest"):
            r.verify(self.raw)


class Stream(unittest.TestCase):
    def setUp(self):
        self.plan = dict(mode="reuse", diagnostic=dict(run=1, manifest="00" * 170))
        self.worker = dict(
            api="embedded",
            pid=7,
            diagnostic_events=2,
            env={"TL_SLIM_DIAG": "2", "TL_SLIM_SUMMARY": "1", "TL_SLIM_RANGES": "1"},
        )
        self.hashes = ["a" * 64, "b" * 64]
        values = [
            [0] * 13,
            [1, 1, 1, 0, 0, 0, 0, 1, 8, 0, 0, 0, 0],
            [2, 2, 1, 0, 1, 0, 2, 1, 8, 0, 0, 0, 0],
        ]
        self.events = [
            dict(
                run=2,
                pid=7,
                api="embedded",
                seq=seq,
                query_sha256=digest,
                instance=1,
                magic="TLSDIR03",
                footer="00" * 32,
                rows=1253567798,
                requested=True,
                enabled=True,
                opens=1,
                overlap=False,
                panicked=False,
                detail="summary",
                before=values[seq],
                after=values[seq + 1],
            )
            for seq, digest in enumerate(self.hashes)
        ]

    def decode(self, events):
        log = b"".join(b"slimdiag330 " + json.dumps(e).encode("ascii") + b"\n" for e in events)
        return rebuild.deltas(log, self.plan, self.worker, self.hashes)

    def test_synthetic_hit_without_read(self):
        first, second = self.decode(self.events)
        self.assertEqual((first["ColdFirst"], second["Hit"], second["ReadBytes"]), (1, 1, 0))

    def test_bad_scope_and_discontinuities(self):
        a, b = self.events
        for override in (
            dict(run=3),
            dict(pid=8),
            dict(api="http"),
            dict(seq=0),
            dict(opens=2),
            dict(instance=2),
            dict(footer=""),
            dict(enabled=False),
            dict(requested=False),
            dict(panicked=True),
            dict(overlap=True),
            dict(query_sha256=self.hashes[0]),
            dict(before=[0] * 13),
            dict(after=[0] * 13),
            dict(after=[0] * 12),
            dict(after=[True] * 13),
        ):
            with self.subTest(field=next(iter(override))), self.assertRaises(ValueError):
                self.decode([a, b | override])
        with self.assertRaises(ValueError):
            self.decode([a])

    def test_malformed_lines(self):
        for line in (
            b"truncated slimdiag330 {}\n",
            b'slimdiag330 {"run":1,"run":1}\n',
            b"slimdiag330 {}",
        ):
            with self.assertRaisesRegex(ValueError, "bad marker|duplicate wire field"):
                rebuild.deltas(line, self.plan, self.worker, self.hashes)

    def test_mismatched_pin(self):
        with self.assertRaisesRegex(ValueError, "untrusted"):
            rebuild.check_file(r.HERE / "workers.tsv", "0" * 64)


if __name__ == "__main__":
    unittest.main()
