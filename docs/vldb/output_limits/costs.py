"""Separate delivery floors, a conditional complete-buffer model and the recorded attempt status."""

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import json

from .columns import Columns
from audit_pack import LIMITS, require
from factor_hdt_bounds import array_floor, fixed_width

ROWS, JSON, BUFFER = LIMITS["max_rows"], LIMITS["max_bytes"], 1 << 30
RESULT_LIMITS = {"oversized_rows", "oversized_bytes"}
EXECUTION = {"memory_limit", "timeout", "client_timeout"}


@dataclass(frozen=True)
class Width:
    framing: int
    stride: int
    buffer_stride: int

    def price(self, n):
        require(type(n) is int and n >= 0, "invalid cardinality")
        body = self.framing + (2 if n == 0 else 1 + self.stride * n)
        buffer = self.buffer_stride * n
        return Counter(checked=1, rows=n, json_bytes=body, buffer_bytes=buffer, row_cap=int(n > ROWS),
                       json_cap=int(body > JSON), json_only=int(body > JSON and n <= ROWS),
                       delivery=int(n > ROWS or body > JSON), buffer_cap=int(buffer > BUFFER),
                       buffer_only=int(buffer > BUFFER and n <= ROWS and body <= JSON))


@lru_cache(maxsize=128)
def width(columns: Columns):
    names, required = columns.projected, columns.required
    require(len(names) == len(set(names)) and len(required) == len(set(required)) and set(required) <= set(names),
            "invalid column set")
    minimal = dict(head=dict(vars=names), results=dict(bindings=[]))
    framing = len(json.dumps(minimal, separators=(",", ":")).encode()) - 2
    stride = array_floor(1, required) - 1 if required else 3
    buffer_stride = fixed_width(1, names) if names else 24
    return Width(framing, stride, buffer_stride)


def stage(status):
    if status == "ok":
        return "typed"
    if status in EXECUTION:
        return "execution_limit"
    if status in RESULT_LIMITS:
        return "delivery_limit"
    return status


@dataclass(frozen=True)
class Proof:
    source: str
    exact: int | None
    threshold: bool

    def kind(self):
        if self.source == "conflict":
            return "conflict"
        if self.exact is not None:
            return "exact"
        return "threshold" if self.threshold else "unknown"

    def floor(self):
        if self.kind() == "conflict":
            return None
        return self.exact if self.exact is not None else (ROWS + 1 if self.threshold else None)

    def native(self, count):
        if count is None:
            return "no_size"
        if self.source == "conflict":
            return "conflict"
        if self.exact is not None:
            return "agree" if self.exact == count else "mismatch"
        if self.threshold:
            return "above_threshold" if count > ROWS else "mismatch"
        return "unverified"


def outcome(row):
    return "ok" if isinstance(row.outcome, list) else row.outcome


def exposures(keys, widths, proofs):
    counts = Counter()
    exact, threshold = Counter(), Counter()
    for key in keys:
        resolution = proofs[key]
        counts[resolution.kind()] += 1
        n = resolution.floor()
        if n is not None:
            target = threshold if resolution.exact is None else exact
            target.update(widths[key].price(n))
    require(counts["exact"] == exact["checked"] and counts["threshold"] == threshold["checked"],
            "overlapping tiers")
    excluded = exact["delivery"] + threshold["delivery"]
    return dict(assigned=sum(counts.values()), sources=counts, exact=exact, threshold=threshold,
                delivery_excluded=excluded, upper_bound=sum(counts.values()) - excluded)


def account(records, widths, proofs, bags):
    """Account once per assignment. Unknowns never contribute zero-valued observations."""
    status, source, sizes, matches = Counter(), Counter(), Counter(), Counter()
    native, conditioned, wall = Counter(), Counter(), Counter()
    discrepancies = Counter()
    native_only = 0
    for row in records:
        key, code = row.case, outcome(row)
        status[code] += 1
        known = proofs[key]
        source[known.kind()] += 1
        agreement = known.native(row.rows)
        sizes[agreement] += 1
        if code == "ok":
            matches["match" if key in bags and bags[key][1] == row.outcome else "no_match"] += 1
        if agreement in ("above_threshold", "unverified"):
            observed = widths[key].price(row.rows)
            native.update(observed)
            if agreement == "unverified":
                native_only += observed["delivery"]
        n = known.floor()
        if n is None:
            tier = "unresolved"
        else:
            cost = widths[key].price(n)
            conditioned.update(cost)
            if code in ("ok", "unsupported_bnode") and cost["delivery"]:
                discrepancies["complete_exceeds_cap"] += 1
            if code == "oversized_rows" and known.exact is not None and n <= ROWS:
                discrepancies["row_limit_below_cap"] += 1
            tier = "delivery_excluded" if cost["delivery"] else "no_exclusion"
        wall[tier] += row.wall_ns
    require(sum(status.values()) == sum(source.values()) == sum(sizes.values()) == len(records),
            "status partition")
    require(sum(wall.values()) == sum(row.wall_ns for row in records), "clock partition")
    require(source["exact"] + source["threshold"] == conditioned["checked"], "floor partition")
    require(sizes["unverified"] + sizes["above_threshold"] == native["checked"], "native-size partition")
    return dict(assigned=len(records), statuses=status, references=source, worker_sizes=sizes, typed=matches,
                independent_floors=conditioned, unverified_exact=native, attempt_wall_ns=wall,
                extra_native_exclusions=native_only, contradictions=discrepancies)


def panel(rows, widths, proofs, bags):
    require([r.case for r in rows] == list(widths) == list(proofs), "case order")

    def group(stream):
        return account(stream, widths, proofs, bags)

    distinct = {outcome(r) for r in rows}
    by_status = {s: group([r for r in rows if outcome(r) == s]) for s in sorted(distinct)}
    stages = {stage(s) for s in distinct}
    by_stage = {}
    for name in sorted(stages):
        subtotal = group([r for r in rows if stage(outcome(r)) == name])
        by_stage[name] = dict(assigned=subtotal["assigned"], delivery_excluded=subtotal["independent_floors"]["delivery"],
                              attempt_wall_ns=subtotal["attempt_wall_ns"])
    require(sum(v["assigned"] for v in by_status.values()) == sum(v["assigned"] for v in by_stage.values())
            == len(rows), "stage partition")
    return dict(all=group(rows), by_status=by_status, by_stage=by_stage)


def cap_grid(widths, proofs):
    """Monotone upper envelope from certified lower bounds only."""
    answers = []
    for key, proof in proofs.items():
        rows = proof.floor()
        if rows is not None:
            answers.append((rows, widths[key].price(rows)["json_bytes"]))
    grid = []
    for row_cap in (ROWS, 1_000_000, None):
        for byte_cap in (1 << 20, JSON, 256 << 20, None):
            rows = size = both = 0
            for n, body in answers:
                over_n = row_cap is not None and n > row_cap
                over_b = byte_cap is not None and body > byte_cap
                rows += over_n
                size += over_b
                both += over_n and over_b
            grid.append(dict(max_rows=row_cap, max_bytes=byte_cap, rows_only=rows - both, bytes_only=size - both,
                             both=both, upper_bound=len(proofs) - rows - size + both))
    return grid

def comparison(widths, proofs, blanks):
    """Apply the original rejection of blank terms only after the independent delivery test."""
    require(blanks <= proofs.keys(), "unknown blank case")
    all_answers = exposures(proofs, widths, proofs)
    known = {key for key in blanks if proofs[key].kind() == "exact"}
    blocked = exposures(known, widths, proofs)["delivery_excluded"]
    extra = len(known) - blocked
    return dict(blank_inputs=len(blanks), checked=len(known), overlap_delivery=blocked, additional=extra,
                upper_bound=all_answers["upper_bound"] - extra)
