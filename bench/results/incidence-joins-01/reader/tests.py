#!/usr/bin/env python3
"""Small positive and negative checks. No engine, stored dataset or network."""

from hashlib import sha256
from io import BytesIO
from itertools import permutations, product
import json
from pathlib import Path
from random import Random
import sys
from struct import Struct
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixture
import rect_reader
from columns import Invalid, MAX, Reader
from rect_reader import Image, ORDERS
from verify import audit, check_cover


def simple():
    return fixture.section(7, 1, [[0, 5], [2, 7], [3, 8, 11]], [[1, 4], [4], [1, 4, 9]])


def reject_image(data, rows, reason):
    try:
        Image(data, rows)
    except Invalid as exc:
        if reason not in str(exc):
            raise
        return
    raise AssertionError(f"accepted {reason}")


class Packing(unittest.TestCase):
    def test_offsets_and_widths(self):
        rng = Random(549)
        for width in range(65):
            high = (1 << width) - 1
            low = rng.randrange(MAX + 1 - high)
            values = [low] + [low + rng.getrandbits(width) for _ in range(127)] + [low + high]
            encoded = fixture.packed(values)
            reader = Reader(encoded)
            col = reader.column(len(values))
            self.assertEqual(col.code, width)
            self.assertEqual([col[i] for i in range(col.n)], values)
            self.assertEqual(reader.offset, len(encoded))
        empty = Reader(fixture.packed([])).column(0)
        self.assertEqual(empty.n, 0)
        with self.assertRaises(Invalid):
            _ = empty[0]

    def test_noncanonical_packing(self):
        words = fixture.words
        cases = [
            (words(0, 1, 0), "noncanonical empty"),
            (words(0, 0, 1), "noncanonical empty"),
            (words(1, 0, 65), "width over"),
            (words(MAX, 0, 0), "too many"),
            (words(2, MAX, 1, 2), "overflows"),
            (words(2, 1, 1, 6), "unused high bits"),
            (fixture.packed([2, 3], low=1), "not the minimum"),
            (fixture.packed([0, 1], width=2), "nonminimal"),
            (fixture.packed([99], width=1), "nonminimal"),
            (fixture.packed([0, MAX])[:-1], "truncated"),
        ]
        for data, reason in cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(Invalid, reason):
                Reader(data, version=1).column(2)


class Canonical(unittest.TestCase):
    def test_every_3x3_relation(self):
        self.assertEqual(set(ORDERS), set(map("".join, permutations("SPO"))))
        pairs = [(a, MAX, b) for a in (0, 7, MAX) for b in (1, 7, MAX)]
        for mask in range(1 << len(pairs)):
            rows = [row for i, row in enumerate(pairs) if mask & (1 << i)]
            expected = {order: fixture.ordered(rows, order) for order in ORDERS}
            for mode in range(4):
                for reverse in (False, True):
                    view = Image(fixture.encode(rows, {MAX: mode}, reverse), len(rows))
                    for order in ORDERS:
                        self.assertEqual(list(view.scan(order)), expected[order],
                                         (mask, mode, reverse, order))

    def test_high_fanout_on_either_side(self):
        rows = []
        for i in range(300):
            for obj in [MAX, i + 1] + ([0] if 5 <= i < 275 else []):
                rows.extend([(i, 100, obj), (obj, 101, i)])
        data = fixture.encode(rows, {100: 0, 101: 3}, reverse=True)
        view = Image(data, len(rows))
        self.assertEqual(view.ledger()["sections_numbered_by_first_anchor"], 0)
        for order in ORDERS:
            self.assertEqual(list(view.scan(order)), fixture.ordered(rows, order))

    def test_headers_and_lengths(self):
        part = simple()
        n = part[0][1]
        data = fixture.image(part)
        for end in range(len(data)):
            reject_image(data[:end], n, "truncated")
        reject_image(data + b"\0", n, "trailing")
        reject_image(b"TLPART01" + data[8:], n, "bad magic")
        reject_image(data, n - 1, "counts differ")
        reject_image(data[:8] + fixture.words(n + 1) + data[16:], n, "too many predicates")
        reject_image(data[:8] + fixture.words(0) + data[16:], n, "section counts")
        reject_image(fixture.image(part, part), n * 2, "predicate order")
        smaller = simple()
        smaller[0][0] = 6
        reject_image(fixture.image(part, smaller), n * 2, "predicate order")
        for i, v, reason in [
            (3, 4, "mode"),
            (2, 0, "section counts"),
            (2, n + 1, "section counts"),
            (1, n + 1, "areas"),
            (3, 0, "one anchor"),
            (3, 2, "overlapping anchor"),
        ]:
            h, c = simple()
            h[i] = v
            reject_image(fixture.image((h, c)), h[1], reason)

    def test_memberships_and_inverse(self):
        for i, replacement, reason in [
            (0, [0, 2, 3, 5, 7, 8], "number of memberships"),
            (0, [0, 2, 3, 2, 7, 8, 11], "term order"),
            (0, [0, 0, 3, 5, 7, 8, 11], "overlapping anchor"),
            (1, [0, 1, 2, 0, 1, 2, 3], "unknown label"),
            (2, [2, 4], "number of label ends"),
            (2, [0, 4, 7], "empty group"),
            (2, [2, 4, 6], "membership left out"),
            (2, [2, 4, 8], "invalid end"),
            (3, [], "missing or superfluous"),
            (3, [0, 3, 1, 4, 2, 5, 7], "inverse outside"),
            (3, [0, 3, 1, 4, 2, 5, 5], "duplicate inverse"),
            (3, [0, 3, 1, 4, 2, 6, 5], "label order"),
            (3, [0, 1, 3, 4, 2, 5, 6], "wrong label"),
            (5, [0, 0, 0, 1, 2, 2], "term order or duplicate"),
        ]:
            h, c = simple()
            c[i] = replacement
            reject_image(fixture.image((h, c)), h[1], reason)
        h, c = fixture.section(0, 0, [[1], [2]], [[3], [4]])
        c[3] = [0, 1]
        reject_image(fixture.image((h, c)), h[1], "missing or superfluous")

    def test_split_and_duplicate_rectangles(self):
        for s, o, mode in [([[1], [2]], [[7], [7]], 1), ([[7], [7]], [[1], [2]], 2)]:
            reject_image(fixture.image(fixture.section(0, mode, s, o)), 2, "equal neighborhoods")
        dup = fixture.section(0, 0, [[1], [1]], [[2], [2]])
        reject_image(fixture.image(dup), 2, "overlapping anchor")


class EndToEnd(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.dir = Path(root.name)
        self.raw = self.dir / "input.raw"
        self.image = self.dir / "view.idx"
        self.hashes = self.dir / "expected.json"
        self.rows = [(s, p, o) for s in (0, 13, MAX) for p in (0, 7, 99, MAX)
                     for o in (1, 2, 13, MAX) if s % 2 or o > 10]
        self.views = {o: fixture.records(self.rows, o) for o in ORDERS}
        self.expected = {o: sha256(t).hexdigest() for o, t in self.views.items()}
        self.raw.write_bytes(self.views["SPO"])
        self.image.write_bytes(fixture.encode(self.rows, {0: 0, 7: 1, 99: 2, MAX: 3}))
        self.hashes.write_text(json.dumps(self.expected))
        for order, data in self.views.items():
            (self.dir / f"{order}.bin").write_bytes(data)

    def test_empty(self):
        self.raw.write_bytes(b"")
        self.image.write_bytes(fixture.image())
        summary = audit(self.raw, self.image)
        self.assertEqual(summary["orders"], dict.fromkeys(ORDERS, sha256(b"").hexdigest()))
        self.assertEqual(summary["image_bytes"], 24)
        self.assertEqual(summary["groups"], 0)

    def test_modes(self):
        for streamed in [False, True]:
            report = audit(self.raw, self.image, stream=streamed, scans=self.dir,
                           digests=self.hashes)
            self.assertIs(report["independent_source_sort"], not streamed)
            self.assertIs(report["scan_bytes_checked"], True)
            self.assertIs(report["supplied_hashes_checked"], True)
            self.assertEqual(report["orders"], self.expected)
            self.assertEqual(report["mode_counts"], [1] * 4)
            self.assertEqual(report["source_rows_exact"], len(self.rows))
            self.assertEqual(sum(report["section_bytes"].values()), self.image.stat().st_size)
            role = report["role_bytes"]
            self.assertEqual(role["headers"], 24 + 4 * 32)
            self.assertEqual(sum(role.values()), self.image.stat().st_size)
            stored = report["section_bytes"]
            self.assertEqual(role["incidence"], stored["terms"] + stored["labels"] + 4 * 4 * 24)
            self.assertEqual(role["navigation"], stored["ends"] + stored["inverse"] + 4 * 4 * 24)
        cover = audit(self.raw, self.image, cover_only=True)
        self.assertEqual(cover["orders"], {"SPO": self.expected["SPO"]})
        with self.assertRaises(Invalid):
            audit(self.raw, self.image, cover_only=True, scans=self.dir)

    def test_streamed_product(self):
        domains = {"P": [134], "S": range(317), "O": range(500, 817)}
        section = fixture.section(134, 1, [domains["S"]], [domains["O"]])
        self.image.write_bytes(fixture.image(section))

        def grid(name):
            return product(*(domains[c] for c in name))

        with self.raw.open("wb") as raw:
            for row in grid("SPO"):
                raw.write(fixture.words(*row))
        report = audit(self.raw, self.image)
        self.assertEqual(report["rows"], 100489)
        self.image.write_bytes(fixture.image(section, policy=fixture.mixed))
        cover = audit(self.raw, self.image, cover_only=True)
        self.assertEqual(cover["source_sha256"], report["source_sha256"])
        self.assertFalse(report["independent_source_sort"])
        record = Struct("<QQQ")
        for order in ORDERS:
            expected = sha256()
            for row in grid(order):
                expected.update(record.pack(*row))
            self.assertEqual(report["orders"][order], expected.hexdigest())

    def test_bad_source(self):
        src = self.views["SPO"]
        for data in (src[1:], src[24:], src[24:48] + src[:24] + src[48:],
                     src[:24] + src[:-24], src[:-1] + bytes([src[-1] ^ 1])):
            self.raw.write_bytes(data)
            with self.assertRaises(Invalid):
                audit(self.raw, self.image, cover_only=True)

    def test_external_scan_mismatch(self):
        for order, data in self.views.items():
            path = self.dir / f"{order}.bin"
            for mutation in [data + b"\0", data[24:], data[:-1],
                             data[24:48] + data[:24] + data[48:]]:
                path.write_bytes(mutation)
                with self.assertRaisesRegex(Invalid, order):
                    audit(self.raw, self.image, scans=self.dir)
            path.unlink()
            with self.assertRaises(FileNotFoundError):
                audit(self.raw, self.image, scans=self.dir)
            path.write_bytes(data)

    def test_digest_contract(self):
        for invalid in ["{}", "[]", '{"SPO":"a","SPO":"b"}',
                        json.dumps({**self.expected, "OPS": self.expected["SOP"]})]:
            self.hashes.write_text(invalid)
            with self.assertRaises(Invalid):
                audit(self.raw, self.image, digests=self.hashes)


class NewColumns(unittest.TestCase):
    def same_values(self, values, encoded):
        reader = Reader(encoded)
        col = reader.column(len(values))
        self.assertEqual(reader.offset, len(encoded))
        self.assertEqual(col.size, len(encoded) - 24)
        self.assertEqual(col.n, len(values))
        self.assertEqual(list(col.values()), values)
        self.assertEqual([col[k] for k in range(col.n)], values)
        for i in (-1, col.n):
            with self.assertRaises(Invalid):
                _ = col[i]
        return reader.ledger()

    def test_sequences(self):
        for seq in ([0, 1], [MAX - 1, MAX], list(range(45, 2194))):
            data = fixture.sequence(seq)
            self.assertEqual(len(data), 24)
            self.same_values(seq, data)
        for data, reason in [(fixture.words(2, MAX, 65), "overflows"),
                             (fixture.words(3, MAX - 1, 65), "overflows"),
                             (fixture.words(0, 0, 65), "needs two"),
                             (fixture.words(1, 2, 65), "needs two")]:
            with self.assertRaisesRegex(Invalid, reason):
                Reader(data).column(3)

    def test_pages_zero_to_64(self):
        rng = Random(563)
        for slope, width in product((0, 1), range(65)):
            residual = [rng.getrandbits(width) for _ in range(64)]
            base = 0 if width == 64 else 7
            high = (1 << width) - 1
            residual[0], residual[1] = high, 0
            values = [base + i * slope + min(v, MAX - i * slope) for i, v in enumerate(residual)]
            data = fixture.paged(values, 6, [slope])
            self.assertEqual(data[:40], fixture.words(64, width, 134, base, slope * 128 + width))
            report = self.same_values(values, data)
            self.assertEqual(report["slope_pages"], slope)
            self.assertEqual(report["padding_bits_in_payload"], 0)

    def test_offsets_and_short_last_page(self):
        for shift in range(6, 11):
            block = 2 ** shift
            for tail in (1, 2, block - 1, block):
                plain = [73] * block
                line = [MAX - block + 1 + i for i in range(block)]
                noisy = [i + (i * 7 % 113) for i in range(block)]
                last = [i + i % 3 for i in range(tail)]
                values = plain + line + noisy + last
                data = fixture.paged(values, shift, [0, 1, 1, 1])
                report = self.same_values(values, data)
                self.assertEqual(report["pages_by_shift"][str(shift)], 4)
                self.assertEqual(report["page_directory_bytes"], 64)
                self.assertEqual(report["slope_pages"], 3)
                width = max(i % 3 for i in range(tail)).bit_length()
                self.assertEqual(report["padding_bits_in_payload"], (-tail * width) % 64)

    def test_invalid_headers_and_codes(self):
        for code in [66, 100, 128, 133, 139, 255, MAX]:
            with self.assertRaisesRegex(Invalid, "column code"):
                Reader(fixture.words(1, 0, code)).column(2)
        for code in (65, 134, 138):
            with self.assertRaisesRegex(Invalid, "width over 64"):
                Reader(fixture.words(2, 0, code), version=1).column(2)
        values = [i * 3 for i in range(127)]
        valid = fixture.paged(values, 6, [0, 1])
        for length in range(len(valid)):
            with self.assertRaisesRegex(Invalid, "truncated"):
                Reader(valid[:length]).column(len(values))
        for data in (fixture.words(MAX, 0, 134), fixture.words(1, MAX, 134, 1, 0)):
            with self.assertRaisesRegex(Invalid, "truncated"):
                Reader(data).column(MAX)

    def test_page_rejections(self):
        examples = [
            ((0, 0, 134), "empty paged"),
            ((1, 0, 134, 0, 65), "page width"),
            ((1, 0, 134, 0, 255), "page width"),
            ((1, 0, 134, 0, 256), "offset"),
            ((65, 1, 134, 0, 1, 0, 0, 1), "offset"),
            ((65, 1, 134, 0, 1, 0, 512, 1), "offset"),
            ((65, 1, 134, 0, 1, 0, MAX - 127, 1), "offset"),
            ((1, 1, 134, 0, 0, 0), "unused words"),
            ((2, 0, 134, 0, 1), "beyond"),
            ((2, 1, 134, 0, 129, 6), "unused high"),
            ((66, 1, 134, 0, 0, 0, 129, 6), "unused high"),
            ((2, 1, 134, 0, 129, 3), "minimum"),
            ((2, 1, 134, 0, 130, 4), "nonminimal"),
            ((2, 1, 134, MAX - 1, 129, 2), "overflows"),
            ((2, 1, 134, MAX, 1, 2), "overflows"),
            ((2, 0, 134, MAX, 128), "overflows"),
            ((2, 2, 134, 0, 192, 0, MAX), "overflows"),
        ]
        for bad, reason in examples:
            with self.subTest(bad=bad), self.assertRaisesRegex(Invalid, reason):
                Reader(fixture.words(*bad)).column(66)

    def test_exact_accounting(self):
        facts = [(s, 5, o) for s, o in zip([20, 21, 22], [10, 15, 17])]
        data = fixture.encode(facts, {5: 0}, policy=fixture.mixed)
        view = Image(data, 3)
        ledger = view.ledger()
        self.assertEqual(view.format, "TLRECT02")
        self.assertEqual(len(data), 272)
        self.assertEqual(ledger["encoding_counts"], {"packed": 2, "sequence": 5, "paged": 1})
        self.assertEqual(ledger["role_bytes"], {"headers": 56, "incidence": 120, "navigation": 96})
        self.assertEqual(ledger["section_bytes"]["terms"], 24)
        self.assertEqual(ledger["page_directory_bytes"], 16)
        self.assertEqual(ledger["padding_bits_in_payload"], 55)
        self.assertEqual(ledger["slope_pages"], 1)
        reject_image(b"TLRECT01" + data[8:], 3, "width over 64")


class NewCoverage(unittest.TestCase):
    def test_every_mixed_3x3(self):
        pairs = [(a, 9, b) for a in (0, 1, MAX) for b in (0, 1, MAX)]
        for mask in range(1 << len(pairs)):
            rows = [t for i, t in enumerate(pairs) if mask & (1 << i)]
            expected = {order: fixture.ordered(rows, order) for order in ORDERS}
            raw = fixture.records(rows, "SPO")
            for mode, reverse in product(range(4), (False, True)):
                data = fixture.encode(rows, {9: mode}, reverse, fixture.mixed)
                view = Image(data, len(rows))
                for order in ORDERS:
                    self.assertEqual(list(view.scan(order)), expected[order],
                                     (mask, mode, reverse, order))
                self.assertEqual(check_cover(view, BytesIO(raw)), sha256(raw).hexdigest())

    def test_equal_lists_need_exact_comparison(self):
        class ConstantSignature:
            def update(self, data):
                pass

            def digest(self):
                return b"same"

        original = rect_reader.sha256
        rect_reader.sha256 = ConstantSignature
        try:
            a = [[3], [4], [5], [6]]
            b = [[0, 1], [0, 2], [0, 3], [0, 4]]
            valid = fixture.image(fixture.section(16, 1, a, b), policy=fixture.mixed)
            self.assertEqual(Image(valid, 8).total, 8)
            b[3] = b[1]
            bad = fixture.image(fixture.section(16, 1, a, b), policy=fixture.mixed)
            reject_image(bad, 8, "equal neighborhoods")
        finally:
            rect_reader.sha256 = original

    def test_interleaved_prefix_changes(self):
        rng = Random(563)
        for k in range(24):
            facts = {(rng.randrange(15), rng.randrange(5), rng.randrange(24))
                     for _ in range(160)}
            facts.update(((MAX, MAX, 0), (0, MAX, MAX), (0, 0, 0)))
            modes = {p: rng.randrange(4) for _, p, _ in facts}
            raw = fixture.records(facts, "SPO")
            dataset = fixture.encode(facts, modes, k % 2 == 0, fixture.mixed)
            view = Image(dataset, len(facts))
            self.assertEqual(check_cover(view, BytesIO(raw)), sha256(raw).hexdigest())
            for order in ORDERS:
                self.assertEqual(list(view.scan(order)), fixture.ordered(facts, order))
            index = 24 * rng.randrange(len(facts))
            for off in (0, 8, 16):
                damaged = bytearray(raw)
                damaged[index + off] ^= 1
                with self.assertRaises(Invalid):
                    check_cover(view, BytesIO(damaged))

    def test_sparse_ordinal_masks(self):
        rows = [(j + 30, 100, j) for j in range(2257)]
        rows.extend((0, 100, j) for j in range(0, 2257, 3))
        rows.extend((0, 101, MAX - j) for j in range(263))
        rows.extend((1, 101, MAX - j) for j in range(85))
        for j in range(264):
            for obj in (j, j + 264):
                rows.append((j + 10, 102, obj))
                if j < 257:
                    rows.append((0, 102, obj))
        raw = fixture.records(rows, "SPO")
        for reverse in (True, False):
            data = fixture.encode(rows, {100: 3, 101: 2, 102: 2}, reverse, fixture.mixed)
            view = Image(data, len(rows))
            self.assertEqual(check_cover(view, BytesIO(raw)), sha256(raw).hexdigest())
            self.assertEqual(list(view.scan("SPO")), fixture.ordered(rows, "SPO"))
            bad = raw[:24] + raw[:24] + raw[48:]
            with self.assertRaises(Invalid):
                check_cover(view, BytesIO(bad))

    def test_wide_chunk(self):
        n = 8192 + 5
        raw = b"".join(fixture.words(0, 0, i) for i in range(n))
        part = fixture.section(0, 0, [[0]], [range(n)])
        view = Image(fixture.image(part, policy=fixture.mixed), n)
        self.assertEqual(check_cover(view, BytesIO(raw)), sha256(raw).hexdigest())
        for invalid in (raw[:-1], raw[24:], raw + raw[:24], raw[:-24] + raw[:24],
                        raw[:-24] + fixture.words(1, MAX, 9)):
            with self.assertRaises(Invalid):
                check_cover(view, BytesIO(invalid))

    def test_all_paged_six_scans(self):
        rows = [(i, p, (i * 13 + j) % 211) for p in range(4) for i in range(173)
                for j in range(1 + (i + p) % 3)]
        rows.extend([(MAX, 1, MAX), (MAX, 3, MAX)])
        with TemporaryDirectory() as directory:
            root = Path(directory)
            hashes = {}
            for order in ORDERS:
                data = fixture.records(rows, order)
                (root / f"{order}.bin").write_bytes(data)
                hashes[order] = sha256(data).hexdigest()
            path = root / "data.idx"
            modes = {i: i for i in range(4)}
            for shift in range(6, 11):
                def pages(items):
                    return fixture.paged(items, shift) if items else fixture.packed([])
                path.write_bytes(fixture.encode(rows, modes, True, pages))
                source = root / "SPO.bin"
                report = audit(source, path, scans=root)
                self.assertEqual(report["orders"], hashes)
                self.assertEqual(report["format"], "TLRECT02")
                self.assertGreater(report["pages_by_shift"][str(shift)], 0)
                self.assertEqual(audit(source, path, cover_only=True)["orders"], {"SPO": hashes["SPO"]})


if __name__ == "__main__":
    unittest.main()
