"""Regenerate two positive three-pattern workloads directly from the pinned rows, without storing terms."""

import argparse
from array import array
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
from itertools import groupby
from pathlib import Path
import struct

from route_layout import Layout, require
from route_requests import MAX_CALL, separate, validate
from duplex_inputs import records
from duplex_profiles import BLOCK, Index, sp2_reference
from demand_profile import BASE, SPO, digest, reference, save, unpack

SOURCE = BASE.parent / "results/system-yago-v9/profile.json.gz"
PAIR = struct.Struct("<II")


def spans(order, key):
    endpoints = [array("I", [0]) * len(order) for _ in range(2)]
    cursor = 0
    for _, group in groupby(order, key):
        part = list(group)
        a, b = cursor // BLOCK, (cursor + len(part) + BLOCK - 1) // BLOCK
        for i in part:
            endpoints[0][i] = a
            endpoints[1][i] = b
        cursor += len(part)
    require(cursor == len(order), "dataset partition")
    return endpoints


def pairs(rows, family):
    if family == "mirror":
        for i in range(len(rows)):
            yield i, i
        return
    require(family == "next", "bad family")
    for _, group in groupby(range(len(rows)), lambda x: rows[x][0]):
        ordered = sorted(group, key=lambda i: rows[i][2])
        if rows[ordered[0]][2] == rows[ordered[-1]][2]:
            continue
        offset = 0
        for _, part in groupby(ordered, lambda i: rows[i][2]):
            block = list(part)
            offset += len(block)
            j = ordered[offset % len(ordered)]
            for i in block:
                yield i, j


def support(layout, requests):
    stats = Counter()
    for (a, b, c, d, _, _), count in requests.items():
        asks = range(a, b), range(c, d)
        active = partial = covered = False
        for r, ranks in enumerate(asks):
            for i in ranks:
                donors = layout.offers[r].get(i)
                if donors:
                    active = True
                    partial |= any(j in asks[1 - r] for j in donors)
                    covered |= all(j in asks[1 - r] for j in donors)
        for name, enabled in (("active", active), ("overlap", partial), ("covered", covered)):
            stats[name] += count * enabled
    return dict(stats)


def capture(profile, rows):
    require(all(a < b for a, b in zip(rows, rows[1:])), "bad input order")
    layout = Layout(profile.lengths, profile.offers)
    osp = sorted(range(len(rows)), key=lambda i: rows[i][2])
    pos = sorted(osp, key=lambda i: rows[i][1])
    source = profile.profiles[1]
    for role, order in (("pos", pos), ("osp", osp)):
        proof = sha256()
        for i in order:
            s, p, o = rows[i]
            proof.update(SPO.pack(p, o, s) if role == "pos" else SPO.pack(o, s, p))
        require(proof.hexdigest() == source["hashes"][role], "role differs from verified V9 input")
    x, y = spans(osp, lambda i: rows[i][2])
    c, d = spans(osp, lambda i: (rows[i][2], rows[i][0]))
    a, b = spans(pos, lambda i: rows[i][1:])
    del osp, pos
    result = {}
    for family in ("mirror", "next"):
        tally = Counter()
        trace = sha256()
        for i, j in pairs(rows, family):
            require(rows[i][0] == rows[j][0] and (rows[i][2] == rows[j][2]) == (family == "mirror"),
                    "missing direct witness")
            trace.update(PAIR.pack(i, j))
            tally[a[i], b[i], c[j], d[j], x[i], y[i]] += 1
        ranges = list(separate(layout, ((*key, w) for key, w in tally.items()), both="union", call=MAX_CALL))
        packet = dict(anchors=tally.total(), distinct=len(tally), trace=trace.hexdigest(),
                      support=support(layout, tally), ranges=ranges)
        validate(layout, packet)
        result[family] = packet
    return result


def dataset(label, panel, packets, store):
    if label != "sp2":
        return reference(panel, label, packets)[1]
    files, _, _ = sp2_reference()
    require(set(p.name for p in store.iterdir()) == set(files) and
            all(digest(store / f) == v["sha256"] for f, v in files.items()), "changed SP²Bench A")
    with ExitStack() as stack:
        source = Index(store / "osp", stack)
        return sorted((s, p, o) for i in range(source.blocks) for o, s, p in source.read(i))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("panel", "packets", "store", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    evidence = {}
    for label, profile in records(unpack(SOURCE)):
        current = capture(profile, dataset(label, args.panel, args.packets, args.store))
        evidence[label] = current
        for name, data in current.items():
            print(label, name, data["anchors"], data["distinct"], data["support"], len(data["ranges"]), flush=True)
    save(args.output, dict(source=digest(SOURCE), cases=evidence))
