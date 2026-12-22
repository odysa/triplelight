"""Replay retrospective restrictions and optionally compare the unchanged V7 intervention."""
import argparse
import json
from pathlib import Path

from . import finite, placement, relative
from ..intervention import register, report, verify, wire
from ...cardinality.capture import canonical
from audit_pack import require
from prepare import digest


def aggregate(model, baseline, actual=None):
    proposal = model.forecast(baseline)
    old = proposal.summary()
    totals = dict(old["totals"])
    updated, used = [], set()
    for i, word, before, upper, low, high in relative.transfers(model, baseline, proposal):
        require(i not in used and before <= low <= high <= upper, "invalid restriction")
        used.add(i)
        totals["lower"] += low - before
        totals["upper"] -= upper - high
        totals["exact"] += int(low == high) - int(before == upper)
        record = dict(attempt=i, chain=word, previous=[before, upper], refined=[low, high])
        if actual is not None:
            saved = actual[i]
            require(low <= saved <= high, "escaped refined estimate")
            record["measured"] = saved
        updated.append(record)
    prior_width = old["totals"]["upper"] - old["totals"]["lower"]
    width = totals["upper"] - totals["lower"]
    return dict(initial=old, controls=verify.controls(model, baseline), tightened=totals,
                earlier_width=prior_width, width=width, transfers=updated)


def replay(source, tool, private, *, intervention=None):
    setup = register.prepare(source, tool, private)
    plan, _, model, _, _ = setup
    out = dict(format="anonymous-cache-estimates-v1", registration=register.sealed(plan),
               historical=aggregate(model, model.historical), arithmetic=finite.verify(),
               opaque_placement=placement.validate())
    if intervention is not None:
        trial = report.read(intervention, setup=setup)
        keys = [dict(phase=row["phase"], key=row["key"]) for row in model.historical]
        raw = (intervention / "BASE.out").read_bytes()
        _, before = wire.decode(raw, "BASE", model.graph, model.registration, keys)
        saved = {r["attempt"]: r["removed"] for r in trial["substitutions"]["comparisons"]}
        check = aggregate(model, before, saved)
        out["comparison"] = dict(source=digest(canonical(trial)), observed=sum(saved.values()),
                                 inference=check)
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "tool", "private"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--intervention", type=Path)
    options = cli.parse_args()
    result = replay(options.source.resolve(), options.tool.resolve(), options.private.resolve(),
                    intervention=options.intervention)
    print(json.dumps(result, sort_keys=True, indent=2))
