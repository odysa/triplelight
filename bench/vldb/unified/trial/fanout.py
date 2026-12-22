"""Fresh reverse postings and paired POS/OPS probes for the 100M follow-up.

Only the canonical SPO input supplies answers. No experimental reader participates.
"""

from array import array
from bisect import bisect_left
from pathlib import Path
from random import Random

from questions import MAX, SPO, encoded, proof, rows_from, scalar
from resources import identity
from scale_policy import require

SEED = 507103
DRAWS = 256
QUANTILES = 8


def choose(path: Path, excluded: set, hot: tuple):
    """Sample rows, then rank the distinct new posting keys by exact cardinality."""
    n, remainder = divmod(path.stat().st_size, SPO.size)
    require(n and not remainder, "expected complete nonempty SPO stream")
    ranks = Random(SEED).sample(range(n), min(DRAWS, n))
    with path.open("rb") as source:
        keys = set()
        for rank in ranks:
            source.seek(rank * SPO.size)
            _, p, o = SPO.unpack(source.read(SPO.size))
            keys.add((p, o))
    fresh = keys - excluded - {hot}
    require(len(fresh) >= QUANTILES, "too few distinct new anchor pairs")
    # No sort or hash-set of the whole relation. Even if every row qualifies,
    # there is at most one retained u64 per input row plus O(DRAWS) lists.
    lists = {pair: array("Q") for pair in fresh | {hot}}
    count = 0
    for s, p, o in rows_from(path):
        count += 1
        if (values := lists.get((p, o))) is not None:
            values.append(s)
    require(count == n and lists[hot], "non-unique source or missing prior anchor")
    ranked = sorted(fresh, key=lambda pair: (len(lists[pair]), pair))
    take = [ranked[i * (len(ranked) - 1) // (QUANTILES - 1)] for i in range(QUANTILES)]
    selected = [*take, hot]
    return (
        {key: lists[key] for key in selected},
        dict(
            sampled_ranks=ranks,
            candidates=[[p, o, len(lists[p, o])] for p, o in ranked],
            anchors=[[p, o, len(lists[p, o])] for p, o in selected],
        ),
    )


def common(left, right):
    """Streaming merge, independent of both orders used by the trial."""
    i = j = 0
    while i < len(left) and j < len(right):
        a, b = left[i], right[j]
        if a == b:
            yield (a,)
        if a <= b:
            i += 1
        if b <= a:
            j += 1


def requests(lists):
    """Keep even coincident ranks and short tails. Label the prior posting separately."""
    queries, answers = [], []
    keys = list(lists)
    for rank, (p, o) in enumerate(keys):
        subjects = lists[p, o]
        n = len(subjects)
        label = f"new-{rank}" if rank + 1 < len(keys) else "prior"

        def add(op, args, expected, purpose):
            queries.append({op: args})
            answers.append(
                dict(slot=len(answers), op=op, cohort=f"{label}/{purpose}", **expected)
            )

        # Both physical paths must stream subjects in strictly increasing order.
        # Range/seek answers carry the full RDF triple in original SPO field order.
        for order, prefix in ((3, [p, o]), (5, [o, p])):
            add("count", [order, prefix], scalar(n), f"{order}/size")
            for position, start in (("head", 0), ("middle", n // 2), ("end", n - 1)):
                lo = subjects[start]
                at = (lo, min(MAX, lo + 1))
                for case, lower in zip(("hit", "after"), at, strict=True):
                    i = bisect_left(subjects, lower)
                    rows = [(subjects[i], p, o)] if i < n else []
                    add(
                        "seek",
                        [order, prefix, lower],
                        proof(rows),
                        f"{order}/{position}/{case}",
                    )
                for width in (1, 64, 4096):
                    stop = min(n, start + width)
                    hi = subjects[stop] if stop < n else None
                    expected = proof((s, p, o) for s in subjects[start:stop])
                    add(
                        "range",
                        [order, prefix, lo, hi],
                        expected,
                        f"{order}/{position}/{width}",
                    )

        # Compare unlike postings and semantically identical postings in
        # different orders. Pair the old hub with the largest fresh tail.
        other = keys[rank + 1] if rank + 1 < len(keys) else keys[rank - 1]
        for case, (q, r) in (("next", other), ("alias", (p, o))):
            rhs = lists[q, r]
            expected = proof(common(subjects, rhs))
            args = [[3, p, o], [5, r, q]]
            add("intersect", args, expected, case)
            add("intersect_count", args, scalar(expected["rows"]), case)

    require(len(queries) == 36 * len(keys), "wrong number of probes")
    return queries, answers


def prepare(path, directory, excluded, hot):
    before = identity(path)
    postings, panel = choose(path, excluded, hot)
    queries, gold = requests(postings)
    require(identity(path) == before, "SPO stream changed during reference generation")
    directory.mkdir()
    files = {}
    for name, content in (("queries.json", queries), ("expected.json", gold)):
        dest = directory / name
        dest.write_bytes(encoded(content))
        files[name] = identity(dest)["sha256"]
    manifest = dict(
        schema="reverse-challenge-v1",
        seed=SEED,
        requests=len(queries),
        input_sha256=before["sha256"],
        files=files,
        **panel,
    )
    (directory / "manifest.json").write_bytes(encoded(manifest))
    return manifest
