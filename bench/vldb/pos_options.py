#!/usr/bin/env python3
"""Check every exported POS representation against original V5 input rows."""

import argparse
from contextlib import ExitStack
import csv
import hashlib
import json
from pathlib import Path
import struct
import sys

if __package__:
    from . import pos_endpoint
    from .pos_coalescing import extent
    from .verify_frames import BLOCK, PARTIAL, PIECE, REFERENCE, ROW, Index, check, crc32c, decode, windows
else:
    import pos_endpoint
    from pos_coalescing import extent
    from verify_frames import BLOCK, PARTIAL, PIECE, REFERENCE, ROW, Index, check, crc32c, decode, windows


HEADER = struct.Struct("<8sQQ")
FRAME = struct.Struct("<QQQQ")
ACTION = struct.Struct("<HHHHHI")
RANK = struct.Struct("<Q")


def rows_hash(digest, rows):
    digest.update(b"".join(ROW.pack(*row) for row in rows))


def subject_cost(data):
    pieces = [PIECE.unpack_from(data)]
    if data[26] == 2:
        pieces.append(PIECE.unpack_from(data, 27))
    ranges = [(offset, size) for offset, size in map(extent, pieces) if size]
    cost = sum(size for _, size in ranges)
    if len(ranges) < 2:
        return cost, len(ranges), cost, len(ranges)
    (left, n), (right, m) = ranges
    check(left + n <= right and right + m - left <= 12342, "invalid combined slice range")
    return cost, 2, right + m - left, 1


def evaluate(donor, data, rows):
    n = len(rows)
    if len(data) in (22, 24):
        frame = REFERENCE.unpack_from(data)
        size = frame[3] + frame[5]
        return "whole", donor.project(data, n), (size, 1, size, 1)
    check(27 <= len(data) <= 27 + BLOCK * 24, "bad local frame size")
    if data[24] == 253:
        selected = donor.splice(data, n, rows[-1])
        return "slice", selected, subject_cost(data)
    if data[24] in (254, 255):
        size = PARTIAL.unpack_from(data, len(data) - PARTIAL.size)[3]
        kind = "prefix" if data[24] == 254 else "suffix"
        return kind, donor.combine(data, n), (size, 1, size, 1)
    return "inline", decode(data, n, donor.adaptive), (0, 0, 0, 0)


def expected_menu(donor, rows, ranks, first, last, local):
    """Reconstruct eligibility from original ranks before any cost comparisons."""
    a, b = first // BLOCK, last // BLOCK
    start, end = ranks[a], ranks[b]
    x = donor.read(start)
    y = donor.read(end)
    p, o, s = rows[0]
    q, t, u = rows[-1]
    check(x[first % BLOCK] == (o, s, p) and y[last % BLOCK] == (t, u, q),
          "endpoint ranks do not match the original POS rows")
    near = first <= last and b <= a + 1
    if p == q:
        check(first <= last and last - first + 1 >= len(rows), "invalid homogeneous span")
    contiguous = False
    if near and last - first + 1 == len(rows):
        selected = x if a == b else x + y
        span = selected[first % BLOCK:first % BLOCK + len(rows)]
        contiguous = rows == [(p, o, s) for o, s, p in span]
    whole = contiguous or (p == q and near)
    expected = ["inline"]
    if whole:
        expected.append("whole")
    if p == q and a != b:
        expected.extend(["prefix", "suffix"])
    if whole and p == q:
        flags = [local[25], donor.data[donor.offsets[start] + 25], donor.data[donor.offsets[end] + 25]]
        if 193 not in flags:
            expected.append("slice")
    if contiguous:
        scope = "contiguous"
    elif whole:
        scope = "interrupted"
    else:
        scope = "wide" if p == q else "mixed"
    return scope, expected


def validate(label, source, pos, donor, stream, writer, codec, endpoints=None):
    magic, blocks, sources = HEADER.unpack(stream.read(HEADER.size))
    check(magic == b"TLCHOI01" and blocks == min(1024, pos.blocks), "wrong frame sample")
    check(0 < sources == donor.blocks <= 2 * blocks, "wrong OSP sample count")
    ranks = {}
    source_hash = hashlib.sha256()
    previous = -1
    for i in range(sources):
        block, = RANK.unpack(stream.read(RANK.size))
        check(previous < block < source.blocks, "invalid original OSP block")
        original = source.read(block)
        check(original == donor.read(i), f"OSP block {block} changed")
        rows_hash(source_hash, original)
        ranks[block] = i
        previous = block

    verified = actions = merged = 0
    rows_digest = hashlib.sha256()
    for window in windows(pos.blocks, None, blocks, 1, 44):
        block, first, last, count = FRAME.unpack(stream.read(FRAME.size))
        check(block == window.start and 1 <= count <= 5, "wrong POS sample or option count")
        expected = pos.read(block)
        rows_hash(rows_digest, expected)
        kinds = []
        for i in range(count):
            size, read, calls, combined, requests, crc = ACTION.unpack(stream.read(ACTION.size))
            data = stream.read(size)
            check(len(data) == size and crc32c(data) == crc, "option payload checksum mismatch")
            kind, actual, costs = evaluate(donor, data, expected)
            check(actual == expected, f"{label}/{codec}/{block}/{kind} wrong POS rows")
            check(costs == (read, calls, combined, requests), "wrong source bytes or calls")
            if i == 0:
                check(kind == "inline", "missing local frame")
                local = data
                scope, menu = expected_menu(donor, expected, ranks, first, last, local)
            if endpoints and kind in ("prefix", "suffix"):
                encoded = pos_endpoint.encode(donor, expected, local, data)
                if encoded:
                    wire, size_read = encoded
                    rebuilt = pos_endpoint.read(wire, len(expected), expected[-1], donor)
                    check(rebuilt == expected, f"{label}/{codec}/{block}/{kind} wrong endpoint rows")
                    name = "first" if kind == "prefix" else "last"
                    endpoints.writerow([label, codec, block, name, int(scope == "wide"), data[-1],
                                        len(wire), size_read, int(size_read > 0), crc32c(wire)])
            writer.writerow([label, codec, block, len(actual), scope, kind, size, *costs, crc])
            kinds.append(kind)
            verified += len(actual)
            actions += 1
            merged += calls == 2
        check(kinds == menu, f"{label}/{codec}/{block} expected {menu}, received {kinds}")
    check(not stream.read(1), "trailing option data")
    return dict(codec=codec, pos_blocks=blocks, source_blocks=sources, source_rows=donor.count,
                source_rows_sha256=source_hash.hexdigest(), pos_rows_sha256=rows_digest.hexdigest(),
                compact_osp_identity=donor.identity, representations=actions, merged_options=merged,
                verified_pos_rows=verified)


def run(args):
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["suite", "codec", "block", "rows", "span", "kind", "stored", "source", "calls",
                     "combined_source", "combined_calls", "crc32c"])
    with ExitStack() as stack:
        endpoints = None
        if args.endpoints:
            endpoints = csv.writer(stack.enter_context(args.endpoints.open("x")), lineterminator="\n")
            endpoints.writerow(["suite", "codec", "block", "kind", "wide", "hits", "stored", "source", "calls", "crc"])
        pos = Index(args.store / "pos", stack)
        osp = Index(args.store / "osp", stack)
        check(pos.magic == osp.magic == b"RDFIDX05" and pos.count == osp.count, "expected V5 inputs")
        reports = []
        for codec in ["v5", "all"]:
            base = args.export / codec
            with ExitStack() as files, (base / "options").open("rb") as stream:
                donor = Index(base / "osp", files)
                check(donor.adaptive == (codec == "all"), "wrong source encoding")
                reports.append(validate(args.label, osp, pos, donor, stream, writer, codec, endpoints))
        for key in ["source_rows_sha256", "pos_rows_sha256", "source_rows", "source_blocks"]:
            check(reports[0][key] == reports[1][key], "mismatched V5 and adaptive samples")
        receipt = dict(suite=args.label, status="ok", pos_identity=pos.identity,
                       osp_identity=osp.identity, reports=reports)
        args.receipt.write_text(json.dumps(receipt, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    parser.add_argument("export", type=Path)
    parser.add_argument("--label", required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--endpoints", type=Path, help="emit checked single-interval alternatives")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
