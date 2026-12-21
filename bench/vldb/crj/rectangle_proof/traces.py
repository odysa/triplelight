"""Independent small trace replay for minimum-root and maximum-matching controls."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from ..oracle.cut import minimum
from .rectangle_checks import _staircase
from .walks import Snapshot, term, verdict


STRATEGIES = ("cover", "cover-reverse", "matched")


def _covers(pairs, prefer_reverse):
    """Enumerate subsets of the smaller shore, forcing the rest of each cover."""
    sources, targets = {s for s, _ in pairs}, {t for _, t in pairs}
    flip = len(sources) > len(targets)
    shore = sorted(targets if flip else sources)
    if len(shore) > 16:
        raise ValueError("small-trace enumeration limit")
    best = None
    for mask in range(1 << len(shore)):
        selected = {v for i, v in enumerate(shore) if mask & (1 << i)}
        if flip:
            left, right = {s for s, t in pairs if t not in selected}, selected
        else:
            left, right = selected, {t for s, t in pairs if s not in selected}
        rank = len(left) + len(right), -(len(right) if prefer_reverse else len(left))
        if best is None or rank < best:
            best, cover = rank, (left, right)
    return cover


def _expect(computed, observed, field):
    if json.dumps(computed, separators=(",", ":")) != json.dumps(observed, separators=(",", ":")):
        raise ValueError(f"incorrect {field}")


def check(graph, batch, trace, strategy, log):
    if strategy not in STRATEGIES:
        raise ValueError("unexpected matching strategy")
    plus, inverse = batch["plus"], batch["inverse"]
    if type(plus) is not bool or type(inverse) is not bool:
        raise ValueError("invalid path settings")
    pairs = list(dict.fromkeys((term(s), term(t)) for s, t in batch["pairs"]))
    free, active = [], []
    for s, t in pairs:
        answer = graph.free(s, t, plus)
        if answer is not None:
            free.append([s, t, answer])
        else:
            active.append((s, t))
    reverse = strategy == "cover-reverse"
    left, right = _covers(active, reverse)
    nu = len(left) + len(right)
    both = strategy == "matched"
    if both:
        # Any maximum matching is legal. Prove cardinality by the enumerated
        # cover, then require stable order within the two subsequences.
        prefix = trace["pairs"][len(free):len(free) + nu]
        edges = {(term(s), term(t)) for s, t in prefix}
        if len({s for s, _ in edges}) != nu or len({t for _, t in edges}) != nu:
            raise ValueError("claimed prefix is not a maximum matching")
        scheduled = [p for p in active if p in edges] + [p for p in active if p not in edges]
    else:
        scheduled = active

    events = []
    decisions = [[0, s, t, "zero", value] for s, t, value in free]
    position = Counter()
    opened = set(), set()
    rounds = 0
    for s, t in scheduled:
        paths = graph.paths(s, t, inverse)
        roles = (0, s), (1, t)
        direction = int(s not in left or (t in right and reverse))
        sides = (0, 1) if both else (direction,)
        for side in sides:
            opened[side].add(roles[side][1])
        while True:
            x, y = (position[key] for key in roles)
            if both:
                answer = verdict(*paths, x, y, True)
            else:
                path = paths[direction]
                depth = position[roles[direction]]
                goal = s if direction else t
                if path.reaches(goal, depth):
                    answer = ("reverse" if direction else "forward"), True
                else:
                    answer = ("exhaust", False) if path.done(depth) else None
            if answer is not None:
                decisions.append([rounds, s, t, *answer])
                break
            rounds += 1
            for side in sides:
                key = roles[side]
                _, item = paths[side].events[position[key]]
                position[key] += 1
                events.append([rounds, s, t, "fr"[side], key[1], position[key], item,
                               paths[side].done(position[key])])

    expected = dict(v=1, strategy=strategy, plus=plus, inverse=inverse,
                    predicate_known=graph.known, pairs=[d[1:3] for d in decisions],
                    zero=free, events=events, decisions=decisions)
    for key, value in expected.items():
        _expect(value, trace[key], key)
    truth = graph.closure({s for s, _ in pairs}, plus, inverse)
    if any(answer != (t in truth[s]) for _, s, t, _, answer in decisions):
        raise ArithmeticError("decision differs from graph closure")
    model = "meeting" if both else "direct"
    certs = {p: _staircase(graph, set(), *p, plus, inverse, model) for p in pairs}
    opt = minimum(certs).cost
    if len(events) < opt or both and len(events) > 2 * opt:
        raise ArithmeticError("wrong certificate work")
    meta = dict(strategy=strategy, events=len(events), rounds=rounds, matched_pairs=nu,
                opened_forward=len(opened[0]), opened_reverse=len(opened[1]))
    for key, value in meta.items():
        _expect(value, log[key], "dispatch " + key)
    return dict(**meta, optimum=opt, pairs=len(pairs), input_rows=len(batch["pairs"]),
                matches=sum(t in truth[s] for s, t in batch["pairs"]), zero=len(free))


def validate(directory, *, strategies=STRATEGIES, checker=check):
    def load(name):
        return list(map(json.loads, (directory / name).read_bytes().splitlines()))

    (data,) = load("graph.json")
    graph = Snapshot(data["nodes"], data["edges"], known=data["predicate_known"])
    batches = load("batches.jsonl")
    results = []
    for strategy in strategies:
        traces = load(strategy + ".trace")
        logs = [row for row in load(strategy + ".dispatch") if row["eligible"]]
        for i, (batch, trace, log) in enumerate(zip(batches, traces, logs, strict=True)):
            try:
                result = checker(graph, batch, trace, strategy, log)
            except (ValueError, ArithmeticError) as error:
                raise ValueError(f"batch {i} in {strategy}: {error}") from error
            results.append(dict(batch=i, **result))
    names = ["graph.json", "batches.jsonl", *(s + ".trace" for s in strategies)]
    return dict(sha256={name: hashlib.sha256((directory / name).read_bytes()).hexdigest()
                        for name in names}, results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private", type=Path)
    print(json.dumps(validate(parser.parse_args().private), sort_keys=True, indent=2))
