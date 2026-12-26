"""Bind aggregate bounds to private, byte-checked records from the registered panel."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
import json
import re

from ....wdbench.prepare import cases, digest
from .. import prices, subset
from ..capture import POLICIES
from ..measure import demand_identity
from ..refine import Budget
from ..report import check
from .bounds import reconstruct


@dataclass
class _Record:
    typed: int | None
    state: str
    historical: dict | None = None
    initial: list | None = None
    tape: dict | None = field(default=None, repr=False)
    bounds: dict | None = None


def _relations(source):
    raw = subset.PANEL.read_bytes()
    check(digest(raw) == subset.PIN, "changed query registration")
    panel = json.loads(raw)["query_sha256"]
    labels = {}
    for case in cases(source, "full"):
        if case.key in panel:
            check(digest(case.query) == panel[case.key], "wrong registered query")
            # As in measure.receipt, a fixed site may repeat the same path.
            ((iri, op),) = set(re.findall(rb"<([^<>]+/(?:P279|P361))>\)([+*])", case.query))
            labels[case.key] = iri, op == b"+"
    check(labels.keys() == panel.keys(), "incomplete predicate registration")
    return labels


def _read(folder, stream, arm, catalog):
    audit = subset.audit(folder, stream)
    check(audit["panel"] == "crj" and audit["strategy"] == arm and audit["private_bytes_checked"],
          "expected matching private evidence")
    _, samples = subset.load(folder)
    old = subset.certified(arm)
    for request, sample in zip(audit["requests"], samples, strict=True):
        key = request["id"]
        check(key == sample["case"], "changed query order")
        row = _Record(request["stages"]["typed_rows"], request["evidence"])
        if row.state == "identical_transcript":
            entry = catalog[arm, key]
            check(all(request[k] == entry[k] for k in prices.SHAPE)
                  and request["opt"] == entry["prices"]["events"]["historical_opt"], "changed model")
            row.historical = entry
            item = sample["crj_tape"]
            check(item["sha256"] == entry["trace_sha256"], "different private frame")
            # subset.audit already streamed and verified every byte, including
            # expanded frames. Keep those outside the small replay population.
            if (item["bytes"] > 4 << 20 or request["events"] > Budget().events
                    or request["pairs"] > Budget().pairs):
                row.state = "digest_only"
            else:
                stream.seek(item["offset"])
                raw = stream.read(item["bytes"])
                check(digest(raw) == item["sha256"] == entry["trace_sha256"], "changed private record")
                tape = json.loads(raw, object_pairs_hook=subset.unique)
                check(tape["strategy"] == arm and demand_identity(tape) == entry["demand_sha256"]
                      and prices.recount(tape["events"]) == entry["memo"], "wrong demand or paid counters")
                row.state = "replayed"
                row.tape = tape
                row.initial = old[key]["bound"]["initial"]
        yield key, row


def _intervals(rows):
    if not rows:
        return None
    report = {}
    for name in prices.PRICES:
        intervals = [r.bounds["prices"][name] for r in rows]
        paid = sum(r.historical["prices"][name]["paid"] for r in rows)
        lower = sum(b.lower for b in intervals)
        upper = sum(b.upper for b in intervals)
        for row, b in zip(rows, intervals, strict=True):
            old = row.historical["prices"][name]
            check(b.lower <= old["historical_opt"] <= b.upper <= old["paid"], "inconsistent historical cut")
        report[name] = dict(paid=paid, lower=lower, upper=upper, fixed=sum(b.lower == b.upper for b in intervals),
                            ratio_min=str(Fraction(paid, upper)), ratio_max=str(Fraction(paid, lower)),
                            lower_witness=all(b.lower == b.forced for b in intervals),
                            upper_witness=all(b.forced == b.upper or r.bounds["upper_constructed"]
                                               for r, b in zip(rows, intervals, strict=True)))
    deltas = [r.bounds["one_edge_delta"] for r in rows if r.bounds["one_edge_delta"] is not None]
    return dict(requests=len(rows), prices=report, initially_fixed_events=sum(r.initial[0] == r.initial[1] for r in rows),
                extra_predecessor=dict(checked=len(deltas), changed=sum(x != 0 for x in deltas),
                                       total_event_opt_delta=sum(deltas)))


def _summary(rows):
    matched = [r.historical for r in rows if r.historical is not None]
    verified = [r.historical for r in rows if r.historical is not None and r.typed is not None]
    projected = [r for r in rows if r.bounds is not None]
    return dict(requests=len(rows), typed_answers=sum(r.typed is not None for r in rows),
                typed_rows=sum(r.typed for r in rows if r.typed is not None),
                dispositions=Counter(r.state for r in rows),
                historical=dict(matched=prices.totals(matched), typed_matches=prices.totals(verified),
                                full_panel=prices.totals(verified) if len(verified) == len(rows) else None),
                visible=_intervals(projected), visible_typed=_intervals([r for r in projected if r.typed is not None]))


def audit(inputs, pool_source=None):
    """Read complete evidence for each supplied arm. Return counts and price intervals only."""
    check(inputs and set(inputs) <= set(POLICIES), "expected paired or meeting inputs")
    catalog = prices.catalog()
    labels = _relations(pool_source) if pool_source else None
    groups, arms = defaultdict(list), {}
    for arm, (folder, path) in inputs.items():
        arms[arm] = []
        with path.open("rb") as stream:
            for key, row in _read(folder, stream, arm, catalog):
                arms[arm].append(row)
                if row.tape is not None:
                    group = arm, key
                    if labels is not None:
                        group, plus = labels[key]
                        check(row.tape["plus"] is plus, "unexpected path operator")
                    groups[group].append(row)
    for rows in groups.values():
        results = reconstruct([r.tape for r in rows])
        for row, report in zip(rows, results, strict=True):
            check(row.initial == report["initial"], "changed initial event bounds")
            row.bounds = report
    return dict(scope="predicate" if labels is not None else "request",
                arms={arm: _summary(rows) for arm, rows in arms.items()})
