"""Check weaker-binding coverage against physical traces, full bags and a finite set-cover oracle."""
import argparse
from collections import Counter
from fractions import Fraction
import gzip
from itertools import combinations, product
import json
from math import inf, isfinite
from pathlib import Path

from . import bridge as b
from . import cases
from .comparator import check, require
from .offline import distance


def stress():
    """An inexpensive positive probe first can make a weaker-only guard do more work."""
    for arity, span, bound_first, live in product((2, 3, 5), (2, 4, 8, 16, 32, 64), (False, True), (False, True)):
        tail = span+1
        sets = [list(range(1 + j % 2, tail, 2)) + ([tail] if live else []) for j in range(arity)]
        seeds = [dict(x=tail), {}]
        label = f"tail-{arity}-{span}-{int(bound_first)}-{int(live)}"
        yield cases.Case(label, arity, cases.patterns(arity), {0: cases.graph(sets)}, "default",
                         seeds if bound_first else seeds[::-1], False)


def minima(t, indices):
    """Use sets of named term assignments. Variables outside the BGP never constrain this proof."""
    variables = {v for atom in t.case.atoms for v in atom if isinstance(v, str)}
    signatures = {}
    for i in indices:
        _, name, bound, _ = t.frames[i]
        projection = frozenset((k, v) for k, v in bound.items() if k in variables)
        signatures.setdefault((name, projection), i)
    return [i for (name, values), i in signatures.items()
            if not any(graph == name and other < values for graph, other in signatures)]


def covers(t, source, target):
    _, graph, first, _ = t.frames[source]
    _, other, second, _ = t.frames[target]
    if graph != other:
        return False
    for atom in t.case.atoms:
        for item in atom:
            if isinstance(item, str) and item in first and first[item] != second.get(item):
                return False
    return True


def exhaustive(t, indices):
    """Enumerate observed subsets independently of the antichain, including duplicate classes."""
    require(0 < len(indices) <= 10, "outside finite oracle")
    costs = {i: distance(t.case.atoms, t.frames[i]) for i in indices}
    covered = {i: {j for j in indices if covers(t, i, j)} for i in indices}
    best = inf
    for n in range(1, len(indices)+1):
        for choice in combinations(indices, n):
            if len(set.union(*(covered[i] for i in choice))) == len(indices):
                best = min(best, sum(costs[i] for i in choice))
    return best


def replay(t, indices, records, proofs):
    reps = minima(t, indices)
    require(all(any(covers(t, source, i) for source in reps) for i in indices), "uncovered input")
    exact, minimal = records
    base = b.audit_group(t, indices, exact, proofs[0])
    current = b.audit_group(t, reps, minimal, proofs[1])
    optimum = sum(distance(t.case.atoms, t.frames[i]) for i in reps)
    require(exhaustive(t, indices) == optimum, "whole-group oracle disagreement")
    require(not exact[0] or minimal[0] and current["calls"] <= base["calls"], "lost earlier proof")
    require(not minimal[0] or (all(not t.rows[i] for i in indices) and optimum <= current["calls"]),
            "invalid inherited certificate")
    return dict(query=t.case.key, view=t.frames[indices[0]][1], inputs=len(indices), representatives=len(reps),
                empty=all(not t.rows[i] for i in indices), exact=exact[0], minimal=minimal[0],
                exact_calls=base["calls"], minimal_calls=current["calls"],
                optimum=optimum if isfinite(optimum) else None)


def verify(truths, signature, exact, minimal):
    traces = [iter(b.decode(raw)) for raw in (exact, minimal)]
    total, changed, missed = Counter(), [], []
    ratios, caps = [], []
    for t in truths:
        proofs = [[dict(steps=[]) for _ in t.frames] for _ in traces]
        pruning = [[False]*len(t.frames) for _ in traces]
        costs = [0, 0]
        groups = list(b.groups(t))
        for indices in groups:
            records = [next(trace, None) for trace in traces]
            require(None not in records, "missing active graph")
            group = replay(t, indices, records, proofs)
            old, new = group["exact_calls"], group["minimal_calls"]
            optimum = group["optimum"]
            feasible = optimum is not None and optimum <= b.LIMIT
            total.update(groups=1, inputs=len(indices), representatives=group["representatives"],
                         empty_groups=int(group["empty"]), feasible_groups=int(feasible),
                         exact=int(group["exact"]), minimal=int(group["minimal"]),
                         exact_skipped=len(indices)*int(group["exact"]),
                         minimal_skipped=len(indices)*int(group["minimal"]),
                         lower=int(new < old), higher=int(new > old), tied=int(old == new),
                         saved=max(0, old-new), added=max(0, new-old), exact_calls=old, minimal_calls=new)
            if group["minimal"]:
                total.update(proof_cost=new, proof_optimum=optimum)
                ratios.append(Fraction(new, optimum))
            elif group["empty"]:
                missed.append(group)
            if new != old or group["exact"] != group["minimal"]:
                changed.append(group)
            if new == b.LIMIT:
                caps.append(group["query"])
            for k, (decision, calls) in enumerate(records):
                costs[k] += len(calls)
                for i in indices:
                    pruning[k][i] = decision
        for k in range(2):
            result = check(t, proofs[k], len(groups)*b.LIMIT)
            require(result["calls"] == costs[k] and t.combine(pruning[k]) == t.expected, "bag or cost drift")
        total.update(cases=1)
    require(all(next(trace, None) is None for trace in traces), "unexpected active graph")
    worst = max(ratios, default=None)
    return dict(schedule_sha256=signature, fixture_sha256=b.digest(b.fixture(truths)),
                transcript_sha256={"exact": b.digest(exact), "minimal": b.digest(minimal)},
                total=total, worst_ratio=[worst.numerator, worst.denominator] if worst else None,
                changed=changed, missed=missed, at_limit=caps)


def evaluate(folder, action):
    previous = folder.parent / "crj-guard-shared"
    exact = gzip.decompress((previous / "seeks.txt.gz").read_bytes())
    original, signature = b.inputs()
    rows = list(stress())
    extra = [cases.Truth(c) for c in rows]
    old = b.verify(original, signature, exact)
    require(json.dumps(old, sort_keys=True, indent=2)+"\n" == (previous / "summary.json").read_text(),
            "different exact control")
    generated = {}
    for suite, policy, truths in (("original", "minimal", original), ("tail", "exact", extra),
                                  ("tail", "minimal", extra)):
        name = f"{suite}-{policy}.txt.gz"
        if action == "read":
            raw = gzip.decompress((folder / name).read_bytes())
        else:
            raw = b.capture(b.fixture(truths), policy=policy)
        generated[name] = raw
    if action == "rebuild":
        require(exact == b.capture(b.fixture(original)), "different exact probes")
    report = dict(format="guard-antichain-v1", seek_limit=b.LIMIT,
                  original=verify(original, signature, exact, generated["original-minimal.txt.gz"]),
                  tail=verify(extra, cases.digest([c.signature() for c in rows]),
                              generated["tail-exact.txt.gz"], generated["tail-minimal.txt.gz"]))
    text = json.dumps(report, sort_keys=True, indent=2)+"\n"
    target = folder / "summary.json"
    if action == "capture":
        folder.mkdir(exist_ok=True)
        require(not target.exists() and not any((folder / k).exists() for k in generated), "existing evidence")
        for name, raw in generated.items():
            with (folder / name).open("xb") as out, gzip.GzipFile(fileobj=out, filename="", mode="wb", mtime=0) as stream:
                stream.write(raw)
        target.write_text(text)
    else:
        require(text == target.read_text() and all(gzip.decompress((folder / k).read_bytes()) == raw
                                                  for k, raw in generated.items()), "changed antichain evidence")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--action", choices=("capture", "rebuild", "read"), default="read")
    args = parser.parse_args()
    result = evaluate(args.folder, args.action)
    for family in ("original", "tail"):
        print(family, json.dumps(result[family]["total"], sort_keys=True))
