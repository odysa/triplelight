"""Optional independent degree-only census. Reading the large references is explicit."""
from collections import Counter
from hashlib import sha256
from math import prod
from mmap import ACCESS_READ, mmap
from pathlib import Path
from struct import Struct
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from facts import CASES, PIN, evidence, load, require, summary

HEAD, ROOT, LENGTH = Struct("<8s64sII"), Struct("<II"), Struct("<I")


def census(view, family, sha, map_sha):
    require(sha256(view).hexdigest() == sha, "wrong posting file")
    magic, source, p, roots = HEAD.unpack_from(view)
    require((magic, source.decode(), p) == (b"TLFOPT01", map_sha, family), "wrong header")
    pos, last = HEAD.size, 0
    default = (1, 0, 0, 0) if family == 17 else (0, 0, 0)
    histogram = Counter()
    for _ in range(roots):
        key, value = ROOT.unpack_from(view, pos)
        pos += ROOT.size
        if key <= last:
            raise ValueError("root order")
        last = key
        if value == 0xffffffff:
            lengths = []
            for _ in default:
                n, = LENGTH.unpack_from(view, pos)
                pos += 4 * (n + 1)
                lengths.append(n)
            shape = tuple(lengths)
        else:
            require(bool(value) == (family == 17), "inline posting")
            shape = default
        histogram[shape] += 1
    require(pos == len(view), "unconsumed posting bytes")
    return [[*key, count] for key, count in sorted(histogram.items())]


def scan(folder, f):
    result = {"reference": PIN}
    for p in [17, 31]:
        name = f"P{p}.ref"
        with (folder / name).open("rb") as raw, mmap(raw.fileno(), 0, access=ACCESS_READ) as data:
            result[str(p)] = census(data, p, f["pins"][name], f["info"]["codes_sha256"])
    return result


def mass(rows, case):
    """Contribution of one root, including the semantic-binding mask."""
    if case == "373":
        return max(1, prod(rows)), int(all(rows))
    a, b, c, d = rows
    if case == "186":
        return (a * max(1, d)) ** 2, int(d > 0)
    factor = max(1, a * b) if case == "185" else max(1, b)
    return a * factor * max(1, c), int(b > 0) + 2 * int(c > 0)


def check(document, f):
    expected = summary(f)["cases"]
    require(document["reference"] == PIN and set(document) == {"reference", "17", "31"},
            "wrong reference")
    for p, labels in [(17, [17, 3761, 3793, 1549]), (31, [106, 1449, 646])]:
        entries = document[str(p)]
        prior = []
        for *v, count in entries:
            require(len(v) == len(labels) and type(count) is int and count > 0 and v > prior
                    and all(type(x) is int and 0 <= x <= (1 << 20) for x in v), "degree bin")
            require(v[0] > 0 if p == 17 else all(v) or not any(v), "bad grouped miss")
            prior = v
        require(sum(row[-1] for row in entries) == f["roots"][p], "root aggregate")
        for i, predicate in enumerate(labels):
            require(sum(row[i] * row[-1] for row in entries) == f["sums"][predicate],
                    "wrong participating edge count")
    people = document["31"]
    require(sum(r[-1] for r in people if all(r)) == f["masks"][7], "full human matches")
    for k in CASES:
        entries = document["31" if k == "373" else "17"]
        bins = [0] * (2 if k in ("186", "373") else 4)
        largest = 0
        for *shape, count in entries:
            size, mask = mass(shape, k)
            largest = max(largest, size)
            bins[mask] += size * count
        require(bins == expected[k]["rows_by_arm_mask"] and largest == expected[k]["max_block"],
                "wrong row mass or largest block for opts/" + k)

    # Additional identities from a second summation over independent roles.
    h = document["17"]
    off = sum(a * (a - 1) * b * max(1, c) * r for a, b, c, _, r in h)
    require(off == expected["185"]["rows"] - expected["187"]["rows"], "alias mismatch")
    return dict(roots_with_3761=sum(r for _, b, _, _, r in h if b),
                roots_with_3793=sum(r for _, _, c, _, r in h if c),
                roots_with_1549=sum(r for _, _, _, d, r in h if d),
                a_at_3761=sum(a*r for a, b, _, _, r in h if b),
                distinct_x2_x3_185=off,
                distinct_x2_x3_186=sum(a*(a-1)*max(1,d)**2*r for a, _, _, d, r in h),
                distinct_x4_x5_186=sum(a*a*d*(d-1)*r for a, _, _, d, r in h))


if __name__ == "__main__":
    f = evidence()
    if len(sys.argv) == 3 and sys.argv[1] == "scan":
        data = scan(Path(sys.argv[2]), f)
        check(data, f)
        print(json.dumps(data, separators=(",", ":")))
    elif len(sys.argv) == 3 and sys.argv[1] == "check":
        print(json.dumps(check(load(Path(sys.argv[2])), f), sort_keys=True))
    else:
        raise SystemExit("degrees.py scan REFERENCE_DIR | check DEGREES_JSON")
