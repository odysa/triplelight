"""Rebuild frame-order traces from weighted chains, including interrupted prefixes."""
from hashlib import sha256
import json
from pathlib import Path
from struct import pack
import sys

from .walks import Snapshot
from .window_space import Space


def chains(n, depth, column):
    arcs = []
    width = depth + 1
    sources = range(2, n * width + 2, width)
    targets = range(n * width + 2, 2 * n * width + 2, width)
    for s, t in zip(sources, targets, strict=True):
        for i in range(depth):
            arcs.extend(((s + i, s + i + 1), (t + i + 1, t + i)))
        arcs.extend(((s + depth, 1), (1, t + depth)))
    graph = Snapshot(range(1, 2 * n * width + 2), arcs)
    return graph, (targets, sources) if column else (sources, targets)


class _Cursor:
    def __init__(self, stream):
        self.stream = stream
        self.depth = 0
        self.seen = set()
        self.done = False

    def advance(self):
        v, self.done = next(self.stream)
        self.depth += 1
        if v is not None:
            self.seen.add(v)
        return v

    def proof(self, other, s, t):
        if t in self.seen:
            return b"forward"
        if s in other.seen:
            return b"reverse"
        if self.done or other.done:
            raise AssertionError("unproved positive in a chain product")
        if not self.seen.isdisjoint(other.seen):
            return b"meet"
        return None


def frames(n, depth, column):
    """Record through each physical event and each settled cell in logical order."""
    graph, (rows, columns) = chains(n, depth, column)
    forward = {s: _Cursor(graph.stream(column, s)) for s in rows}
    reverse = {t: _Cursor(graph.stream(not column, t)) for t in columns}
    digest = sha256()
    state = dict(events=0, edges=0, rounds=0, pairs=0, resumed=0, diagonal=0)
    hub = 2 * depth + 1

    def step(cursor, side):
        v = cursor.advance()
        state["events"] += 1
        state["edges"] += int(v is not None)
        digest.update(pack("<BBBQQQ", 1, side, cursor.done, state["rounds"], cursor.depth, v or 0))

    for s, t in zip(rows, columns, strict=True):
        state["rounds"] += 1
        step(forward[s], 0)
        step(reverse[t], 1)

    for i, (s, left) in enumerate(forward.items()):
        state["resumed"] += 1
        for j, (t, right) in enumerate(reverse.items()):
            digest.update(pack("<BQQ", 0, s, t))
            while (reason := left.proof(right, s, t)) is None:
                short = int(left.depth < hub) + int(right.depth < hub)
                if short != 1 + int(i == j):
                    raise ArithmeticError("diagonal accounting disagrees")
                state["diagonal"] += i == j
                state["rounds"] += 1
                step(right, 1)
                yield state, digest
                step(left, 0)
                yield state, digest
            digest.update(bytes((2, 1, len(reason))) + reason)
            state["pairs"] += 1
            if i == j and (left.depth != hub or right.depth != hub):
                raise ArithmeticError("diagonal did not synchronize")
    maximum = 2 * n + 8 * depth * n - 4 * depth - 2 * min(depth - 1, 2)
    if n >= 2 and (state["events"] > maximum or
                   (state["events"] == maximum) != (n >= 2 * depth - 7)):
        raise ArithmeticError("sharp chain bound disagrees")
    if state["rounds"] != n + 4 * depth * n - state["diagonal"]:
        raise ArithmeticError("unaccounted paired rounds")
    yield state, digest


def boundary():
    counts = dict(strict=0, equal=0)
    for d in range(1, 21):
        for n in range(2, 2 * d + 4):
            for state, _ in frames(n, d, column=False):
                pass
            # The first diagonal always consumes 2d paired advances.
            counts["equal" if state["diagonal"] == 2 * d + min(d - 1, 2) else "strict"] += 1
    return counts


def audit(lines):
    groups = {}
    for line in lines:
        name, _, data = line.partition("{")
        if "contact_window" not in name:
            continue
        test, kind, n, d, sweep, *cap = name[name.index("contact_window"):].split()
        if kind != "chains" or sweep not in ("Row", "Column"):
            raise ValueError("unexpected test case")
        if test != ("contact_window_pressure" if cap else "contact_window"):
            raise ValueError("expected a cap only on pressure cases")
        groups.setdefault((int(n), int(d), sweep), []).append(
            (int(cap[0]) if cap else None, json.loads("{" + data)))
    if set(groups) != {(n, d, s) for n, d in [(12, 2), (208, 9), (208, 21)]
                      for s in ("Row", "Column")}:
        raise ValueError("missing chain cases")
    result = []
    for (n, d, sweep), attempts in sorted(groups.items()):
        controls = ("retire", "sorted", "window", "compact")
        spaces = {p: Space(n, p) for p in controls}
        evidence = {}
        column = sweep == "Column"
        for state, digest in frames(n, d, column):
            for model in spaces.values():
                model.advance(state)
                if model.high[-1][1] == state["events"] and state["events"] not in evidence:
                    evidence[state["events"]] = dict(state, demand_sha256=digest.hexdigest())
        evidence[None] = dict(state, demand_sha256=digest.hexdigest())
        expected = sum(i % 3 + 1 for i in range(n)) * sum(i % 5 + 1 for i in range(n))
        summary = dict(n=n, depth=d, sweep=sweep, count=expected, optimum=(4 * d + 2) * n,
                       diagonal_rounds=state["diagonal"], attempts=[])
        for slot, (policy, (cap, log)) in enumerate(zip(
                controls * (2 if n > 192 else 1), attempts, strict=True)):
            model = spaces[policy]
            limit = spaces["compact"].limit(None)[0] if slot >= 4 else None
            if cap != limit:
                raise ValueError("expected cap at compact peak")
            peak, failed_event, denied = model.limit(limit)
            cut = evidence[failed_event]
            refused = failed_event is not None
            fields = {k: cut[k] for k in ("events", "edges", "rounds", "pairs", "demand_sha256")}
            saved = dict(fields, policy=policy, cap=cap, peak_bytes=peak, denied_total=denied,
                         refused=refused, factor_bytes=model.factor)
            fields.update(v=1, strategy="meeting", eligible=True, rows=expected, plus=True,
                          inverse=column, seeks=cut["events"], sources=n, targets=n,
                          contact_matched=n, contact_events=2*n, contact_edges=2*n,
                          contact_groups=n, contact_live_columns=n, contact_policy=policy,
                          contact_index_bytes=model.linked, contact_index_declined=False,
                          contact_transposed=False, factor_bytes=model.factor,
                          factor_request=model.factor, peak_bytes=peak, fallback=refused,
                          reason="capacity" if refused else "eligible",
                          contact="refused" if refused else "meeting")
            for item in ("closed_rows", "closed_columns", "negative_pairs", "future_pairs",
                         "replaced_pairs", "forward_pairs", "reserved", "redeemed", "bulk"):
                fields["contact_" + item] = 0
            if policy in ("window", "compact"):
                window = dict(window_bytes=8*n, window_declined=False, window_resumed=cut["resumed"],
                              window_released=model.released)
                fields.update(window)
                saved.update(window)
            for k, v in fields.items():
                if log.get(k) != v:
                    raise ValueError((n, d, sweep, cap, policy, k, log.get(k), v))
            summary["attempts"].append(saved)
        result.append(summary)
    return result


if __name__ == "__main__":
    records = audit(Path(sys.argv[1]).read_text().splitlines())
    print(json.dumps(dict(chains=records, boundary=boundary()), sort_keys=True, indent=2))
