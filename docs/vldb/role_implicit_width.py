"""Check the separate hub width sweep from the graph definition and the cut model."""

from argparse import ArgumentParser
from collections import Counter
import gzip
from io import BytesIO
from itertools import product
import json
from pathlib import Path
import struct

from . import role_guard_native as guard, role_implicit as price
from .role_costs import require
from .role_prices import digest


WIDTHS = (7, 16, 17, 31, 32, 33, 63, 64, 65, 127, 128, 129)
IMAGES = ("G-role", "G-joint")
DIRECTIONS = ("Forward", "Reverse")
VARIANTS = ("small", "implicit")
CAPTURE = "883dc8ee26d448a7d5d2fa8ebc9eea85035e46d4d25706762b9394e41ac8b393"


def request(n, policy, arm):
    return dict(predicate=0, left=[[i, 1] for i in range(n, 0, -1)],
                right=[[i, 2] for i in range(499+n, 499, -1)], star=False, projection="Marks",
                policy=policy, positions=True, mask_words=4096, owner_keys=4096, retire=True,
                records=100000, guard=arm)


def graph(n):
    cells = {(i, i) for i in range(1, n+1)} | {(i, 300) for i in range(1, n+1)}
    cells |= {(i, i) for i in range(500, 500+n)} | {(300, i) for i in range(500, 500+n)}
    return b"".join(struct.pack("<QQQ", i, 0, j) for i, j in sorted(cells))


def slots(n):
    if n < 4:
        return 3 if n else 0
    result = 7
    while result < n:
        result *= 2
    return result


def expected(n, policy, arm):
    require(n in WIDTHS and policy in DIRECTIONS and arm in VARIANTS, "unknown width controls")
    size = price.header(n) if arm == "implicit" else price.small.cursor_bytes(n)
    reverse = policy == "Reverse"
    wide = n > 128
    direct = n if wide else 0
    cells = n*n
    events = n*(n+3)
    arrivals = events-n
    vector = 1 << (n-1).bit_length()
    occupied = 16*(n+2+direct)
    capacity = 16*(slots(n+2)+slots(direct))
    setup = 2*sum(i.bit_length() for i in range(1, n))
    lookup = dict(exterior=n if reverse else 2*n, empty=n if reverse else 0, boundary=cells,
                  comparisons=arrivals, exact=0, gap=0, interior=0, issued=cells,
                  owner_slots=2*n, probes=0, setup_comparisons=setup, setup_moves=events, slot_bytes=16)
    return dict(
        mass=str(2*cells), policy=policy, guard=arm, projection="Marks", positions=True, retire=True,
        rank_mask=dict(wide=wide, aliases=0, largest_axis=n,
                       aligned=[80*n+size+occupied, 80*vector+size+capacity]),
        lookup={k: 0 for k in lookup} if wide else lookup,
        selection=dict(left=n, right=n, cells=cells, fallback=False, collisions=0,
                       occupied=80*n, capacity=80*vector, comparisons=2*cells,
                       cursor_extra=size, extra_peak=88*vector),
        tables=dict(peak_bytes=occupied, peak_capacity_bytes=capacity, meeting_probes=0),
        search=dict(events=[0, events] if reverse else [events, 0],
                    starts=[0, n] if reverse else [n, 0], ends=n, pairs=cells, reuse=cells-n,
                    rounds=events, positions=arrivals, seeks=2*n, alias_reads=0, suppressed=0,
                    meetings=0, diagonal="0", peak_records=12*n+4),
        fold=dict(tested=arrivals, rejected=2*n, rows=0, slots=0, credited=0,
                  capacity=0, hits=0, checks=0 if reverse else n))


def differences(trial, observed, predicted, field=""):
    for k, value in predicted.items():
        path = field+k
        if isinstance(value, dict):
            yield from differences(trial, observed[k], value, path+".")
        elif guard.canonical(observed[k]) != guard.canonical(value):
            yield (trial, path, observed[k], value)


def load(root, trials):
    if root.is_file():
        data = gzip.decompress(root.read_bytes())
        answers = json.loads(data)
        require(guard.canonical(answers) == data, "noncanonical answers")
        return {k: guard.canonical(row) for k, row in answers.items()}
    for n in WIDTHS:
        require((root/f"{n}.triples").read_bytes() == graph(n), "different graph")
    for n, image, policy, arm in trials:
        label = f"{n}.{image}.{policy}.{arm}"
        require(guard.canonical(guard.read(root/(label+".json"))) == guard.canonical(request(n, policy, arm)),
                ("unexpected controls", label))
    return {p.name: p.read_bytes() for p in root.glob("*.answer")}


def encode(answers):
    plain = {k: json.loads(b) for k, b in answers.items()}
    require(all(guard.canonical(plain[k]) == v for k, v in answers.items()), "lossy re-encoding")
    output = BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=output, compresslevel=9, mtime=0) as stream:
        stream.write(guard.canonical(plain))
    return output.getvalue()


def audit(root, pack=None):
    return replay(root, pack, VARIANTS, expected, CAPTURE)


def replay(root, pack, variants, oracle, digest_pin):
    """Compare one registered pair of arms at all twelve dispatch widths."""
    trials = list(product(WIDTHS, IMAGES, DIRECTIONS, variants))
    expected_files = {f"{n}.{image}.{direction}.{arm}.answer" for n, image, direction, arm in trials}
    answers = load(root, trials)
    require(set(answers) == expected_files, "width coverage")
    pins = {}
    costs = {}
    first = None
    for n, image, policy, arm in trials:
        label = f"{n}.{image}.{policy}.{arm}"
        raw = answers[label+".answer"]
        pins[label] = digest(raw)
        row = json.loads(raw)
        mismatch = list(differences(label, row, oracle(n, policy, arm)))
        require(not mismatch, mismatch[:3])
        normalized = {k: v for k, v in row.items() if k not in ("guard", "ns", "open_ns")}
        for key, field in (("selection", "cursor_extra"), ("selection", "extra_peak"),
                           ("rank_mask", "aligned"), ("prepare", "ns")):
            del normalized[key][field]
        if arm == variants[0]:
            first = guard.canonical(normalized)
        else:
            require(guard.canonical(normalized) == first, ("changed physical traffic", label))
        costs.setdefault(arm, Counter()).update(n=1, mass=int(row["mass"]),
                                                records=row["search"]["peak_records"])
    report = dict(attempts=len(pins), totals=costs, answers=digest(guard.canonical(pins)))
    if root.is_file() or pack:
        require(report["answers"] == digest_pin, "different registered observations")
    if pack:
        require(root.is_dir(), "pack a raw directory only")
        data = encode(answers)
        with pack.open("xb") as stream:
            stream.write(data)
        require(load(pack, trials) == answers and
                replay(pack, None, variants, oracle, digest_pin) == report, "archive changed answers")
    return report


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--pack", type=Path)
    print(json.dumps(audit(**vars(p.parse_args())), indent=2, sort_keys=True))
