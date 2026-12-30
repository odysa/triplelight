"""Independent finite fiber oracle. No Gale–Ryser cuts, SCCs or incumbent.
Each feasible matrix is enumerated explicitly, including sorted displacements.
"""
import itertools as it
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import hashlib
import json
import subprocess


def need(ok, why):
    if not ok:
        raise ValueError(why)


def bits(n):
    return (n - 1).bit_length()


def gamma(n):
    s = format(n, "b")
    return "0" * (len(s) - 1) + s


def put(x, w):
    if not w:
        need(x == 0, "zero-width code")
        return ""
    result = format(x, f"0{w}b")
    need(len(result) == w, "fixed-width code overflow")
    return result


def margins(counts):
    m = len(counts)
    # The small oracle gives each present label its own dense ID.
    gaps = "".join(gamma(1) for _ in counts)
    absolute = "".join(put(i, bits(m)) for i in range(m))
    prefix = gamma(m) + ("0" + gaps if len(gaps) <= len(absolute) else "1" + absolute)
    if sum(counts) > m:
        prefix += "".join(gamma(c) for c in counts[:-1])
    return len(prefix)


def classify(assignments, labels, weights):
    uniform = len(set(weights)) == 1
    if len(assignments) == 1:
        return 0 if uniform else 2
    if uniform:
        return 1
    words = {tuple(labels[mask] for mask in rows) for rows in assignments}
    if len(words) == 1:
        return 3
    totals = {tuple(tuple(map(sum, zip(*row))) for row in word) for word in words}
    return 4 if len(totals) == 1 else 5


def feasible(r, g, members):
    # Filtering to nondecreasing row sizes loses no margin types. Row
    # permutation preserves the tests. All ordered column keys are retained.
    groups = defaultdict(list)
    for rows in it.product(range(1, 1 << g), repeat=r):
        degrees = tuple(map(int.bit_count, rows))
        if sorted(degrees) != list(degrees):
            continue
        counts = tuple(sum(mask >> key & 1 for mask in rows) for key in range(g))
        if min(counts):
            groups[degrees, counts].append(rows)
    for (degrees, counts), assignments in groups.items():
        support = []
        mobile = 0
        id_bits = 0
        # Direct supports from every feasible assignment. These also
        # determine the exact lengths of the modeled residual codes.
        for mask, choices in zip(assignments[0], zip(*assignments)):
            possible = set.union(*(set(members[k]) for k in choices))
            forced = set.intersection(*(set(members[k]) for k in choices))
            variable = sorted(possible - forced)
            if not variable:
                continue
            selected = sorted(set(members[mask]) - forced)
            within = sorted(g for g in possible if variable[0] <= g <= variable[-1])
            fixed_inside = sorted(g for g in within if g in forced)
            actual = [g for g in members[mask] if g in within]
            use = selected if len(selected)*2 <= len(variable) else sorted(set(variable) - set(selected))
            ids = "".join(put(variable.index(g), bits(len(variable))) for g in use)
            mobile += len(selected)
            id_bits += len(ids)
            need(len(actual) == len(selected)+len(fixed_inside), "span length")
            support.append((within, actual, len(ids)))
        yield degrees, counts, assignments, support, mobile, id_bits


def example(g, mask):
    # All binary colorings in the first coordinate. The independent rotated
    # second component includes a third color and a 300-million degree.
    return tuple((2 * (mask >> i & 1),
                  (0, 7, 300_000_000)[((mask >> ((i+1) % g) & 1) + i + mask) % 3])
                 for i in range(g))


def test(binary):
    counts = Counter()
    classes = [0]*6
    token = hashlib.sha256()
    dims = list(it.product(range(1, 5), repeat=2)) + [(2,5),(2,6),(3,5),(5,3),(6,2)]
    examples = {}
    for r,g in dims:
        members = [tuple(i for i in range(g) if mask >> i & 1) for mask in range(1 << g)]
        assignments = list(feasible(r, g, members))
        counts["margins"] += len(assignments)
        counts["matrices"] += sum(len(cases[2]) for cases in assignments)
        for mask in range(1 << g):
            vector = example(g, mask)
            profiles = (tuple((a,) for a,_ in vector), tuple((b,) for _,b in vector), vector)
            symbols = [tuple(tuple(v[j] for j in row) for row in members) for v in profiles]
            lines = []
            expected = []
            for d, c, cases, support, mobile, id_bits in assignments:
                kinds = [classify(cases, l, w) for l, w in zip(symbols, profiles)]
                need((kinds[2] <= 3) == (max(kinds[:2]) <= 3), "vector product")
                prices = []
                for profile, w in enumerate(profiles):
                    cost = 0
                    for keys, actual, limit in support:
                        colors = sorted({w[g] for g in keys})
                        code = "".join(put(colors.index(w[g]), bits(len(colors))) for g in actual)
                        cost += min(len(code), limit)
                    prices.append(cost)
                    kind = kinds[profile]
                    classes[kind] += 1
                    if kind in (3, 4) and kind not in examples:
                        examples[kind] = dict(weights=w, degrees=d, counts=c,
                                              assignments=[[members[k] for k in case] for case in cases])
                expected.append((*kinds, len(support), mobile, margins(c), id_bits, *prices))
                payload = [r, g, *d]
                for n, pair in zip(c, vector):
                    payload.extend([n, *pair])
                lines.append(" ".join(map(str, payload)))
            result = subprocess.run([binary, "tiny"], input="\n".join(lines)+"\n",
                                    text=True, check=True, stdout=subprocess.PIPE)
            actual = result.stdout.splitlines()
            for line, ref, answer in zip(lines, expected, actual, strict=True):
                need(tuple(map(int, answer.split())) == ref, (line, ref, answer))
            counts["joint_inputs"] += len(expected)
            token.update(result.stdout.encode("ascii"))
    need(all(classes), "untested classification")
    return dict(**counts, classes=classes, dimensions=dims, sha256=token.hexdigest(), examples=examples)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("binary", type=Path)
    print(json.dumps(test(ap.parse_args().binary.resolve(strict=True)), indent=2, sort_keys=True))
