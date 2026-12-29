#!/usr/bin/env python3
"""Check an SPO input, a TLRECT01/02 image and optional physical-order scans."""

import argparse
from contextlib import nullcontext
from hashlib import sha256
from itertools import groupby, zip_longest
import json
import mmap
from operator import itemgetter
import os
from pathlib import Path
from struct import Struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rect_reader import Image, Invalid, ORDERS, require

ROW = Struct("<QQQ")
SMALL = 100_000


def physical_file(directory, order):
    if directory is None:
        return nullcontext()
    # Lowercase names are convenient for case-sensitive filesystems.
    path = Path(directory) / (order + ".bin")
    lower = path.with_name(path.name.lower())
    if lower.is_file():
        if path.is_file():
            require(path.samefile(lower), f"ambiguous scan files for {order}")
        path = lower
    return path.open("rb")


def check_order(image, order, source, tiny, directory):
    """SPO must agree exactly with the sorted source. Tiny cases also sort
    the source independently in each remaining order."""
    expected = None
    if tiny is not None and order != "SPO":
        a, b, c = ("SPO".index(k) for k in order)
        expected = sorted((row[a], row[b], row[c]) for row in tiny)
    digest = sha256()
    previous = None
    n = 0
    with physical_file(directory, order) as observed:
        for row in image.scan(order):
            if n >= image.total or (previous is not None and row <= previous):
                raise Invalid(f"{order} invalid row count, duplicate or order at {n}")
            packed = ROW.pack(*row)
            if order == "SPO":
                reference = source.read(ROW.size)
                if reference != packed:
                    raise Invalid(f"SPO source mismatch at {n}")
                if tiny is not None:
                    tiny.append(ROW.unpack(reference))
            elif expected is not None and row != expected[n]:
                raise Invalid(f"{order} source permutation mismatch at {n}")
            if observed is not None and observed.read(ROW.size) != packed:
                raise Invalid(f"{order} external scan mismatch at {n}")
            digest.update(packed)
            previous = row
            n += 1
        require(n == image.total, f"{order} short enumeration")
        if observed is not None:
            require(not observed.read(1), f"{order} trailing bytes in external scan")
    if order == "SPO":
        require(not source.read(1), "source trailing bytes")
    return digest.hexdigest()


def raw_rows(source, digest):
    while block := source.read(8192 * ROW.size):
        require(len(block) % ROW.size == 0, "source truncated while reading")
        digest.update(block)
        yield from ROW.iter_unpack(block)


def check_cover(view, source):
    """Exact source-driven coverage with one live object list at a time."""
    digest = sha256()
    cursors = {r.predicate: (r, r.subjects.term_runs()) for r in view.relations}
    previous = (-1, -1)
    count = 0
    for prefix, chunk in groupby(raw_rows(source, digest), itemgetter(0, 1)):
        s, p = prefix
        if prefix <= previous or p not in cursors:
            raise Invalid(f"SPO prefix or predicate mismatch at {count}")
        previous = prefix
        relation, runs = cursors[p]
        subject, run = next(runs, (None, None))
        if subject != s:
            raise Invalid(f"SPO subject mismatch at {count}")
        expected = relation.subjects.cover_neighbors(run, relation.objects)
        prior = -1
        for row, obj in zip_longest(chunk, expected):
            if row is None or row[2] != obj or obj <= prior:
                raise Invalid(f"SPO object or length mismatch at {count}")
            prior = obj
            count += 1
    require(count == view.total, "SPO coverage count mismatch")
    require(all(next(runs, None) is None for _, runs in cursors.values()),
            "subject absent from source")
    return digest.hexdigest()


def distinct_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate digest key")
        result[key] = value
    return result


def audit(source, image, *, scans=None, digests=None, stream=False, cover_only=False):
    require(not cover_only or (scans is None and digests is None),
            "coverage alone cannot verify external orders")
    with Path(source).open("rb") as raw, Path(image).open("rb") as f:
        rows, extra = divmod(os.fstat(raw.fileno()).st_size, ROW.size)
        require(not extra, "source is not a whole number of 24-byte records")
        require(os.fstat(f.fileno()).st_size > 0, "empty image file")
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
            view = Image(data, rows)
            report = view.ledger()
            use_sort = not (stream or cover_only) and rows <= SMALL
            tiny = [] if use_sort else None
            if cover_only:
                hashes = {"SPO": check_cover(view, raw)}
            else:
                hashes = {o: check_order(view, o, raw, tiny, scans) for o in ORDERS}
            if digests is not None:
                external = json.loads(Path(digests).read_bytes(), object_pairs_hook=distinct_keys)
                require(external == hashes, "order digest mismatch")
            report.update({
                "format": view.format,
                "image_sha256": sha256(data).hexdigest(),
                "source_sha256": hashes["SPO"],
                "source_rows_exact": rows,
                "independent_source_sort": use_sort,
                "scan_bytes_checked": scans is not None,
                "supplied_hashes_checked": digests is not None,
                "orders": hashes,
            })
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="raw unique sorted SPO triples")
    parser.add_argument("image", type=Path, help="TLRECT01 or TLRECT02 binary")
    parser.add_argument("--scans", type=Path, help="directory with six ORDER.bin files")
    parser.add_argument("--digests", type=Path, help="JSON object of six SHA-256 strings")
    parser.add_argument("--stream", action="store_true",
                        help="avoid retaining the tiny sorted reference")
    parser.add_argument("--cover-only", action="store_true",
                        help="validate the complete image against the source, skip other orders")
    try:
        report = audit(**vars(parser.parse_args()))
    except (OSError, ValueError, OverflowError) as exc:
        print(f"verification failed at {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
