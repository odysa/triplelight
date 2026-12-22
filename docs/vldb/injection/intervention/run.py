"""Acquire authorized local traces in a fresh directory. Stop at the explicit wall deadline."""
import argparse
from datetime import datetime
from pathlib import Path

from . import ledger, meter, policy, register, report, verify, wire
from ...cardinality import java
from ...cardinality.capture import canonical
from audit_pack import require
from prepare import digest


def run(args, costs):
    folder = costs.folder
    meter.space()
    setup = register.prepare(args.source, args.tool, folder / "private")
    plan, runtime, model, queries, live = setup
    costs.observe("registration", digest=register.sealed(plan))
    parent = None
    if args.followup:
        prior = report.read(args.followup, setup=setup)
        require(prior["receipt"]["stage"] == "deferred", "not a deferred capture")
        parent = digest((args.followup / "receipt.json").read_bytes())
    control = policy.commands(model.historical)
    roster = model.registration["roster"]
    costs.observe("preflight")
    meter.space()
    require(costs.remaining_ns() > 0, "lease expired")
    base, tail = java.graph_args(args.store, args.index)
    command = [*runtime, "TraceArm", *base, "mapped", *tail]
    remaining = costs.remaining_ns()
    costs.observe("graph", remaining_ns=remaining)
    minimum = register.LIMITS["minimum_live_seconds"] * 10**9

    def capture(mode, calls, maximum):
        packet = wire.packet(mode, queries, roster, calls)
        signed = plan["order"]["fixed_sha256"]
        require(mode == "REPLAY" or digest(packet) == signed[mode], "changed assigned requests")
        raw = costs.execute(mode, command, packet, maximum)
        stats, rows = wire.decode(raw, mode, model.graph, model.registration, calls)
        require(stats["empty"] == plan["empty"], "incorrect empty state")
        verify.clock(rows, mode, register.LIMITS)
        gate = verify.controls(model, rows, live=mode in ledger.LIVE)
        costs.observe(mode + "_verified", controls=digest(canonical(gate)))
        return rows

    if args.followup:
        require(remaining >= minimum, "short spillover")
        stage = "followup"
    else:
        before = capture("BASE", control, register.LIMITS["base_seconds"])
        proposal = model.forecast(before)
        costs.put("proposal.json", report.proposal(proposal))
        costs.observe("proposal", digest=digest((folder / "proposal.json").read_bytes()))
        forced = policy.replay(before, proposal.hints)
        after = capture("REPLAY", forced, register.LIMITS["replay_seconds"])
        verify.evaluate(before, after, proposal.hints, proposal.claims)
        remaining = costs.remaining_ns()
        costs.observe("live_threshold", remaining_ns=remaining)
        stage = "complete" if remaining >= minimum else "deferred"
    if stage != "deferred":
        a = capture("LIVE_BASE", policy.commands(live), register.LIMITS["live_arm_seconds"])
        b = capture("LIVE_HINT", live, register.LIMITS["live_arm_seconds"])
        verify.shifts(a, b)
    costs.observe("complete")
    costs.put("receipt.json", ledger.bundle(folder, stage, parent))
    result = report.read(folder, args.followup, setup=setup)
    costs.put("comparison.json", result)
    print("Verified", stage, digest(canonical(result)), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "tool", "store", "index", "output"):
        cli.add_argument(name, type=lambda p: Path(p).resolve())
    cli.add_argument("--followup", type=Path)
    cli.add_argument("--stop", type=datetime.fromisoformat, required=True)
    args = cli.parse_args()
    require(args.stop.utcoffset() is not None, "specify a timezone")
    clock = meter.Meter(args.output, int(args.stop.timestamp() * 1e9))
    try:
        run(args, clock)
    except BaseException as error:
        if not (clock.folder / "receipt.json").exists():
            clock.observe("failed", exception=type(error).__name__)
        raise
