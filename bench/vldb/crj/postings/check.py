"""Replay a v1 transcript strictly, then solve the same demands independently."""
from fractions import Fraction

from ..oracle.graph import pairs
from .model import Prices, run
from .refine import Limits, inspect


class Transcript:
    """Consume in order to release private event storage before building the cut."""

    def __init__(self, obj, graph):
        if type(obj["v"]) is not int or obj["v"] != 1:
            raise ValueError("expected v1 trace")
        if obj["predicate_known"] is not graph.known or any(type(obj[k]) is not bool for k in ("plus", "inverse")):
            raise ValueError("incorrect path flags")
        policy = obj["strategy"]
        prefix, _, model = policy.rpartition("-")
        if model not in ("paired", "meeting") or prefix not in ("", "memo", "union", "weighted1", "weighted4", "weighted16"):
            raise ValueError("unexpected posting policy")
        self.prices = Prices(alpha=int(prefix[8:]), beta=1) if prefix.startswith("weighted") else Prices()
        self.advance = prefix.startswith("weighted") or prefix == "union"
        self.meeting = policy.endswith("meeting")
        for name in ("zero", "events", "decisions"):
            if not isinstance(obj[name], list):
                raise ValueError("malformed trace section")
        self.data = obj
        self.pos = dict(zero=0, events=0, decisions=0)

    def check(self, name, expected):
        i = self.pos[name]
        rows = self.data[name]
        if i == len(rows):
            raise ValueError(f"missing {name}")
        actual = rows[i]
        if actual != expected or any(type(x) is not type(y) for x, y in zip(actual, expected)):
            raise ValueError(f"incorrect {name} at offset {i}")
        rows[i] = None
        self.pos[name] += 1

    def event(self, rounds, s, t, role, cursor, value):
        self.check("events", [rounds, s, t, role, cursor.root, cursor.length, value, cursor.done])

    def zero(self, s, t, answer):
        self.check("zero", [s, t, answer])
        self.decide(0, s, t, ("zero", answer))

    def decide(self, rounds, s, t, proof):
        self.check("decisions", [rounds, s, t, *proof])

    def finish(self):
        if any(self.pos[k] != len(self.data[k]) for k in self.pos):
            raise ValueError("unclaimed trace entries")


def compare(graph, demands, plus, inverse, meeting, *, solver=None, limits=Limits(), prices=Prices(), audit=None):
    """Return both arms and a single common optimum for this certificate family."""
    runs = []
    for advance in (False, True):
        log = audit if audit and audit.advance == advance else None
        runs.append(run(graph, demands, plus, inverse, meeting=meeting, advance=advance,
                        audit=log, prices=prices, limit=limits.events))
    memo, union = runs
    bound = inspect(graph, plus, inverse, meeting, memo, union, prices=prices, limits=limits, solver=solver)
    result = dict(model="meeting" if meeting else "paired", pairs=len(demands),
                  positive=sum(memo.answers.values()), bound=bound)
    if prices.beta:
        result.update(alpha=prices.alpha, beta=prices.beta)
    for name, arm in zip(("memo", "union"), runs):
        stats = arm.stats()
        stats["ratio"] = str(Fraction(arm.paid, bound["lower"])) if bound["exact"] and bound["lower"] else None
        result[name] = stats
    return result, memo.answers


def replay(graph, obj, **options):
    audit = Transcript(obj, graph)
    demands = pairs(obj["pairs"])
    if len(demands) != len(set(demands)):
        raise ValueError("repeated pivot in distinct trace")
    if audit.advance and options.get("prices", audit.prices) != audit.prices:
        raise ValueError("trace strategy disagrees with requested prices")
    options.setdefault("prices", audit.prices)
    row, _ = compare(graph, demands, obj["plus"], obj["inverse"], audit.meeting, audit=audit, **options)
    return row
