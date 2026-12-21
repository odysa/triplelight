"""Rehearsal of alternative streaming constructors and strict answer validation."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import field


class AlternativeConstruction(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.source = self.directory / "rows.bin"
        self.n = 5000
        self.source.write_bytes(
            b"".join(
                field.TRIPLE.pack(*t)
                for t in sorted((i // 3, i % 7, 3 * i % 51) for i in range(self.n))
            )
        )

    def test_absence_is_checked_not_assumed(self):
        hits = list(field.sample(self.source, self.n))
        self.assertEqual(len(hits), 4)
        rows = set(field.TRIPLE.iter_unpack(self.source.read_bytes()))
        for s, p, o, x in hits:
            self.assertIn((s, p, o), rows)
            self.assertNotIn((s, p, x), rows)
        self.source.write_bytes(
            field.TRIPLE.pack(1, 3, 5) + field.TRIPLE.pack(1, 3, 5 ^ (1 << 62))
        )
        with self.assertRaisesRegex(ValueError, "negative anchor present"):
            list(field.sample(self.source, 2))

    def test_no_partial_or_duplicate_answers(self):
        path = self.directory / "truth"
        record = json.dumps(dict(order=0, rows=self.n, hash=7)) + "\n"
        path.write_text(record)
        with self.assertRaisesRegex(ValueError, "incomplete reference"):
            field.parse_answers(path, True)
        path.write_text(record * 2)
        with self.assertRaisesRegex(ValueError, "duplicate probe"):
            field.parse_answers(path, True)

    def test_no_unbilled_reopen(self):
        build = dict(rows=10, image_bytes=89)
        event = dict(
            order=2,
            batch=256,
            rows=10,
            hash=7,
            file_read_bytes=89,
            file_bytes=89,
            window_reads=1,
            reopened=0,
        )
        field.verify_disk(event, 2, (10, 7), build)
        for key in event:
            with self.subTest(key=key), self.assertRaises(ValueError):
                field.verify_disk(
                    dict(event, **{key: event[key] + 1}), 2, (10, 7), build
                )

    @unittest.skipUnless(
        os.getenv("FIELD_SUITE"), "requires scan and tile release binaries"
    )
    def test_full_cli(self):
        root = self.directory / "extra"
        worker = field.Run(self.source, self.n, Path(os.environ["FIELD_SUITE"]), root)
        with (
            patch.object(field, "boot", return_value="mock"),
            patch.object(field, "cache", return_value={"state": "mock"}),
            patch.object(field, "RESERVE", 0),
        ):
            self.assertEqual(worker.measure("mock", field.identity(self.source)), 0)
        self.assertEqual(len(list(root.glob("*/disk-*/stdout"))), 24)
        self.assertEqual(len(list(root.glob("*/peek/stdout"))), 4)
        self.assertEqual(len(list(root.glob("*/build/resources.json"))), 5)
        self.assertEqual(len(list(root.glob("*/image.json"))), 5)
