"""Independent set oracle and receipt mutation checks for the support census."""

from collections import Counter
from hashlib import sha256
from io import BytesIO
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import population as pop


def source(rows, pos):
    keys = sorted((p, o, s) if pos else (s, p, o) for s, p, o in rows)
    return b"".join(pop.TRIPLE.pack(*key) for key in keys)


class Census(unittest.TestCase):
    def check_frame(self, rows, block):
        keys = sorted({p for s, p, o in rows})
        for pos in (False, True):
            data = source(rows, pos)
            actual = pop.census(BytesIO(data), pos, block)
            reference = [
                Counter(o if pos else s for s, p, o in rows if p == k) for k in keys
            ]
            self.assertEqual(actual["rows"], len(rows))
            self.assertEqual(
                actual["heads"], len({p if pos else s for s, p, o in rows})
            )
            self.assertEqual(actual["sha256"], sha256(data).hexdigest())
            self.assertEqual(
                actual["columns"], [[sum(c.values()), len(c)] for c in reference]
            )
            self.assertEqual(
                actual["fanouts"],
                [
                    [
                        sum(t == 1 for t in c.values()),
                        max(c.values()),
                        sum(t * (t - 1) // 2 for t in c.values()),
                    ]
                    for c in reference
                ],
            )
            self.assertEqual(
                actual["key_digest"],
                sha256(b"".join(k.to_bytes(8, "little") for k in keys)).hexdigest(),
            )

    def test_exhaustive(self):
        keys = list(product((97, 2**64 - 1), (2, 17), (4, 8)))
        for mask in range(1 << len(keys)):
            rows = [key for i, key in enumerate(keys) if mask >> i & 1]
            for block in (1, 2, 3, 7, 8, 10):
                self.check_frame(rows, block)

    def test_split(self):
        rows = [(2, 1, i + 1) for i in range(10000)] + [(1, 2, 1), (2, 2, 2)]
        for block in (1, 633, 65536):
            self.check_frame(rows, block)
        with self.assertRaisesRegex(ValueError, "partial key"):
            pop.census(BytesIO(source(rows, False)[:-1]), False, 10)
        with self.assertRaises(ValueError):
            pop.census(BytesIO(b""), True, 0)

    def test_modes(self):
        for words, length in (
            ([6, 12, 1, 9, 504, 1, 12], 1),
            ([0, 7], 7),
            ([3, 20, 513], 12),
            ([1, 9], 1),
            ([2, 6], 2),
            ([3, 8, 65], 4),
            ([4, 3, 7], 8),
            ([5, 11, 7, 66], 6),
        ):
            data = (
                b"".join(pop.WORD.pack(w) for w in words) + bytes(8 * length) + b"END"
            )
            stream = BytesIO(data)
            self.assertEqual(pop.alphabet_size(stream), words[1])
            self.assertEqual(stream.read(), b"END")
        with self.assertRaisesRegex(ValueError, "alphabet"):
            pop.alphabet_size(BytesIO(pop.WORD.pack(7) + bytes(8)))

    def test_image(self):
        words = (6, 4, 1, 1, 3, 1, 4, 12, 0, 2, 73, 92, 1, 8, 0)
        data = pop.HEADER.pack(b"TLSUCC03", pop.FEEDS["sample"][0], 8) + b"".join(
            pop.WORD.pack(k) for k in words
        )
        with TemporaryDirectory() as temp:
            image = Path(temp) / "image"
            image.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "historical D image"):
                pop.header(image)
            with patch.object(pop, "IMAGE", sha256(data).hexdigest()):
                self.assertEqual(pop.header(image)["alphabet"], [4, 2, 8])

    def test_reconciliation(self):
        rows = [(9, 4, 8), (9, 4, 10), (8, 4, 8), (9, 2, 3)]
        feeds = {}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for arm in pop.FEEDS:
                raw = source(rows, arm == "pos")
                data = pop.census(BytesIO(raw), arm == "pos", 1)
                feeds[arm] = (len(rows), sha256(raw).hexdigest())
                if arm == "sample":
                    data["image"] = dict(
                        rows=4, groups=3, alphabet=[2, 2, 3], sha256=pop.IMAGE
                    )
                else:
                    receipt = dict(
                        schema="native-feed-v1",
                        order=arm,
                        encoding="u64le[3]",
                        rows=4,
                        sha256=data["sha256"],
                        sample=0,
                        sample_sha256=None,
                    )
                    (root / (arm + ".reader")).write_text(json.dumps(receipt))
                (root / (arm + ".json")).write_text(json.dumps(data))
            with patch.multiple(
                pop, FEEDS=feeds, PREDICATES=2, POS_LABELS=3, SUBJECTS=2
            ):
                self.assertEqual(pop.reconcile(root)["spo"]["wedges"], 1)
                for key, bad in (
                    ("key_digest", "e" * 64),
                    ("sha256", "0" * 64),
                    ("columns", [[1, 1], [3, 1]]),
                    ("fanouts", [[1, 1, 0], [1, 3, 2]]),
                ):
                    (root / "pos.json").write_text(json.dumps({**data, key: bad}))
                    with self.assertRaises(ValueError):
                        pop.reconcile(root)
                (root / "pos.json").write_text(json.dumps(data))
                (root / "spo.reader").write_text("{}")
                with self.assertRaisesRegex(ValueError, "native producer"):
                    pop.reconcile(root)
