"""Check syntax activation bounds against both frozen synthetic evaluator traces."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from . import separator, separator_fixture as fixtures, separator_observed as observed
from . import separator_scope as scope
from .capture import canonical
from audit_pack import parse, require
from factor_scope import parse as query
from prepare import digest

PIN = "62df7793ba1e8f269949a46a011821ed51cf7426c831ad2375f9cd641b95c48a"


def synthetic(text, shape):
    if shape[0] != "parsed":
        return scope.unsupported(), 0
    # Only the generated fixture grammar. Normalise variable names and
    # reproduce the frozen reader's order-preserving per-block dedup.
    require(not re.search(rb"<[^>]*\?", text), "fixture URI contains a question mark")
    names = {}

    def rename(match):
        ident = names.setdefault(match[0], len(names))
        return f"?x{ident}".encode()

    required, groups = query(re.sub(rb"\?[a-z]+\d*", rename, text))
    require(not any(nested for _, nested in groups), "unexpected nesting")
    before = len(required) + sum(len(group) for group, _ in groups)
    required = list(dict.fromkeys(required))
    groups = [list(dict.fromkeys(group)) for group, _ in groups]
    redundant = before - len(required) - sum(map(len, groups))
    return scope.predict(required, groups, shape, synthetic=True), redundant


def checked(path, expected):
    raw = path.read_bytes()
    require(digest(raw) == expected, "changed fixture trace")
    return raw


def reversal_graph(graph, p, q, c):
    """Subjects that meet p c, their outgoing p and incoming q degrees."""
    subjects = {s for s, a, o in graph if a == p and o == c}
    require(len(set(graph)) == len(graph) and subjects, "non-set graph or empty witness")
    degrees = []
    for key in subjects:
        d = sum(1 for s, a, _ in graph if s == key and a == p)
        r = sum(1 for _, a, o in graph if o == key and a == q)
        require(d and r, "witness requires positive incoming and outgoing degrees")
        degrees.append((d, r))
    return sorted(degrees)


def work_model(degrees):
    """Two conditional memo extremes. Split evaluates the q side once per subject."""
    m = len(degrees)
    total = sum(d for d, _ in degrees)
    degree = sum(r for _, r in degrees)
    size = sum(d * r for d, r in degrees)

    def profile(uses, hits, separate):
        return dict(status="count", size=size,
                    activity=dict(plans=7 + int(separate), product_nodes=int(separate),
                                  searches=5 + m + total + uses,
                                  visits=m + 2 * total + hits,
                                  calls=1 + m + 3 * total + 2 * uses + 2 * m * int(separate),
                                  hits=total-uses if not separate else 0, folded=total + hits,
                                  fallbacks=0, products=m if separate else 0))

    split = profile(m, degree, True)
    return dict(fixture=dict(single=profile(m, degree, False), split=split),
                collide=dict(single=profile(total, size, False), split=split))


def reversal(samples, measurements):
    ordinal = 427
    f = fixtures.f
    left = ("?s", f.P, f.C)
    edge = ("?s", f.P, "?x")
    right = ("?z", f.Q, "?s")
    desired = f.query([left, edge], [[edge], [right]])
    require(samples[ordinal][0] == desired, "different repeated-guard question")
    degrees = reversal_graph(f.GRAPH, f.P, f.Q, f.C)
    expected = work_model(degrees)
    actual = {mode: rows[ordinal] for mode, rows in measurements.items()}
    require(actual == expected, "conditional cache extremes do not hold on tiny witness")
    return dict(ordinal=ordinal, sha256=digest(desired), degrees=degrees, observations=actual)


def audit(folder):
    record = parse(checked(separator.EVIDENCE / "fixtures.json", PIN))
    samples = list(fixtures.probes())
    ordinary = list(range(len(samples)))
    samples.extend(fixtures.growth())
    keys = list(range(len(samples)))
    require(digest(b"".join(q + b"\n" for q, _, _ in samples)) == record["input_sha256"] and
            digest(canonical([[s, n] for _, s, n in samples])) == record["expected_sha256"], "changed generator")
    raw = checked(folder / "syntax.out", record["syntax_sha256"])
    syntax = separator.unpack(raw, keys, syntax=True)
    predictions = {}
    statuses = Counter()
    duplicates = 0
    for i, (q, status, _) in enumerate(samples):
        expected = "parsed" if status == "count" else status
        require(syntax[i][0] == expected, "different grammar")
        statuses[expected] += 1
        p, redundant = synthetic(q, syntax[i])
        predictions[i] = p
        duplicates += redundant
    reports, profiles, records = {}, {}, {}
    for mode in ("fixture", "collide"):
        path = folder / (mode + ".out")
        measurements = separator.unpack(checked(path, record["logs"][mode]["raw_sha256"]), keys)
        facts = dict(observed.classify(predictions, measurements))
        profiles[mode] = facts
        records[mode] = measurements
        for i, (_, status, n) in enumerate(samples):
            for row in measurements[i].values():
                target = n if status == "count" else None
                require((row["status"], row["size"]) == (status, target), f"wrong answer at {mode}/{i}")
        reports[mode] = dict(full=observed.summarize(keys, facts, measurements),
                             excluding_delayed=observed.summarize(ordinary, facts, measurements),
                             all_facts_sha256=digest(canonical(list(facts.values()))),
                             discrepancies={i: v["discrepancies"] for i, v in facts.items() if v["discrepancies"]})
    changes = {name: Counter(profiles["fixture"][k][name] + "/" + profiles["collide"][k][name]
                             for k in keys) for name in ("state", "movement")}
    return dict(memo_transitions=changes, witness=reversal(samples, records),
                format="separator-activation-tiny-v1", fixture_sha256=PIN, duplicates=duplicates, syntax=statuses,
                assignment_sha256=digest(canonical(list(predictions.values()))),
                assignment=scope.summarize(list(predictions.values())), reports=reports)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    result = audit(args.folder)
    print(json.dumps(result, sort_keys=True, indent=2))
    raise SystemExit(int(any(r["discrepancies"] for r in result["reports"].values())))
