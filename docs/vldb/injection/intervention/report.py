"""Check anonymous public evidence. Regenerate the hint plan separately against the original SELECTs."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from . import ledger, policy, register, verify, wire
from ...cardinality import volume_checked, volume_comparison, volume_io
from ...cardinality.capture import canonical
from audit_pack import parse, require, same, uint
from prepare import digest


def proposal(data):
    return dict(claims=data.claims, summary=data.summary())


def declared(folder, before, model, packets, queries):
    data = parse((folder / "proposal.json").read_bytes())
    anchor = wire.checksum(data["summary"]["forecasts"])
    claims = data["claims"]
    require(same(proposal(policy.Proposal([], claims, anchor)), data), "invalid declaration")
    selected = [False] * len(before)
    for key, claim in claims.items():
        position = int(key)
        require(str(position) == key and 0 <= position < len(before), "unknown attempt")
        base = before[position]
        require(base["key"] not in model.registration["controls"] and base["status"] == "count"
                and base["rows"] > 0, "hinted a control or nonanswer")
        amount = sum(base["metrics"][name] for name in ("visits", "searches"))
        low, high = claim["lower"], claim["upper"]
        require(uint(low) and uint(high) and low <= high <= amount
                and claim["exact"] == int(low == high)
                and claim["kind"] in {"full", "earlier_partial", "new_partial"}, "invalid claimed work")
        selected[position] = True
    if queries is not None:
        regenerated = model.forecast(before)
        require(same(proposal(regenerated), data), "changed prefix deductions")
        calls = policy.replay(before, regenerated.hints)
        raw = wire.packet("REPLAY", queries, model.registration["roster"], calls)
        require(digest(raw) == packets["REPLAY_start"]["packet"], "different intervention command tape")
    return selected, claims


def clock(points, phase):
    end = points[phase + "_exit"]
    return {key: end[key] for key in ("stage_ns", "max_rss_bytes", "user_ns", "system_ns",
                                      "faults", "minor_faults", "minimum_free_kib")}


def compare(folder, plan, receipt, points, model, queries=None):
    stage = receipt["stage"]
    trace = dict(receipt=receipt, measurements={})
    roster = model.registration["roster"]
    live = [dict(phase="live", key=roster[k]) for k in plan["order"]["live_ranks"]]
    require(len(set(c["key"] for c in live)) == len(live) == 58, "live register")
    trace["stage_ns"] = {k: row["stage_ns"] for k, row in points.items()}
    trace["total_ns"] = points["complete"]["elapsed_ns"]

    def arm(mode, calls):
        stats, rows = wire.decode((folder / (mode + ".out")).read_bytes(), mode, model.graph,
                                  model.registration, calls)
        costs = clock(points, mode)
        setup = sum(stats[k] for k in ("parse_ns", "map_ns", "setup_ns", "initial_inspect_ns"))
        require(stats["empty"] == plan["empty"] == register.empty()
                and stats["loop_ns"] + setup <= costs["stage_ns"], "impossible startup")
        verify.clock(rows, mode, register.LIMITS)
        gate = verify.controls(model, rows, live=mode in ledger.LIVE)
        require(digest(canonical(gate)) == points[mode + "_verified"]["controls"],
                "capture verification changed")
        trace["measurements"][mode] = dict(result=verify.profile(rows), gates=gate,
                                           runtime=costs, instrument=stats)
        return rows

    if stage != "followup":
        before = arm("BASE", policy.commands(model.historical))
        selected, claims = declared(folder, before, model, points, queries)
        after = arm("REPLAY", policy.replay(before, selected))
        trace["previous_to_new"] = verify.shifts(model.historical, before)
        trace["prescribed_stops"] = verify.shifts(before, after)
        trace["substitutions"] = verify.evaluate(before, after, selected, claims)
        require(points["proposal"]["digest"] == receipt["files"]["proposal.json"], "changed prediction")
    if stage != "deferred":
        control, experiment = (arm(mode, live) for mode in ledger.LIVE)
        trace["live_transitions"] = verify.shifts(control, experiment)
        pairs = [(a, b) for a, b in zip(control, experiment, strict=True)
                 if a["status"] == b["status"] == "count"]
        trace["live_complete"] = dict(control=verify.charges([a for a, b in pairs]),
                                      candidate=verify.charges([b for a, b in pairs]),
                                      same_image=sum(a["state"] == b["state"] for a, b in pairs))
    return trace


def public(plan):
    record, _, _ = volume_checked.verify(volume_io.EVIDENCE)
    receipt, previous = volume_comparison.collect(volume_io.EVIDENCE, record)
    require(same(receipt["graph"], plan["tables"])
            and digest(canonical(policy.commands(previous))) == plan["order"]["assignments"]
            and same(plan["limits"], register.LIMITS), "different panels")
    return SimpleNamespace(registration=record, historical=previous, graph=receipt["graph"])


def read(folder, parent=None, *, setup=None):
    plan, receipt, events = ledger.read(folder)
    if receipt["stage"] == "followup":
        require(parent is not None and receipt["parent"] == digest((parent / "receipt.json").read_bytes()),
                "missing or inconsistent deferred receipt")
        require(read(parent, setup=setup)["receipt"]["stage"] == "deferred", "live repetition")
    else:
        require(parent is None, "unexpected parent")
    if setup is None:
        return compare(folder, plan, receipt, events, public(plan))
    rebuilt, _, model, queries, _ = setup
    require(same(plan, rebuilt), "changed study registration")
    return compare(folder, plan, receipt, events, model, queries)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--parent", type=Path)
    cli.add_argument("--regenerate", type=Path, nargs=3, metavar=("SOURCE", "TOOL", "PRIVATE"))
    args = cli.parse_args()
    setup = register.prepare(*(p.resolve() for p in args.regenerate)) if args.regenerate else None
    print(json.dumps(read(args.folder, args.parent, setup=setup), sort_keys=True, indent=2))
