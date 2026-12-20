"""Candidate scheduling models. None calls the executor or the brute-force bag interpreter."""
from bisect import bisect_left
from collections import defaultdict, deque
from itertools import combinations

POLICIES = ("star1", "pairwise", "two_sweeps", "stale", "shared", "defer")


def schedule(case, seed, policy):
    """Yield a count request or an ordered support projection, stop only on exhaustion."""
    star = policy == "star1"
    if star and (case.scope != "default" or seed or len(case.seeds) != 1):
        return
    columns = defaultdict(list)
    for i, atom in enumerate(case.atoms):
        for col, term in enumerate(atom):
            if isinstance(term, str) and term not in seed:
                columns[term].append((i, col))
    shared = {variable: entries for variable, entries in columns.items() if len(entries) > 1}
    late = []
    if star:
        # This fixture consists of one isolated star and one separate
        # factor, or a non-star cycle with two repeated variables.
        if len(shared) != 1:
            return
    else:
        covered = {i for entries in shared.values() for i, _ in entries}
        for i, atom in enumerate(case.atoms):
            if i in covered:
                continue
            if policy == "defer" and all(x in columns for x in (atom[0], atom[2])):
                late.append(i)
            elif (yield ["count", i]) == 0:
                return
    for entries in shared.values():
        groups = combinations(entries, 2) if policy == "pairwise" else [entries]
        for group in groups:
            lower = 0
            previous = {}
            passes = 0
            while True:
                passes += 1
                start = lower
                for i, col in group:
                    if policy in ("stale", "shared", "defer") and previous.get((i, col)) == lower:
                        continue
                    successor = yield ["seek", i, col, lower]
                    if successor is None:
                        return
                    previous[i, col] = successor
                    lower = successor
                if start == lower or (passes == 2 and policy in ("star1", "two_sweeps")):
                    break
    for i in late:
        if (yield ["count", i]) == 0:
            return


class Supports:
    def __init__(self, atoms, graph, bound):
        self.rows = []
        for atom in atoms:
            fixed = [term if isinstance(term, int) else bound.get(term) for term in atom]
            self.rows.append([edge for edge in graph
                              if all(t is None or t == x for t, x in zip(fixed, edge, strict=True))])

    def answer(self, command):
        rows = self.rows[command[1]]
        if command[0] == "count":
            return len(rows)
        keys = sorted({row[command[2]] for row in rows})
        i = bisect_left(keys, command[3])
        return keys[i] if i < len(keys) else None


def cache_key(case, name, seed):
    relevant = {term for atom in case.atoms for term in atom if isinstance(term, str)}
    return name, tuple(sorted((k, v) for k, v in seed.items() if k in relevant))


def run(case, frames, policy, budget):
    """One shared budget for the whole case. Round robin across active scopes and input rows."""
    streams, records, seen = deque(), [], {}
    for j, (_, name, seed, graph) in enumerate(frames):
        key = cache_key(case, name, seed)
        if policy in ("shared", "defer") and key in seen:
            records.append(dict(reuse=seen[key]))
            continue
        seen[key] = j
        stream = schedule(case, seed, policy)
        command = next(stream, None)
        records.append(dict(steps=[]))
        if command:
            streams.append((j, Supports(case.atoms, graph, seed), stream, command))
    while budget > 0 and streams:
        j, support, stream, command = streams.popleft()
        answer = support.answer(command)
        records[j]["steps"].append([*command, answer])
        budget -= 1
        try:
            command = stream.send(answer)
        except StopIteration:
            continue
        streams.append((j, support, stream, command))
    return records
