"""Check synthetic or replacement graph qualifications without timing a solver."""

import argparse
from collections import defaultdict
from contextlib import ExitStack
from fractions import Fraction
from itertools import groupby
from pathlib import Path
from struct import pack, unpack_from
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oracle


POLICIES = ("S", "O", "CS", "CO")
HEADER = "pass case mode policy flip layout ns bits work calls peak reads labels degrees opt"


def check(value, message):
    if not value:
        raise ValueError(message)


def records(stack, path, columns, numeric=True):
    source = stack.enter_context(path.open(encoding="ascii"))
    check(source.readline().rstrip("\n") == columns.replace(" ", "\t"), "header")
    width = len(columns.split())

    def rows():
        for line in source:
            fields = line.rstrip("\n").split("\t")
            check(len(fields) == width, "field count")
            if numeric:
                check(all(v.isdecimal() for v in fields), "unsigned integers")
                yield tuple(map(int, fields))
            else:
                yield tuple(fields)

    return rows()


def panels(edges, centers):
    for name in POLICIES:
        if name.startswith("C"):
            if not centers:
                continue
            anchors = []
            for extreme in (min, max):
                v = extreme(centers)
                x = extreme(x for x, y in edges if x != v and y == v)
                y = extreme(y for x, y in edges if y != v and x == v)
                anchors.extend([(x, v), (v, y)] if name == "CS" else [(v, y), (x, v)])
        else:
            order = edges if name == "S" else sorted(edges, key=lambda e: e[::-1])
            anchors = [order[(len(edges) - 1) * j // 3] for j in range(4)]
        pairs = [(x, y) for x, _ in anchors for _, y in anchors]
        if name.endswith("O"):
            pairs = [pairs[4 * col + row] for row in range(4) for col in range(4)]
        yield pairs + anchors


def transpose(edges):
    return [(y, x) for x, y in edges]


def mask(edges, pairs):
    # Seed DFS with outgoing neighbors. A zero-hop arrival never counts.
    adj = defaultdict(set)
    for x, y in edges:
        adj[x].add(y)
    reached = {}
    for root, _ in pairs:
        if root not in reached:
            todo = list(adj[root])
            seen = set()
            while todo:
                v = todo.pop()
                if v not in seen:
                    seen.add(v)
                    todo.extend(adj[v] - seen)
            reached[root] = seen
    return sum((y in reached[x]) << i for i, (x, y) in enumerate(pairs))


def panel_audit(audit, case, policy, flip, truth, bridge):
    for layout in range(3):
        rows = []
        for mode in range(12):
            row = next(audit, ())
            check(row[:8] == (0, case, mode, policy, flip, layout, 0, truth),
                  f"job or answer mismatch at {(case, policy, flip, layout, mode)}")
            check(row[10] > 0, "missing peak")
            rows.append(row[7:])
        if not layout:
            reference = rows
        check(rows == reference, "layout-dependent counters")
    work = [row[1] for row in reference]
    opt = [row[-1] for row in reference]
    check(0 < opt[6] == opt[7] <= opt[4] == opt[5], "oracle relation")
    check(opt[:4] + opt[8:] == [0] * 8, "unexpected oracle")
    check(all(opt[m] <= work[m] <= 2 * opt[m] for m in range(4, 8)), "bound")
    check(work[5] <= work[4] and work[6] == work[7] <= work[4] and work[8] <= work[0],
          "work ordering")
    if bridge:
        check(reference[9:] == [(*reference[7][:-1], 0)] * 3, "fallback")
    else:
        check(work[9:] == [0, 0, 0], "shortcut")
    return reference


def audit_graphs(source, site, audit_file, exhaustive):
    bridge = (site / "bridge.idx").read_bytes()
    magic, n = unpack_from("<8sQ", bridge)
    check(magic == b"BRIDGE01" and 1 <= n <= 7777, "sidecar format")
    offset = 16 + 16 * n
    flags = bytearray()
    reference = {}
    with ExitStack() as stack:
        data = records(stack, source, "case subject object")
        sizes = records(stack, site / "sizes.tsv", "case n size maps rows")
        roster = records(stack, site / "roster.tsv", "case predicate policy view pos x y", False)
        audit = records(stack, audit_file, HEADER)
        for case, group in groupby(data, lambda row: row[0]):
            check(case == len(flags) < n, "case order")
            raw = [(x, y) for _, x, y in group]
            check(0 < len(raw) <= 65536 and raw == sorted(set(raw)), "input order")
            subjects = {x for x, _ in raw}
            objects = {y for _, y in raw}
            check(max(max(subjects), max(objects)) < 1 << 64, "term range")
            centers = {x for x, y in raw if x != y} & {y for x, y in raw if x != y}
            flags.append(bool(centers))
            check(unpack_from("<QQ", bridge, 16 + 16 * case) == (case, offset), "directory")
            s = {x: i for i, x in enumerate(sorted(subjects))}
            o = {y: i for i, y in enumerate(sorted(objects))}
            for v in sorted(centers):
                check(bridge[offset:offset + 8] == pack("<II", s[v], o[v]), "bridge ranks")
                offset += 8
            row = next(sizes, ())
            check(row[:3] == (case, len(centers), 8 * len(centers))
                  and row[3] > 0 and row[4] == len(raw), "case counts")
            for p, original in enumerate(panels(raw, centers)):
                for f, view in enumerate("GT"):
                    pairs = transpose(original) if f else original
                    edges = transpose(raw) if f else raw
                    for i, (x, y) in enumerate(pairs):
                        expected = (case, case, POLICIES[p], view, i, x, y)
                        check(next(roster, None) == tuple(map(str, expected)), "roster mismatch")
                    truth = mask(edges, pairs)
                    rows = panel_audit(audit, case, p, f, truth, bool(centers))
                    if exhaustive:
                        work = [row[1] for row in rows]
                        opt = [row[-1] for row in rows]
                        check(oracle.costs(edges, pairs, centers) == (work, opt),
                              f"independent cost mismatch at {(case, p, f)}")
                    if f:
                        left = reference[case, p, 0]
                        check(truth == left[0][0] and rows[0][1] == left[1][1]
                              and rows[1][1] == left[0][1], "transpose")
                    reference[case, p, f] = rows
        for stream in (sizes, roster, audit):
            check(next(stream, None) is None, "trailing records")
    check(len(flags) == n and offset == len(bridge), "sidecar length")
    check(len(reference) == 4 * (n + sum(flags)), "panel count")
    return bytes(flags), reference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("site", type=Path)
    parser.add_argument("audit", type=Path)
    parser.add_argument("--enumerate", action="store_true",
                        help="independent exhaustive cost check for small graphs")
    args = parser.parse_args()
    flags, rows = audit_graphs(args.source, args.site, args.audit, args.enumerate)
    hits = sum(row[0][0].bit_count() for row in rows.values())
    print(f"{len(flags)} cases, {sum(flags)} eligible, {len(rows)} panels, "
          f"{hits}/{20 * len(rows)} positive, {36 * len(rows)} solves")
    print("mode\twork\topt\tmax_ratio")
    for m in range(4, 8):
        values = [(row[m][1], row[m][-1]) for row in rows.values()]
        print(m, sum(x for x, _ in values), sum(y for _, y in values),
              max(Fraction(x, y) for x, y in values), sep="\t")
    if args.enumerate:
        print("Independent online work and exact prefix optima agree")


if __name__ == "__main__":
    main()
