"""Replay a guard transcript independently against each active graph and seed."""
from collections import Counter
from itertools import zip_longest

from .cases import brute


def require(test, reason):
    if not test:
        raise ValueError(reason)


def integer(n):
    return type(n) is int and n >= 0


def response(rows, pattern, bound):
    """Use direct filtering. This verifier has no access to the candidate's sorted supports."""
    for row in rows:
        for slot, value in zip(pattern, row, strict=True):
            if isinstance(slot, str) and slot not in bound:
                continue
            if (bound[slot] if isinstance(slot, str) else slot) != value:
                break
        else:
            yield row


def replay(atoms, seed, graph, steps):
    lower = Counter()
    empty = False
    for command in steps:
        require(not empty and isinstance(command, list) and len(command) in (3, 5), "invalid probe")
        kind, i, *fields = command
        require(integer(i) and i < len(atoms), "invalid spoke")
        pattern = atoms[i]
        hits = response(graph, pattern, seed)
        if kind == "count":
            require(len(fields) == 1 and integer(fields[0]) and fields[0] == sum(1 for _ in hits),
                    "wrong count")
            empty = fields[0] == 0
        else:
            require(kind == "seek" and len(fields) == 3, "invalid probe kind")
            column, target, answer = fields
            require(integer(column) and column in (0, 2), "invalid projected column")
            variable = pattern[column]
            require(isinstance(variable, str) and variable not in seed and integer(target)
                    and target <= lower[variable], "unjustified lower bound")
            actual = min((t[column] for t in hits if t[column] >= target), default=None)
            require((answer is None or integer(answer)) and answer == actual, "wrong successor")
            empty = actual is None
            if not empty:
                lower[variable] = max(lower[variable], actual)
    return empty


def key(case, frame):
    _, graph, bound, _ = frame
    return graph, tuple(bound.get(t) for atom in case.atoms for t in atom if isinstance(t, str))


def check(truth, records, budget):
    """Compare proof obligations and the projected bag, including duplicate seeds."""
    cost = Counter()
    pruned = []
    require(isinstance(records, list) and len(records) == len(truth.frames), "frame coverage")
    for i, (record, frame, bag) in enumerate(zip(records, truth.frames, truth.rows, strict=True)):
        _, _, seed, graph = frame
        if "reuse" in record:
            j = record["reuse"]
            require(record.keys() == {"reuse"} and integer(j) and j < i
                    and key(truth.case, frame) == key(truth.case, truth.frames[j]),
                    "reuse crossed scope or binding")
            empty = pruned[j]
            cost["reuse"] += 1
        else:
            require(record.keys() == {"steps"} and isinstance(record["steps"], list), "frame fields")
            steps = record["steps"]
            cost["calls"] += len(steps)
            require(cost["calls"] <= budget, "whole-request budget exceeded")
            empty = replay(truth.case.atoms, seed, graph, steps)
            cost["seeks"] += sum(step[0] == "seek" for step in steps)
        require(not (empty and bag), "unsafe prune")
        pruned.append(empty)
        cost["frames"] += 1
        cost["empty"] += int(not bag)
        cost["proved"] += int(empty)
    require(truth.combine(pruned) == truth.expected, "projected bag changed")
    cost.update(requests=1, all_empty=int(not any(truth.rows)), all_proved=int(all(pruned)),
                optional_survivors=int(bool(truth.expected) and not any(truth.rows)),
                missed=cost["empty"] - cost["proved"])
    return cost


def mutants(truth):
    """Deliberately invalid shortcuts. Count cases where each one changes semantics."""
    case = truth.case
    wrong_graph = unbound = False
    for frame, bag in zip(truth.frames, truth.rows, strict=True):
        if not bag:
            continue
        i, _, seed, graph = frame
        if case.scope != "default" and not brute(case.atoms, case.graphs[0], seed):
            wrong_graph = True
        missing = {k: 0 for k, v in case.seeds[i].items() if v is None}
        if missing and not brute(case.atoms, graph, seed | missing):
            unbound = True
    return dict(default_scope=int(wrong_graph), unbound_as_id=int(unbound),
                dropping_optional=int(truth.combine([False] * len(truth.rows), lose_optional=True)
                                      != truth.expected),
                projection_as_set=int(truth.expected.total() != len(truth.expected)))


def score(truth, proposed, budget):
    require(proposed.keys() == {"key", "frames", "bag_sha256"} and proposed["key"] == truth.case.key
            and proposed["bag_sha256"] == truth.sha, "different case or bag")
    return check(truth, proposed["frames"], budget)


def compare(truths, schedule_digest, trace):
    require(trace.keys() == {"format", "schedule_sha256", "budget", "requests"}
            and trace["format"] == "guard-trace-v1" and trace["schedule_sha256"] == schedule_digest
            and integer(trace["budget"]) and trace["budget"] <= 2048, "trace identity")
    total = Counter()
    for truth, record in zip_longest(truths, trace["requests"]):
        require(truth is not None and record is not None, "request coverage")
        total.update(score(truth, record, trace["budget"]))
    return total
