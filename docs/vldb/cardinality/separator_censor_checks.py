"""Validate interval arithmetic on exact tiny workloads and exhaust all three-case profiles."""
import argparse
from collections import Counter
from itertools import combinations, combinations_with_replacement, product
import json
from pathlib import Path

from . import separator, separator_censor as c, separator_fixture as fixtures, separator_observed as observer
from . import separator_tiny_scope as tiny
from audit_pack import parse, require
from prepare import digest


def options():
    return [group for size in range(1, len(c.CLASSES)+1) for group in combinations(c.CLASSES, size)]


def matchings():
    """Brute-force all assignments independently of any subset inequality."""
    checked = 0
    candidates = [v for v in product(range(4), repeat=4) if sum(v) == 3]
    for problem in combinations_with_replacement(options(), 3):
        trial = c.region(problem)
        exact = {tuple(values.count(k) for k in c.CLASSES) for values in product(*problem)}
        allowed = set()
        for counts in candidates:
            candidate = dict(zip(c.CLASSES, counts, strict=True))
            if all(minimum <= sum(candidate[k] for k in code.split("/")) <= maximum
                   for code, (minimum, maximum) in trial["subsets"].items()):
                allowed.add(counts)
        require(allowed == exact, "wrong feasible region")
        difference = [v[0]-v[-1] for v in exact]
        require(trial["net_less_minus_more"] == [min(difference), max(difference)], "wrong linear contrast")
        checked += 1
    return dict(problems=checked, candidates_per_problem=len(candidates))


def vector(data, hidden):
    return dict(activity=dict(zip(observer.WORK, data, strict=True)),
                status="timeout" if hidden else "count", size=None if hidden else 1)


def order(x, y):
    # Independent dominance check on completed vectors.
    if x == y:
        return "equal"
    pairs = list(zip(x, y, strict=True))
    if all(a <= b for a, b in pairs):
        return "more"
    if all(b <= a for a, b in pairs):
        return "less"
    return "mixed"


def boxes():
    """A finite grid contains witnesses for every sign combination at these endpoints."""
    checked = 0
    lattice = list(product(range(3), repeat=3))
    tails = {x: list(product(*(range(a, 4) for a in x))) for x in lattice}
    for x, y in product(lattice, repeat=2):
        for a, b in product((False, True), repeat=2):
            completions = product(tails[x] if a else [x], tails[y] if b else [y])
            exact = {order(i, j) for i, j in completions}
            obtained = set(c.possible(vector(x, a), vector(y, b)))
            require(obtained == exact, "wrong coordinate envelope")
            checked += 1
    return checked


def clip(row, cutoff):
    """Top-code coordinates artificially, without running or relabeling either actual arm."""
    work = [row["activity"][k] for k in observer.WORK]
    return vector([min(cutoff, n) for n in work], max(work) > cutoff)


def envelope(rows, labels, cutoff):
    derived = []
    truth = Counter()
    prefixes = Counter()
    for i, pair in rows.items():
        a, b = [pair[m] for m in separator.ARMS]
        full = c.cell(i, labels[i], pair)
        require(not full["discrepancies"], "fixture receipt violates consistency")
        if full["partition"] == "unsupported":
            continue
        require(full["partition"] == "common", "unexpected censor in original fixture")
        first, second = clip(a, cutoff), clip(b, cutoff)
        raw = c.possible(first, second)
        linked = full["linked"]
        tied = ("equal",) if linked else raw
        original = observer.movement(a, b)
        require(original in raw and original in tied, "lost true work class")
        derived.append((raw, tied))
        truth[original] += 1
        prefixes[str(int(first["size"] is None) + int(second["size"] is None))] += 1
    return dict(truth=truth, open_arms=prefixes, independent=c.region([v[0] for v in derived]),
                stable=c.region([v[1] for v in derived]))


def controls(folder):
    receipt = parse(tiny.checked(separator.EVIDENCE / "fixtures.json", tiny.PIN))
    samples = list(fixtures.probes()) + list(fixtures.growth())
    require(digest(b"".join(q + b"\n" for q, _, _ in samples)) == receipt["input_sha256"],
            "fixture input changed")
    keys = list(range(len(samples)))
    syntax = separator.unpack(tiny.checked(folder / "syntax.out", receipt["syntax_sha256"]), keys, syntax=True)
    labels = [tiny.synthetic(q, syntax[i])[0] for i, (q, _, _) in enumerate(samples)]
    pressure = receipt["compiler_pressure"]
    modes = {}
    for mode in ("fixture", "collide"):
        raw = tiny.checked(folder / (mode + ".out"), receipt["logs"][mode]["raw_sha256"])
        attempts = separator.unpack(raw, keys)
        pressure_rows = pressure["logs"][mode]["attempts"]
        pressure_cases = []
        for n in (11, 30):
            query = fixtures.f.query(*fixtures.delayed_reuse(n))
            prediction, _ = tiny.synthetic(query, ["parsed", 1, 2*n, 2*n])
            pressure_cases.append(c.cell(n, prediction, pressure_rows[str(n)]))
        require(not any(row["discrepancies"] for row in pressure_cases), "bad pressure record")
        modes[mode] = dict(compiler_limit=pressure_cases,
                           artificial={cut: envelope(attempts, labels, cut) for cut in (10, 1000, 10000)})
    return dict(format="separator-censor-checks-v1", fixture_sha256=tiny.PIN, modes=modes,
                counter_boxes=boxes(), regions=matchings())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    print(json.dumps(controls(args.folder), sort_keys=True, indent=2))
