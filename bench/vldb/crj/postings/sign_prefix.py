"""Independent completion oracle for choosing which occurrence chains to mark."""
import json
from functools import lru_cache
from typing import NamedTuple

RULES = ("exact", "twice", "guard")


class Plan(NamedTuple):
    labels: int
    no: int
    yes: int
    complement: bool
    marks: int


def valid(rule, n, unread, positive, flip):
    marked = n - positive if flip else positive
    minority = min(positive, n - positive)
    if rule == "exact":
        return marked == minority and (not flip or positive > n - positive)
    if rule == "twice":
        return marked <= 2 * minority
    if rule == "guard":
        return marked <= 2 * minority and marked - minority <= unread
    raise ValueError("unknown bound")


@lru_cache(maxsize=16384)
def choice(rule, n, unread, no, yes):
    # Test every integer completion on small inputs. Endpoints are also
    # sufficient because each safety inequality is convex in positive rows.
    possible = range(yes, n-no+1) if n <= 64 else (yes, n-no)
    for flip in (False, True):
        if all(valid(rule, n, unread, positive, flip) for positive in possible):
            return flip
    return None


def predict(weights, rule):
    """Signed multiplicities in first-occurrence order, zero is forbidden."""
    if any(type(w) is not int or not w for w in weights):
        raise ValueError("invalid label multiplicity")
    n = sum(map(abs, weights))
    positive = sum(w for w in weights if w > 0)
    if rule == "linked":
        return Plan(0, 0, 0, False, positive)
    if rule == "minority":
        return Plan(len(weights), n-positive, positive, positive > n-positive, min(positive, n-positive))
    if rule not in RULES:
        raise ValueError("unknown rule")
    no = yes = 0
    for k, w in enumerate(weights, 1):
        no += max(0, -w)
        yes += max(0, w)
        flip = choice(rule, n, len(weights)-k, no, yes)
        if flip is not None:
            return Plan(k, no, yes, flip, n-positive if flip else positive)
    if not n:
        return Plan(0, 0, 0, False, 0)
    raise AssertionError("no safe choice even after reading all verdicts")


def compositions(n):
    if not n:
        yield ()
    for length in range(1, n+1):
        for signed in (length, -length):
            for tail in compositions(n-length):
                yield (signed, *tail)


def enumerate_cases(limit=10):
    stats = {rule: dict(shorter=0, fewer_units=0, more_units=0,
                        distinct_side=0, zero_minority=0, factor_two_tight=0)
             for rule in RULES}
    seen = 0
    for n in range(1, limit+1):
        for weights in compositions(n):
            seen += 1
            full = predict(weights, "minority")
            for rule in RULES:
                result = predict(weights, rule)
                scans = result.labels
                if rule == "exact" and result.complement != full.complement:
                    raise AssertionError("exact sign changed")
                if rule == "twice" and scans > min(full.labels, 2*((n+2)//3)-1):
                    raise AssertionError("prefix length exceeds the counting bound")
                if result.marks > 2*full.marks:
                    raise AssertionError("mark limit exceeded")
                delta = scans+result.marks-full.labels-full.marks
                if rule != "twice" and delta > 0:
                    raise AssertionError("combined work increased")
                row = stats[rule]
                row["shorter"] += scans < full.labels
                row["fewer_units"] += delta < 0
                row["more_units"] += delta > 0
                row["distinct_side"] += result.complement != full.complement
                row["zero_minority"] += not full.marks
                row["factor_two_tight"] += 0 < result.marks == 2*full.marks
    if seen != 3**limit - 1:
        raise AssertionError("incomplete composition coverage")
    return dict(max_rows=limit, signed_compositions=seen, rules=stats)


if __name__ == "__main__":
    print(json.dumps(enumerate_cases(), sort_keys=True, indent=2))
