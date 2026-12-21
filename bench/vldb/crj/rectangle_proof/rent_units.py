"""Cross-check native adaptive guards, delayed obligations and partial continuations."""
import argparse
from itertools import product
import json
from pathlib import Path
import re

from .contact_traces import _certificate, _first, _prepare
from .probe_traces import _Replay
from .rectangle_checks import _staircase, oracle
from .rent import ADAPTIVE, replay
from .traces import _expect
from .walks import Snapshot


SHAPES = ("bridge", "credit", "anchor", "negative", "shift")
PLANS = ("retire", "switch", *ADAPTIVE)


def fixture(name, n):
    if name not in SHAPES or n < 8:
        raise ValueError("unsupported graph")
    m = n - int(name == "credit")
    start = n - m
    active = {"negative": 0, "shift": n // 4}.get(name, m)
    left = {3 * n + 1 + i: 1 + i % 3 for i in range(n)}
    right = {4 * n + 1 + j: 1 + j % 5 for j in range(n)}
    edges = [(s, i + 2) for i, s in enumerate(left) if i < m]
    edges.extend((x + 2, 1) for x in range(active))
    for j, t in enumerate(right):
        if j >= start:
            edges.extend(((1, j + n + 2), (j + n + 2, t)))
    extra = 0
    if name == "credit":
        edges.extend(((max(left), 2 * n + 2), (2 * n + 2, min(right))))
        extra = left[max(left)] * right[min(right)]
    if name == "anchor":
        left[5 * n + 1] = 3
        edges.extend((d, n + 2) for d in range(2 * n + 2, 2 * n + 2 + n // 2))
        edges.append((max(left), n + 2))
        extra = left[max(left)] * right[min(right)]
    count = sum(list(left.values())[:active]) * sum(list(right.values())[start:]) + extra
    optimum = {"negative": 3 * n, "anchor": 6 * n + 5, "credit": 6 * n + 4}.get(name, 6 * n)
    return Snapshot(range(1, 5 * n + 2), edges), left, right, count, optimum


class Grid:
    """Compare the same weighted input with a full retained execution."""

    def __init__(self, name, n, inverse, *, make=fixture, execute=replay):
        g, a, b, self.count, self.optimum = make(name, n)
        self.execute = execute
        self.graph, self.inverse = g, inverse
        self.left, self.right = (b, a) if inverse else (a, b)
        self.closure = g.closure(self.left, True, inverse)
        scalar = sum(x * y for u, x in self.left.items()
                     for v, y in self.right.items() if v in self.closure[u])
        if scalar != self.count:
            raise ArithmeticError("independent weighted closure disagrees")
        if n <= 16:
            exact = oracle(g, self.left.items(), self.right.items(), inverse=inverse, model="meeting")
            if exact[:2] != (self.count, self.optimum):
                raise ArithmeticError("price formula disagrees with full staircase cut")
        self.proofs = {}
        self.tape = None

    def measure(self, policy, *, stop=None, **limits):
        m, n = len(self.left), len(self.right)
        job = _Replay(self.graph, self.inverse, m < n)
        rows, columns = map(list, (self.left, self.right) if m >= n else (self.right, self.left))

        def pair(s, t):
            return (t, s) if job.row else (s, t)

        prefix = _prepare(job, rows, columns, pair, True)
        complete, counters = _certificate(job, rows, columns, pair, True)
        if complete:
            raise ArithmeticError("unexpected certificate")
        prefix.update({k: counters[k] for k in ("included", "direct", "meet", "single", "skipped")})
        prefix.update(policy=policy, groups=len(set(_first(job, job.anchor).values())),
                      events=len(job.events), edges=sum(e[6] is not None for e in job.events),
                      matched=len(columns), probes=job.extras, reserved=job.reserved,
                      transposed=bool(job.row), live_columns=len(columns),
                      index_declined=limits.get("declined", False))
        visits, decisions, fields = self.execute(job, rows, columns, self.closure, policy, **limits)
        refusal = limits.get("refusal")
        if self.tape is None:
            if refusal is not None:
                raise ValueError("an unlimited control must precede refusal checks")
            self.tape = job.events
        if self.tape[:refusal] != job.events:
            raise ArithmeticError("event sequence changed across controls")
        for key, _ in job.groups:
            if key not in self.proofs:
                self.proofs[key] = _staircase(self.graph, set(), *key, True, self.inverse, "meeting")
        bound = None
        if refusal is None:
            bound = job.packing(self.proofs)
            if not bound <= self.optimum <= len(job.events) <= 2 * bound:
                raise ArithmeticError("event packing or offline price disagrees")

        tape, pairs, rounds = job.events, len(visits), job.rounds
        if stop is not None:
            # One-shot refusal between the two purchases of an ordinary
            # pair. No new reservation or column retirement on this shape.
            if prefix["reserved"] or not fields.get("rent_state") == "denied":
                raise ValueError("unexpected partial path")
            tape = tape[:stop]
            rounds = tape[-1][0]
            pairs = sum(d[0] < rounds for d in decisions)
            if (job.events[stop][0] != rounds or decisions[pairs][1:3] != tape[-1][1:3]
                    or tape[-1][3] != "fr"[job.anchor]):
                raise ArithmeticError("refusal did not interrupt the reported unresolved cell")
        stop = stop or refusal
        prefix.update(redeemed=job.redeemed, bulk=0 if stop else m * n - pairs)
        checks = dict(v=1, strategy="meeting", eligible=True, reason="capacity" if stop else "eligible",
                      rows=sum(self.left.values()) * sum(self.right.values()), sources=m,
                      targets=n, pairs=pairs, plus=True, inverse=self.inverse, predicate_known=True,
                      events=len(tape), edges=sum(x[6] is not None for x in tape), seeks=len(tape),
                      rounds=rounds, fallback=bool(stop), contact="refused" if stop else "meeting")
        checks.update({"contact_" + k: v for k, v in prefix.items()})
        checks.update(fields)
        return checks, bound if not stop else None


def _trial(grid, name, n, log, cap=None):
    policy = log["contact_policy"]
    limits = {}
    if cap is not None:
        if log["peak_bytes"] > cap:
            raise ArithmeticError("reported peak exceeded limit")
        limits = dict(denied=log["rent_state"] == "denied", rank_stop=log.get("rank_limited_at"),
                      release=log.get("rank_released_calls"), stop=log["events"] if log["fallback"] else None)
    expected, packing = grid.measure(policy, **limits)
    for key, value in expected.items():
        _expect(value, log[key], f"{name} {n} {grid.inverse} {policy} {cap} {key}")
    for key in log:
        if key.startswith(("rank_", "mask_", "rent_", "contact_")) and key not in expected:
            if not key.endswith("_ns"):
                raise ValueError(f"unexpected counter {key}")
    return dict(name=name, n=n, capacity=cap, reference_count=grid.count, optimum=grid.optimum,
                packing=packing, observed_peak=log["peak_bytes"], **expected)


def verify(capture):
    rows, pressure = {}, {}
    for line in capture.read_text().splitlines():
        before, _, raw = line.partition("{")
        key = re.search(r"contact_rent (\w+) (\d+) (Row|Column) $", before)
        limit = re.search(r"contact_rent_pressure bridge 127 (\d+) $", before)
        if key or limit:
            record = json.loads("{" + raw)
            if key:
                name, n, direction = key.groups()
                group = rows.setdefault((name, int(n), direction == "Column"), {})
                label = record["contact_policy"]
            else:
                label, group = int(limit[1]), pressure
                if record["contact_policy"] != "rent":
                    raise ValueError("unexpected pressure policy")
            if label in group:
                raise ValueError("duplicate control")
            group[label] = record
    if rows.keys() != set(product(SHAPES, (8, 16, 127, 256), (False, True))):
        raise ValueError("incomplete diagnostic panel")
    results = []
    for (name, n, inverse), records in sorted(rows.items()):
        if records.keys() != set(PLANS):
            raise ValueError("incomplete plan set")
        grid = Grid(name, n, inverse)
        results.extend(_trial(grid, name, n, records[p]) for p in PLANS)
        if (name, n, inverse) == ("bridge", 127, False):
            peak = records["retire"]["peak_bytes"]
            if pressure.keys() != {peak + gap for gap in (-1, 0, 2048, 8192)}:
                raise ValueError("incomplete pressure panel")
            results.extend(_trial(grid, name, n, log, cap) for cap, log in sorted(pressure.items()))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    print(json.dumps(verify(parser.parse_args().capture), sort_keys=True))
