"""Generate reverse OSP projections and verify both complete directional substitutions."""

import argparse
from array import array
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
from itertools import groupby
from operator import itemgetter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "yago_demand"))
from demand_inputs import inputs
from demand_model import require
from demand_profile import BASE, BLOCK, SPO, V6, compress, digest, load, reference, save, unpack
from sp2_profile import Index, reference as sp2_reference


SOURCE = BASE.parent / "results/system-yago-v8/profile.json.gz"


def inverse(indices):
    result = array("I", [0]) * len(indices)
    for rank, row in enumerate(indices):
        result[row] = rank
    require(all(result[row] == rank for rank, row in enumerate(indices)), "not a permutation")
    return result


def offsets(indices, block=BLOCK):
    """Eligible exactly when the corresponding other-order row ranks are consecutive and increasing."""
    for i in range(0, len(indices), block):
        count = min(block, len(indices) - i)
        start = indices[i]
        if all(indices[i + k] == start + k for k in range(1, count)):
            yield i // block, start


def intervals(starts, count, block=BLOCK):
    for i, start in starts.items():
        n = min(count - block * i, block)
        require(type(i) is int and type(start) is int and i >= 0 and n > 0 and 0 <= start <= count - n,
                "invalid donor interval")
        yield i, tuple(range(start // block, (start + n - 1) // block + 1))


def links(starts, count, block=BLOCK):
    """Potential raw continuation, permitting any key for a fully authenticated whole-frame rotation."""
    for i, left in starts.items():
        if not i or starts.get(i - 1) != left - block or not left % block:
            continue
        if (i + 1) * block <= count and (left // block + 2) * block <= count:
            yield i


def substitutions(osp, pos, target, starts):
    """Independently rotate the rows of the source stream, retaining native rows at every refusal."""
    logical, projected = sha256(), sha256()
    for rank in range(len(osp)):
        index, delta = divmod(rank, BLOCK)
        native = pos[rank] if target == "pos" else rank
        if index in starts:
            donor = starts[index] + delta
            source = donor if target == "pos" else pos[donor]
        else:
            source = native
        s, p, o = osp[native]
        a, b, c = osp[source]
        require((s, p, o) == (a, b, c), "changed row")
        logical.update(SPO.pack(p, o, s) if target == "pos" else SPO.pack(o, s, p))
        projected.update(SPO.pack(b, c, a) if target == "pos" else SPO.pack(c, a, b))
    require(logical.digest() == projected.digest(), "projected digest")
    return logical.hexdigest()


def workloads(osp, packet):
    questions = {i: pair for i, q in enumerate(packet) if (pair := q.get("intersect", q.get("intersect_count")))
                 and all(order == 1 for order, _, _ in pair)}
    wanted = {(o, s): None for pair in questions.values() for _, s, o in pair}
    plans = {}
    for name, key in (("object", itemgetter(2)), ("prefix", itemgetter(2, 0))):
        def spans():
            n = 0
            for label, group in groupby(osp, key):
                end = n + sum(1 for _ in group)
                span = n // BLOCK, (end + BLOCK - 1) // BLOCK
                if name == "prefix" and label in wanted:
                    wanted[label] = span
                yield span
                n = end
            require(n == len(osp), "reverse coverage")
        plans[name] = compress(spans())
    require(all(wanted.values()) and (not packet or list(questions) == list(range(48, 72))), "changed reverse packet")
    plans["packet"] = [[i, [list(wanted[o, s]) for _, s, o in pair]] for i, pair in questions.items()]
    return plans


def measure(osp, packet, scene, old, expected):
    require(all((c, a, b) < (z, x, y) for (a, b, c), (x, y, z) in zip(osp, osp[1:])), "unsorted OSP")
    pos = sorted(range(len(osp)), key=lambda i: osp[i][1])
    rev = inverse(pos)
    original = dict(offsets(pos))
    reverse = dict(offsets(rev))
    require(dict(intervals(original, len(osp))) == scene.offers, "forward eligibility changed")
    require(set(old["links"]) <= set(links(original, len(osp))), "missing forward seams")
    fingerprints = {role: substitutions(osp, pos, role, starts)
                    for role, starts in (("pos", original), ("osp", reverse))}
    require(all(fingerprints[name] == identity for name, identity in expected.items()), "wrong input stream")
    return dict(rows=len(osp), hashes=fingerprints, pos=list(original.items()), osp=list(reverse.items()),
                predicates=len({p for _, p, _ in osp}), requests=workloads(osp, packet))


def capture(panel, packets, scale, store, scene, profile, ledger):
    if scale != "sp2":
        rows = reference(panel, scale, packets)[1]
        osp = sorted(rows, key=itemgetter(2))
        hashes = ledger["panels"][scale]["target"]["hashes"]
        return measure(osp, load(packets, scale)[1], scene, profile, {k: hashes[k] for k in ("pos", "osp")})
    files, previous, _ = sp2_reference()
    require(set(p.name for p in store.iterdir()) == set(files) and
            all(digest(store / name) == item["sha256"] for name, item in files.items()), "wrong SP²Bench input")
    with ExitStack() as stack:
        source = Index(store / "osp", stack)
        osp = [(s, p, o) for i in range(source.blocks) for o, s, p in source.read(i)]
    return measure(osp, [], scene, profile, {"pos": previous["sha256"]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for operand in ("panel", "packets", "store", "output"):
        parser.add_argument(operand, type=Path)
    args = parser.parse_args()
    ledger = unpack(V6)
    results = {}
    for name, scene, profile in inputs(unpack(SOURCE)):
        current = capture(args.panel, args.packets, name, args.store, scene, profile, ledger)
        results[name] = current
        counts = Counter({role: len(current[role]) for role in ("pos", "osp")})
        print(name, counts, "seams", [len(list(links(dict(current[role]), current["rows"])))
              for role in ("pos", "osp")], flush=True)
    save(args.output, dict(source=digest(SOURCE), cases=results))
