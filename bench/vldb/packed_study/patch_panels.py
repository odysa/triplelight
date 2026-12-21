#!/usr/bin/env python3
"""Run the predeclared gap-list comparison without exporting any graph keys."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import gzip
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from donor_oracle import ID, Index, REFERENCE, ROW, compare, inventory, ordered, require
import donor_pairs
import donor_prefixes
from patch_graphs import DATA

PREFIX_VERSION = "packed-patch-prefix-v1"
PAIR_VERSION = "packed-patch-pairs-v1"
COMMON = dict(TL_PACKED_DONOR="run", TL_PACKED_BOUNDARY="partial")
PREFIXES = {
    "A": ("A", dict(TL_PACKED_BOUNDARY="partial")),
    "AS": ("AS", COMMON),
    "AS-rank": ("AS", dict(COMMON, TL_PACKED_CERTIFICATE="ends")),
    "AS-patch": ("AS", dict(COMMON, TL_PACKED_CERTIFICATE="patches")),
}
PAIRS = {"A-cursor": ("A", {}), "AS-cursor": ("AS", {}), **{
    name.replace(store, store + "-" + policy, 1):
        (store, dict(donor_prefixes.config("stream", name, PREFIXES), TL_PACKED_TAIL=policy))
    for name, (store, _) in PREFIXES.items() for policy in ("stream", "reuse")}}
GRAPHS = [("sp2", "AS")] + [(graph, cell) for graph in DATA for cell in ("AS", "AS0")]


def geometry(pos, plain):
    full, direct, borrowed = set(), set(), set()
    layout, minimum = Counter(), None
    labels, assignments = {}, defaultdict(list)
    digest = sha256()
    degree = Counter()
    for i in range(pos.blocks):
        rows = pos.read(i)
        require(plain.read(i) == rows, "POS content mismatch")
        for row in rows:
            digest.update(ROW.pack(*row))
        keys = Counter(row[:2] for row in rows)
        degree.update(keys)
        for key in keys:
            if len(keys) == 1:
                assignments[key].append(i)
        if pos.entry(i)[4] & 0xffffffff != REFERENCE.size:
            continue
        borrowed.update(keys)
        at, skip, _, size, _, second, _ = REFERENCE.unpack_from(pos.data, pos.offsets[i])
        layout.update(references=1, singles=int(not second), raw_bytes=size+second)
        if len(rows) != 256 or len(keys) != 1:
            continue
        key = rows[0][:2]
        full.add(key)
        layout["complete"] += 1
        if ordered(pos.osp, at, key) and (not second or ordered(pos.osp, at + size, key)):
            direct.add(key)
        prev = plain.entry(i-1) if i else None
        if (prev and prev[:2] == key and
                all(row[2] == prev[2]+k for k, row in enumerate(rows, 1))):
            layout["tight"] += 1
            labels[i] = "dense"
            continue
        jumps = [b[2]-a[2]-1 for a, b in zip(rows, rows[1:]) if b[2] != a[2]+1]
        minimum = len(jumps) if minimum is None else min(minimum, len(jumps))
        if len(jumps) <= 8 and max(jumps, default=0) <= 65535:
            layout["patch"] += 1
            labels[i] = "patch"
    stats = dict(layout, minimum_exceptions=minimum, full_keys=len(full), keys=len(degree))
    return degree, full, direct, borrowed, labels, assignments, stats, digest.hexdigest()


def oracle(rank_labels, ranks, slots, patches):
    """Simulate immutable first-writer slots in the actual native key order."""
    result, marked = Counter(), {}
    for rank in ranks:
        tag = rank_labels.get(rank)
        if tag == "patch" and patches:
            start = ((rank * 0x9e3779b9) >> 24) & 255
            for offset in range(8):
                slot = (start+offset) % 256
                if slot not in slots:
                    slots.add(slot)
                    break
            else:
                result["collision"] += 1
                continue
        elif tag != "dense":
            continue
        marked[rank] = tag
        result[tag+".published"] += 1
    hits = set()
    for order in (ranks, reversed(ranks)):
        for rank in order:
            if rank not in marked:
                break
            hits.add(rank)
    for rank in hits:
        result[marked[rank]+".reused"] += 1
    return result


def describe(stores, graph, cell):
    files = {label: inventory(path) for label, path in stores.items()}
    compare(files["A"], files["AS"])
    with ExitStack() as stack:
        pos, plain, spo = (Index(path, stack) for path in
                           (stores["AS"]/"pos", stores["A"]/"pos", stores["A"]/"spo"))
        require(pos.adaptive and pos.projected and plain.adaptive and not plain.projected and
                pos.count == plain.count == spo.count, "incompatible stores")
        degree, full, direct, borrowed, labels, frames, stats, digest = geometry(pos, plain)
        if graph == "sp2":
            prefixes, pairs = sorted(borrowed), sorted(direct)
        else:
            prefixes = pairs = sorted(degree, key=lambda k: (k not in full, -degree[k], k))[:23]
        require(len(pairs) == 23, "incomplete pair panel")
        answers = {key: bytearray() for key in prefixes}
        for i in range(spo.blocks):
            for s, p, o in spo.read(i):
                if (p, o) in answers:
                    answers[p, o].extend(ID.pack(s))
        seen = Counter()
        for i in range(plain.blocks):
            for p, o, s in plain.read(i):
                key = p, o
                if key in answers:
                    require(ID.unpack_from(answers[key], seen[key])[0] == s, "SPO mismatch")
                    seen[key] += 8
        cases, slots, paired = [], set(), set(pairs)
        for key, data in answers.items():
            require(seen[key] == len(data) == degree[key]*8, "wrong prefix degree")
            cases.append(dict(rows=degree[key], sha256=sha256(data).hexdigest(), pair=key in paired,
                              dense=oracle(labels, frames[key], set(), False),
                              patches=oracle(labels, frames[key], slots, True)))
        return answers, pairs, dict(graph=graph, cell=cell, triples=pos.count, files=files,
                                    pos_rows_sha256=digest, geometry=stats, cases=cases)


def run(args):
    args.output.mkdir()
    for graph, cell in GRAPHS:
        base = args.sp2 if graph == "sp2" else args.holdouts/graph
        stores = {"A": base/"A", "AS": base/cell}
        print(graph, cell, args.mode, flush=True)
        answers, keys, reference = describe(stores, graph, cell)
        path = args.output/f"{graph}-{cell}.jsonl.gz"
        with gzip.open(path, "xt", compresslevel=3) as out, tempfile.TemporaryDirectory() as scratch:
            def emit(record):
                print(json.dumps(record, separators=(",", ":")), file=out)

            if args.mode == "prefixes":
                donor_prefixes.measure(args.release, stores, emit, PREFIXES, PREFIX_VERSION,
                                       answers, reference)
            else:
                queries, ref = donor_pairs.pair_tasks(args.release, stores, answers, keys, reference)
                donor_pairs.measure(args.release, stores, Path(scratch), emit, PAIRS, PAIR_VERSION,
                                    queries, dict(ref, graph=graph, cell=cell))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prefixes", "pairs"))
    for name in ("release", "sp2", "holdouts", "output"):
        parser.add_argument(name, type=Path)
    run(parser.parse_args())
