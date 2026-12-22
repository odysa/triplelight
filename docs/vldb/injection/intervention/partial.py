"""Count retained prefixes and every missing assignment after a stopped run. Never admit answers."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import ledger, policy, register, report, wire
from audit_pack import parse, require
from prepare import digest


def prefix(raw, mode, model, calls):
    meta = dict(bytes=len(raw), sha256=digest(raw), assigned=len(calls))
    complete = raw.rfind(b"\n") + 1
    meta["unfinished_bytes"] = len(raw) - complete
    lines = raw[:complete].splitlines()
    rows = []
    reason = "absent_header"
    if lines:
        try:
            header = wire.header(lines[0].decode("ascii"), mode, model.graph)
            require(header["empty"] == register.empty(), "wrong initial state")
            reason = "missing_footer"
            for i, line in enumerate(lines[1:]):
                if line.startswith(b"E "):
                    wire.decode(raw, mode, model.graph, model.registration, calls)
                    reason = "closed"
                    break
                require(i < len(calls), "extra attempt")
                rows.append(wire.attempt(line.decode("ascii"), mode, i, calls[i],
                                         model.registration["roster"], model.registration["syntax"]))
        except (ValueError, UnicodeError, IndexError) as e:
            reason = type(e).__name__
    return meta | dict(stop=reason, retained=len(rows), missing=len(calls)-len(rows),
                       statuses=Counter(r["status"] for r in rows),
                       missing_by_phase=Counter(c["phase"] for c in calls[len(rows):])), rows


def retained(folder, *, followup=False):
    plan = parse((register.EVIDENCE / "registration.json").read_bytes())
    model = report.public(plan)
    live = [dict(phase="live", key=model.registration["roster"][k]) for k in plan["order"]["live_ranks"]]
    calls = policy.commands(model.historical)
    states, parsed = {}, {}
    for mode in ledger.LIVE if followup else ledger.BOTH:
        path = folder / (mode + ".out")
        schedule = live if mode in ledger.LIVE else calls
        if mode == "REPLAY" and path.exists():
            require(len(parsed["BASE"]) == len(calls), "replay without full baseline")
            schedule = policy.replay(parsed["BASE"], [False] * len(calls))
        states[mode], parsed[mode] = prefix(path.read_bytes() if path.exists() else b"", mode, model, schedule)
        states[mode]["started"] = path.exists()
    n = min(len(parsed[mode]) for mode in ledger.LIVE)
    live_status = Counter()
    for i in range(n):
        a, b = (parsed[mode][i] for mode in ledger.LIVE)
        live_status[f'{a["status"]} -> {b["status"]}'] += 1
    return dict(format="cache-state-prefix-v1", stage="followup" if followup else "initial",
                profiles=states, aligned_live=n, incomplete_live=len(live)-n, transitions=live_status)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--followup", action="store_true")
    options = parser.parse_args()
    print(json.dumps(retained(options.folder, followup=options.followup), sort_keys=True, indent=2))
