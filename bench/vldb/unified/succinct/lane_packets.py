"""A balanced 1M-edge fixture, a marginal-preserving perturbation, and typed oracles."""

from array import array
from bisect import bisect_left
from collections import defaultdict
from hashlib import sha256
from operator import itemgetter
from random import Random
import struct

from evidence import require
from fork_scan_panel import fingerprints, ORDERS
from forest_panel import cases

SYNTHETIC = ("regular", "collision")
SAMPLES = 128
MASK = (1 << 64)-1
RECORD = struct.Struct("<QQQ")


def label(graph, j):
    if graph == "split":
        return 20*(j//4) + 5 + j % 4
    return j+1


def generate(graph, path):
    """Four frequent labels plus six private labels. No parser or dictionary."""
    require(graph in SYNTHETIC, graph)
    rng = Random(271828)
    with path.open("xb") as fp:
        for i in range(100_000):
            codes = [4*(i if i < 2 else rng.randrange(64))+j for j in range(4)]
            if graph == "collision":
                if i == 0:
                    codes[0] = 5
                if i == 1:
                    codes[1] = 0
            rare = 1_000_001+6*i
            ids = [(100_001, label(graph, code)) for code in codes]
            ids += [(100_001+j//3, rare+j) for j in range(6)]
            require(len(set(ids)) == 10, ids)
            fp.write(b"".join(RECORD.pack(i+1, p, o) for p, o in sorted(ids)))


def ordered(graph, path):
    if graph == "split":
        return {i: item[1] for i, item in cases().items()}
    rows = list(RECORD.iter_unpack(path.read_bytes()))
    require(len(rows) == 1_000_000 and all(a < b for a, b in zip(rows, rows[1:])), graph)
    proof = {}
    for slot, order in enumerate(ORDERS):
        n, fold, stamp = fingerprints(sorted(rows, key=itemgetter(*order)))
        proof[slot] = dict(rows=n, fold=fold, sha256=stamp)
    return proof


def patterns(graph):
    subjects, buckets = (500_000, 390) if graph == "split" else (100_000, 64)
    p = subjects+1
    rng = Random(314159)
    requests = []
    for i in range(SAMPLES):
        x, y = rng.sample(range(1, subjects+1), 2)
        j = i % 4
        a, b = rng.sample(range(buckets), 2)
        o = label(graph, 4*a+j)
        same = label(graph, 4*b+j)
        other = label(graph, 4*b+(j+1) % 4)
        if i == 0:
            # Inspect an actual collision in the perturbed graph.
            x, y = 1, 2
            o, same = label(graph, 0), label(graph, 4)
        requests.extend([
            ("active", "count", 0, (x, p), (y, p)),
            ("active", "join", 0, (x, p), (y, p)),
            ("inactive", "count", 0, (x, p+1), (y, p+1)),
            ("active", "scan", 0, (x, p), (0, 0)),
            ("active", "seek", 0, (x, p), (o, 0)),
            ("within", "count", 3, (p, o), (p, same)),
            ("within", "join", 3, (p, o), (p, same)),
            ("cross", "count", 3, (p, o), (p, other)),
            ("cross", "join", 3, (p, o), (p, other)),
            ("frequent", "seek", 3, (p, o), (x, 0)),
        ])
    rng.shuffle(requests)
    return requests


def oracle(graph, path):
    requests = patterns(graph)
    need = defaultdict(dict)
    for _, op, order, a, b in requests:
        need[order][a] = array("Q")
        if op in ("count", "join"):
            need[order][b] = array("Q")
    forward, reverse = need[0], need[3]
    with path.open("rb") as fp:
        while block := fp.read(RECORD.size*(1 << 16)):
            for s, p, o in RECORD.iter_unpack(block):
                if (s, p) in forward:
                    forward[s, p].append(o)
                if (p, o) in reverse:
                    reverse[p, o].append(s)
    for rows in (forward, reverse):
        require(all(all(a < b for a, b in zip(v, v[1:])) for v in rows.values()), "order")
    probes = []
    for group, op, order, a, b in requests:
        left = need[order][a]
        if op in ("join", "count"):
            out = sorted(set(left).intersection(need[order][b]))
        elif op == "seek":
            i = bisect_left(left, b[0])
            out = left[i:i+1]
        else:
            out = left
        fold = 0
        if op != "count":
            for v in out:
                fold = ((fold << 7 | fold >> 57) + v) & MASK
        probes.append((group, op, order, *a, *b, len(out), fold))
    return "\n".join(" ".join(map(str, q)) for q in probes)+"\n"


def checksum(text):
    return sha256(text.encode()).hexdigest()
