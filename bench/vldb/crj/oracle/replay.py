"""Reference scheduling and strict replay of private v1 event traces."""
import json
from collections import Counter
from fractions import Fraction

from .cut import minimum
from .graph import Cursor, LimitExceeded, offline, pairs

STRATEGIES = ("forward", "reverse", "heuristic", "independent", "paired", "meeting")


def direction(strategy, out_degree, in_degree):
    if strategy == "forward" or (strategy == "heuristic" and out_degree <= in_degree):
        return "f"
    if strategy in ("reverse", "heuristic"):
        return "r"
    return "fr"


def verdict(f, r, met):
    if r.root in f.arrived:
        return "forward", True
    if f.root in r.arrived:
        return "reverse", True
    if met:
        return "meet", True
    if f.done or r.done:
        return "exhaust", False
    return None


def simulate(graph, rows, plus, inverse, strategy, max_events=65_536, *, endpoints=None):
    """Use online cursors only. In particular, this has no access to the offline profiles."""
    if strategy not in STRATEGIES and not (strategy == "hub" and endpoints is not None):
        raise ValueError("unknown scheduling strategy")
    forward, reverse = graph.orient(inverse)
    demands = list(dict.fromkeys(rows))
    free = {(s, t): value for s, t in demands if (value := graph.free(s, t, plus)) is not None}
    zero = [[s, t, value] for (s, t), value in free.items()]
    decisions = [[0, s, t, "zero", value] for s, t, value in zero]
    cursors, events = {}, []
    labels = {}
    rounds = 0
    for s, t in demands:
        if (s, t) in free:
            continue
        if strategy == "independent":
            cursors.clear()
        for role, root, edges in (("f", s, forward), ("r", t, reverse)):
            if (role, root) not in cursors:
                cursors[role, root] = Cursor(root, edges)
        f, r = cursors["f", s], cursors["r", t]
        met = strategy == "meeting" and not f.arrived.isdisjoint(r.arrived)
        if strategy == "hub":
            met = f in labels and labels[f] == labels.get(r)
        roles = direction(strategy, len(forward.get(s, ())), len(reverse.get(t, ())))
        while (answer := verdict(f, r, met)) is None:
            rounds += 1
            # Never suppress the second event, including after a decisive first event.
            for role in roles:
                if len(events) >= max_events:
                    raise LimitExceeded("online_events")
                current, peer = (f, r) if role == "f" else (r, f)
                v = current.step()
                events.append([rounds, s, t, role, current.root, current.length, v, current.done])
                if strategy == "meeting" and v is not None and peer.seen(v):
                    met = True
                if strategy == "hub" and v is not None and v not in endpoints:
                    met = labels.setdefault(current, v) == labels.get(peer)
        if strategy == "hub" and answer[0] == "meet":
            answer = "hub", True
        decisions.append([rounds, s, t, *answer])
    return dict(v=1, strategy=strategy, plus=plus, inverse=inverse, predicate_known=graph.known,
                pairs=[list(p) for p in demands], zero=zero, events=events, decisions=decisions)


def check_trace(expected, observed):
    # JSON booleans must not pass as integer IDs and vice versa.
    for key in ("v", "strategy", "plus", "inverse", "pairs", "zero", "events", "decisions"):
        if json.dumps(observed.get(key)) != json.dumps(expected[key]):
            raise ValueError(f"trace mismatch in {key}")
    if observed.get("predicate_known", True) is not expected["predicate_known"]:
        raise ValueError("trace predicate flag disagrees with graph")


def assess(graph, batch, index, replay):
    if not isinstance(batch, dict) or any(type(batch.get(k)) is not bool for k in ("plus", "inverse")):
        raise ValueError("invalid batch flags")
    rows = pairs(batch.get("pairs"))
    plus, inverse = batch["plus"], batch["inverse"]
    if len(set(rows)) > 4096:
        raise LimitExceeded("distinct_pairs")
    strategies = STRATEGIES
    if replay:
        strategies = (batch.get("strategy"),)
        if strategies[0] not in STRATEGIES:
            raise ValueError("trace requires a concrete schedule")
    reference = offline(graph, rows, plus, inverse)
    one = minimum(reference.one_sided).cost
    meeting = minimum(reference.meeting).cost
    if meeting > one:
        raise ArithmeticError("extra witnesses cannot increase the optimal work")
    metrics = []
    for strategy in strategies:
        trace = simulate(graph, rows, plus, inverse, strategy)
        if replay:
            check_trace(trace, batch)
        decisions = trace["decisions"]
        if {(s, t): value for _, s, t, _, value in decisions} != reference.decisions:
            raise ArithmeticError("online and offline answers differ")
        opt = meeting if strategy == "meeting" else one
        events = trace["events"]
        work = len(events)
        if work < opt or (not opt and work):
            raise ArithmeticError("candidate and oracle costs use different models")
        if strategy in ("paired", "meeting") and work > 2 * opt:
            raise ArithmeticError("paired bound violated")
        metrics.append(dict(batch=index, strategy=strategy, plus=plus, inverse=inverse,
                            rows=len(rows), demands=len(decisions), zero=len(trace["zero"]),
                            positives=sum(reference.decisions.values()),
                            matches=sum(reference.decisions[p] for p in rows),
                            work=work, rounds=events[-1][0] if events else 0,
                            neighbors=sum(e[6] is not None for e in events),
                            outcomes=dict(Counter(d[3] for d in decisions)), offline_events=reference.work,
                            one_sided_opt=one, meeting_opt=meeting, opt=opt,
                            ratio=str(Fraction(work, opt)) if opt else None))
    return metrics
