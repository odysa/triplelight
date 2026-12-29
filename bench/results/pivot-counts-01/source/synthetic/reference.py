"""Independent standard-library TLGRAM01 model for the finite external-builder fixtures.

Use expected(graph, threshold, mib, manifest_sha256_bytes) as an offline
oracle. A graph exposes raw (s,p,o) strings and pairs of (role,iri) arms.
Literal test terms have their complete N-Triples spelling. The model
assumes the pinned external builder's ordering on these terms.
"""

from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path
from struct import pack
from types import SimpleNamespace
import argparse
import json
import sys


def require(value, message):
    if not value:
        raise ValueError(message)


def uleb(n):
    require(0 <= n < 1 << 128, "integer outside u128")
    out = bytearray()
    while n >= 128:
        n, rem = divmod(n, 128)
        out.append(128 + rem)
    out.append(n)
    return out


def dictionary(rows):
    def spell(t):
        return t if t.startswith('"') else "<" + t + ">"
    tokens = sorted({v for row in rows for v in row}, key=spell)
    return {v: ((3 if v.startswith('"') else 1) << 60) + i for i, v in enumerate(tokens)}


def expected(graph, threshold, mib, identity):
    require(type(threshold) is int and 0 <= threshold <= 32768 and
            type(mib) is int and 1 <= mib <= 4096, "invalid configuration")
    require(len(identity) == 32, "manifest identity")
    rows = set(graph.raw)
    ids = dictionary(rows)
    counts = Counter(p for _, p, _ in rows)
    labels = sorted(counts, key=lambda p: (-counts[p], ids[p]))
    require(len(labels) <= 16384, "full predicate census required")
    tracked = [[ids[p], counts[p]] for p in labels]
    features = list(product(labels, ("out", "in")))
    width = len(features)
    # Build a separate inverted map first. Neither assignment of pivot
    # ordinals nor computation of pair products depends on requested pairs.
    postings = defaultdict(Counter)
    pivots = Counter()
    for s, p, o in rows:
        postings[p, "out"][s] += 1
        postings[p, "in"][o] += 1
    for column in postings.values():
        pivots.update(column.keys())
    later = sorted((x for x, n in pivots.items() if 0 < threshold < n), key=ids.__getitem__)
    deferred = {x: i for i, x in enumerate(later, 1)}
    header = pack("<8s32sQHHHQ", b"TLGRAM01", identity, len(rows), threshold, mib,
                  len(labels), len(deferred))
    body = bytearray(header)
    for idx, freq in tracked:
        body.extend(pack("<QQ", idx, freq))
    byte_count = 0
    for feature in features:
        column = postings[feature]
        body.extend(uleb(sum(n*n for n in column.values())))
        start, previous = len(body), 0
        for row, n in sorted((deferred[x], n) for x, n in column.items() if x in deferred):
            body.extend(uleb(2*(row-previous) - int(n == 1)))
            if n != 1:
                body.extend(uleb(n))
            previous = row
        byte_count += len(body) - start
        body.append(0)

    def dot(a, b, include_deferred=True):
        x, y = postings.get(a, {}), postings.get(b, {})
        if len(x) > len(y):
            x, y = y, x
        return sum(n*y.get(p, 0) for p, n in x.items()
                   if include_deferred or p not in deferred)

    strict = []
    for j, i in combinations(range(width), 2):
        value = dot(features[i], features[j], False)
        if value:
            strict.append((i*width + j, value))
    body.extend(uleb(len(strict)))
    previous = 0
    for key, value in sorted(strict):
        body.extend(uleb(key - previous))
        body.extend(uleb(value))
        previous = key
    sidecar = bytes(body) + sha256(body).digest()
    all_pairs = sum(n*(n-1)//2 for n in pivots.values())
    skipped_pairs = sum(pivots[x]*(pivots[x]-1)//2 for x in later)
    build = dict(kind="gram", triples=len(rows), complete=True, tracked=tracked,
                 threshold=threshold, core_mib=mib, file_bytes=len(sidecar),
                 scanned_spo=len(rows), scanned_osp=len(rows), examined_predicates=len(labels),
                 peak_touched_features=max(pivots.values(), default=0), pivots=len(pivots),
                 diagonal_products=sum(pivots.values()), explicit_pairs=all_pairs-skipped_pairs,
                 deferred_pairs=skipped_pairs, deferred_pivots=len(later),
                 deferred_features=sum(pivots[x] for x in later), matrix_nonzero=len(strict),
                 posting_bytes=byte_count)
    answers = []
    for ordinal, ((a, p), (b, q)) in enumerate(graph.pairs, 1):
        require(a in ("in", "out") and b in ("in", "out"), "invalid arm")
        count = dot((p, a), (q, b))
        answers.append(dict(kind="pair", row=ordinal, left=ids.get(p), right=ids.get(q),
                            lower=count, upper=count))
    return build, answers, sidecar


def gate(graph, manifest, build, answers, data):
    """Compare a captured file and complete records with the graph oracle."""
    ref, exact, raw = expected(graph, build["threshold"], build["core_mib"], sha256(manifest).digest())
    require(data == raw, "sidecar drift")
    require(set(build) == ref.keys() | {"core_bytes", "matrix_bytes"}, "build schema")
    # JSON comparisons distinguish booleans from integer 0 and 1.
    require(json.dumps({k: build[k] for k in ref}) == json.dumps(ref), "build diagnostics")
    require(all(type(build[k]) is int and build[k] >= 0 for k in ("core_bytes", "matrix_bytes")),
            "allocation type")
    require(build["matrix_bytes"] + build["posting_bytes"] <= build["core_bytes"]
            <= build["core_mib"] * (1 << 20), "core budget")
    require(json.dumps(exact, sort_keys=True) == json.dumps(answers, sort_keys=True), "answers")
    return dict(requests=len(exact), digest=sha256(raw).hexdigest())


def small():
    universe = list(product(("urn:x", "urn:y"), ("urn:p", "urn:q"), ("urn:x", "urn:y")))
    requests = list(product(product(("out", "in"), ("urn:p", "urn:q")), repeat=2))
    transcript, cases, lookups = sha256(), 0, 0
    for mask in range(256):
        rows = [row for i, row in enumerate(universe) if mask & (1 << i)]
        ends = [(s, ("out", p)) for s, p, _ in rows] + [(o, ("in", p)) for _, p, o in rows]
        direct = Counter((a, b) for x, a in ends for y, b in ends if x == y)
        for cutoff in range(5):
            graph = SimpleNamespace(raw=rows, pairs=requests)
            build, answers, data = expected(graph, cutoff, 4, bytes(32))
            require([direct[p] for p in graph.pairs] == [a["lower"] for a in answers],
                    "brute-force disagreement")
            transcript.update(data)
            cases += 1
            lookups += len(requests)
    return dict(cases=cases, answers=lookups, digest=transcript.hexdigest())


def panel(root):
    sys.path.insert(0, str(root))
    from fixtures import BUILDERS
    summary = {}
    for name, make in BUILDERS.items():
        graph = make()
        if name == "tail":
            try:
                expected(graph, 0, 16, bytes(32))
            except ValueError as e:
                require(str(e) == "full predicate census required", "wrong rejection")
            else:
                raise ValueError("oversized tail accepted")
            summary[name] = "required refusal"
            continue
        baseline = None
        suite = {}
        for cutoff in (0, 1, 4, 64):
            build, answers, data = expected(graph, cutoff, 16, bytes(32))
            if baseline is None:
                baseline = answers
            require(answers == baseline, "threshold dependence")
            suite[cutoff] = dict(requests=len(answers), bytes=len(data), sha256=sha256(data).hexdigest(),
                                 explicit=build["explicit_pairs"], deferred=build["deferred_pairs"])
        summary[name] = suite
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, help="Directory containing the synthetic fixtures.py")
    args = parser.parse_args()
    print(json.dumps(panel(args.fixtures) if args.fixtures else small(), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
