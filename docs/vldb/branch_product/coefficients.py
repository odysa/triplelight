"""Rebuild all missing-parent coefficients and compare the projected masses to independent subject counts."""

from dataclasses import dataclass
from math import prod

from ..wildcard import capture, charge, model, packet
from ..cardinality import java
from factor_diagnostic import encoded
from factor_scope import digest, require

PREFIX = b"plan_trace strategy=count-chain-product "
WORK = {"descriptor_bytes", "seeks", "counts", "live", "missing", "edges", "expanded"}
COMMON = {"out", "us", "descriptor_bytes", "branches", "outcome"}
ARRAYS = {"projected", "coefficients", "tails"}
MAX = (1 << 128) - 1


def counted(shape, totals):
    """Evaluate the multilinear form. A missing predicate supplies the unit factor."""
    n = len(totals)
    require(1 <= n <= 3 and len(shape) == 1 << n)
    model.counts([*shape, *totals])
    return sum(weight * prod(max(1, t) for i, t in enumerate(totals) if not (k >> i) & 1)
               for k, weight in enumerate(shape))


def valid(projected, coefficients, tails):
    require(len(projected) == len(coefficients) == 1 << len(tails))
    model.counts([*tails, *projected, *coefficients])
    for mask, (a, b) in enumerate(zip(projected, coefficients, strict=True)):
        cap = prod(max(1, t) for i, t in enumerate(tails) if (mask >> i) & 1)
        require(a <= b <= a * cap)


@dataclass(frozen=True)
class Stats:
    work: dict
    tails: tuple
    projected: tuple
    coefficients: tuple

    def total(self):
        return counted(self.coefficients, self.tails)

    def summarize(self, original, expected):
        """Distinguish projected support, predicate totals and independently known coefficients."""
        if self.tails != original:
            return "different_tail"
        if list(self.projected) != expected["cells"]:
            return "different_projection"
        if counted(self.projected, self.tails) != expected["lower"]:
            return "different_floor"
        if sum(self.projected) * prod(max(1, v) for v in self.tails) != expected["upper"]:
            return "different_ceiling"
        if self.coefficients == self.projected:
            return "at_floor"
        return "above_floor"


def vector(raw, size, limit=MAX):
    values = tuple(charge.decimal(i) for i in raw.split(","))
    require(len(values) == size and max(values) <= limit)
    return values


def decode(raw, job, mode):
    stages = [line[len(PREFIX):] for line in raw.splitlines() if line.startswith(PREFIX)]
    active = mode == "chains" and not job.longer
    if not stages:
        return ("unreported" if active else "ordinary"), None
    require(active and len(stages) == 1 and charge.PREFIX not in raw)
    tokens = stages[0].decode("ascii").split()
    require(tokens[:2] == ["patterns=0", "in=1"])
    entries = [v.split("=", 1) for v in tokens[2:]]
    require(all(len(pair) == 2 for pair in entries))
    attrs = dict(entries)
    require(len(entries) == len(attrs))
    n = job.branches
    require(1 <= n <= 3 and COMMON <= attrs.keys())
    require(charge.decimal(attrs["branches"]) == n and charge.decimal(attrs["descriptor_bytes"]) > 0)
    verdict = attrs["outcome"]
    require(verdict in ("accepted", "overflow", "budget"))
    require(attrs["out"] == str(int(verdict == "accepted")))
    charge.decimal(attrs["us"])
    if verdict == "budget":
        require(attrs.keys() == COMMON)
        return verdict, None
    counters = {k: charge.decimal(attrs[k]) for k in WORK if k in attrs}
    require(counters.keys() == WORK and max(counters.values()) <= MAX)
    require(counters["seeks"] >= counters["expanded"] and counters["counts"] >= counters["expanded"])
    require(counters["expanded"] <= counters["edges"])
    if verdict == "overflow":
        require(attrs.keys() == COMMON | WORK)
        return verdict, counters
    require(attrs.keys() == COMMON | WORK | ARRAYS | {"bits"})
    tails = vector(attrs["tails"], n, (1 << 64) - 1)
    a = vector(attrs["projected"], 1 << n)
    b = vector(attrs["coefficients"], 1 << n)
    valid(a, b, tails)
    require(counters["missing"] <= n * counters["live"] <= counters["edges"] + counters["missing"])
    require(counters["live"] <= sum(a))
    if min(tails) > 1:
        require(counters["expanded"] == counters["edges"])
    if max(tails) <= 1:
        require(counters["expanded"] == 0)
    row = Stats(counters, tails, a, b)
    require(row.total() <= MAX and row.total().bit_length() == charge.decimal(attrs["bits"]))
    return verdict, row


def totals(checkout, folder, signed):
    """Extract the directed suffix counts from the very same authenticated subject scan."""
    probes = packet.inputs(checkout)
    raw = (folder / "scan.out").read_bytes()
    require(digest(raw) == signed["raw"] and signed["plan"] == capture.REGISTERED)
    _, data = java.unpack(raw, len(probes.queries), "scan")
    values = [r["rows"] for r in data]
    require(digest(encoded(values)) == signed["vector"])
    return {lane.key: tuple(values[t[0]] for t in lane.tails)
            for lane in probes.entries if all(len(t) == 1 for t in lane.tails)}
