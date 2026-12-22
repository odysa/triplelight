"""Cross-request graph-call intervals from one complete anchored chain and its simpler siblings."""
from collections import defaultdict
from dataclasses import dataclass

from ..factor_span import require
from ..grammar import variable


def chain(seed):
    """One fixed constant, no tests, simple edge labels, distinct endpoint variables."""
    if seed.mode != "ANCHORED":
        return
    pending = list(seed.pattern.required)
    constants = [term for arc in pending for term in (arc.left, arc.right) if not variable(term)]
    if len(constants) != 1:
        return
    source, seen, word = constants[0], set(), ""
    while pending:
        choices = [a for a in pending if source in (a.left, a.right)]
        if len(choices) != 1:
            return
        arc = choices[0]
        if len(arc.links) != 1 or variable(arc.links[0][0]) or arc.kind not in {"edge", "star", "plus"}:
            return
        reverse = (arc.right == source) ^ arc.links[0][1]
        source = arc.left if arc.right == source else arc.right
        if source in seen or not variable(source):
            return
        seen.add(source)
        pending.remove(arc)
        kind = dict(edge="D", star="S", plus="P")[arc.kind]
        word += kind.lower() if reverse else kind
    return word


@dataclass(frozen=True)
class View:
    key: int
    pattern: str
    companion: str
    index: int
    weight: int
    metrics: dict

    def missed_all(self):
        m = self.metrics
        return m["traversals"] > 0 and m["lookups"] - 2 - m["discoveries"] == m["traversals"]

    def bounds(self, weight):
        sibling, residue = divmod(self.weight, weight)
        require(residue == 0, "inconsistent companion")
        v = self.metrics["visits"]
        return [(v - miss * sibling - weight, v - miss * sibling) for miss in (0, 1)]


def views(model, rows):
    for i, row in enumerate(rows):
        key = row["key"]
        if row["status"] != "count" or not row["rows"] or key not in model.plans:
            continue
        shapes = [chain(s) for s in model.plans[key]]
        if not all(shapes) or len(shapes) > 2:
            continue
        for slot, shape in enumerate(shapes):
            if len(shape) < 2:
                continue
            other = "" if len(shapes) == 1 else shapes[1 - slot]
            if len(other) <= 1:
                head = model.heads[key][slot]
                require(head.key, "missing anchored key")
                yield i, View(head.key, shape, other, slot, row["rows"], row["metrics"])


def direct_leaf(view, size):
    m = view.metrics
    if m["hits"]:
        return
    weight, rem = divmod(view.weight, size)
    require(rem == 0 and m["lookups"] >= 3, "unmatched direct chain")
    d = m["lookups"] - 2
    consumed = d + 1 + d + weight
    amount = m["searches"] + m["visits"] - consumed
    return amount, amount


def inner_closure(view, size, others):
    """Ordinary visits of the nested seed agree up to suppressed terminal visits."""
    if not view.missed_all():
        return
    weight, rem = divmod(view.weight, size)
    require(rem == 0, "non-integral nested chain")
    valid = []
    for bit, (a, b) in enumerate(view.bounds(weight)):
        if all(any(max(a, x) <= min(b, y) for x, y in r.bounds(weight)) for r in others):
            valid.append(bit * (size + 1))
    require(valid, "inconsistent fixed-edge visits")
    return min(valid), max(valid)


def terminal_closure(view, size, others):
    """A role-compatible middle scan has exactly the same eligibility test as the star."""
    m = view.metrics
    if m["traversals"] != 2 or not others:
        return
    weight, rem = divmod(view.weight, size)
    require(rem == 0, "non-integral leaf")
    u = others[0].metrics["discoveries"]
    if u < 2:
        # A zero-step solution alone cannot certify that the star predicate exists.
        return
    low, high, ordinary = 1, u, u * u
    for old in others:
        r = old.metrics
        direct = int(bool(old.companion))
        require(r["discoveries"] == u and old.weight % weight == 0, "changed nested root")
        gap = r["searches"] - r["writes"] + 1
        low, high = max(low, gap), min(high, (gap + u) // 2)
        middle = r["lookups"] - (1 + direct) - u
        ordinary = min(ordinary, r["visits"] - middle)
    require(low <= high and u > 0, "impossible active-role interval")
    lookups = m["lookups"] - 2 - u
    visits = m["visits"] - lookups
    calls = m["searches"] - m["writes"] + 2
    discoveries = m["discoveries"] - u
    require(lookups >= 1 and discoveries in (size, size + 1), "inconsistent closure mass")
    fixed = size if view.companion.upper() == "P" else size - 1
    v_low = max(fixed, visits - min(ordinary, high * u) - weight)
    v_high = visits - (u - 1)
    s_low = max(int(fixed > 0), calls - high)
    s_high = min(discoveries, calls - 2 * low + u)
    require(v_low <= v_high and s_low <= s_high, "inconsistent closure cost")
    return v_low + s_low, v_high + s_high


def transfers(model, rows, proposed):
    direct, terminal = defaultdict(list), defaultdict(list)
    for i, r in views(model, rows):
        if r.pattern.upper() == "DSD" and r.companion.upper() == "D" and r.missed_all():
            direct[r.key].append(r)
        if r.pattern in ("sdD", "SDd") and r.companion.upper() in ("", "D") and r.metrics["traversals"] == 1:
            terminal[r.key].append(r)
    for i, r in views(model, rows):
        facts = proposed.hints[i]
        if not r.companion or not facts or facts[r.index] or not facts[1 - r.index]:
            continue
        estimate = None
        size = facts[1 - r.index]
        if r.pattern in ("dD", "Dd"):
            estimate = direct_leaf(r, size)
        elif r.pattern.upper() == "DSD" and r.companion.upper() == "D":
            estimate = inner_closure(r, size, direct[r.key])
        elif r.pattern in ("sdD", "SDd") and r.companion.upper() in ("S", "P"):
            estimate = terminal_closure(r, size, terminal[r.key])
        if estimate:
            old = proposed.claims[str(i)]
            lo, hi = max(estimate[0], old["lower"]), min(estimate[1], old["upper"])
            require(lo <= hi, "mutually incompatible bounds")
            yield i, r.pattern, old["lower"], old["upper"], lo, hi
