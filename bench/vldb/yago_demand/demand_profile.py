"""Reconstruct anonymous POS requests, donor permissions and scatter order from the pinned YAGO rows."""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import groupby
from operator import itemgetter
from pathlib import Path
import sys

from demand_model import require
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "yago_layout"))
from audit_layout import audit
from audit import unpack
from positive_packets import BASE, SPO, digest, load
from retain import FROZEN, save
from terms import reference
from verify_frames import BLOCK

V6 = BASE.parent / "results/system-yago-v6/ledger.json.gz"


def compress(ranges):
    counts = Counter(ranges)
    return [[a, b, count] for (a, b), count in sorted(counts.items())]


def schedule(osp, pos, packet):
    """Group equal frame intervals, keeping multiplicity. One abstract request per key or packet slot."""
    ordered = {i: contents for i, query in enumerate(packet)
               if (contents := query.get("intersect", query.get("intersect_count")))
               and all(order == 5 for order, _, _ in contents)}
    targets = {(p, o): None for pair in ordered.values() for _, o, p in pair}
    requests = {}
    for name, key in (("predicate", lambda i: osp[i][1]), ("prefix", lambda i: osp[i][1:])):
        def boundaries():
            first = 0
            for label, part in groupby(pos, key):
                stop = first + sum(1 for _ in part)
                blocks = first // BLOCK, (stop + BLOCK - 1) // BLOCK
                if name == "prefix" and label in targets:
                    targets[label] = blocks
                yield blocks
                first = stop
            require(first == len(pos), "incomplete request coverage")
        requests[name] = compress(boundaries())
    require(all(targets.values()), "packet asks for a missing POS prefix")
    requests["packet"] = [[n, [list(targets[p, o]) for _, o, p in pair]] for n, pair in ordered.items()]
    return requests


def profile(osp, pos, packet, intervals, pos_hash):
    """Use strict two-donor, full-block, uniform-key continuations for the bounded candidate."""
    require(len(pos) == len(osp) and sorted(pos) == list(range(len(osp))), "incomplete permutation")
    proof = sha256()
    end_ranks, geometry, direct = [], {}, {}
    for i in range(0, len(pos), BLOCK):
        rank = i // BLOCK
        source = pos[i:i + BLOCK]
        end_ranks.append(max(source))
        for j in source:
            s, p, o = osp[j]
            proof.update(SPO.pack(p, o, s))
        start = source[0]
        if source != list(range(start, start + len(source))):
            continue
        geometry[rank] = start, len(source)
        first, skip = divmod(start, BLOCK)
        begin, end = first * BLOCK, (first + 2) * BLOCK
        if len(source) < BLOCK or not skip or end > len(osp):
            continue
        key = osp[start][1:]
        donors = osp[begin:end]
        if all(row[1:] == key for row in donors) and all(a[0] < b[0] for a, b in zip(donors, donors[1:])):
            direct[rank] = key
    require(geometry == {i: (a, n) for i, a, n, _ in intervals} and proof.hexdigest() == pos_hash,
            "changed eligibility or POS stream")
    physical = [0] * len(end_ranks)
    for location, rank in enumerate(sorted(range(len(end_ranks)), key=end_ranks.__getitem__)):
        physical[rank] = location
    links = [i for i in direct if i - 1 in direct and direct[i - 1] == direct[i]
             and geometry[i - 1][0] + BLOCK == geometry[i][0] and physical[i - 1] + 1 == physical[i]]
    return dict(requests=schedule(osp, pos, packet), direct=sorted(direct), links=links, scatter=physical)


def yago(panel, packets, scale, target):
    rows = reference(panel, scale, packets)[1]
    osp = sorted(rows, key=itemgetter(2))
    pos = sorted(range(len(osp)), key=lambda i: osp[i][1])
    result = profile(osp, pos, load(packets, scale)[1], target["intervals"], target["hashes"]["pos"])
    require(len(result["requests"]["packet"]) == 24, "expected all exact OPS slots")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("panel", "packets", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    original = unpack(V6)
    audit(original)
    results = {}
    for scale in FROZEN:
        results[scale] = yago(args.panel, args.packets, scale, original["panels"][scale]["target"])
        info = results[scale]
        print(scale, len(info["links"]), len(info["direct"]), {k: len(v) for k, v in info["requests"].items()},
              flush=True)
    save(args.output, dict(source=digest(V6), profiles=results))
