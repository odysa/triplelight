"""Validate G6 logical counters, then check the two alias strategies against SPO replay."""

from collections import Counter
from itertools import product
import json
from pathlib import Path
import sys

from .role_costs import require
from .role_native import POLICIES, check, matrices
from .role_prices import DEFAULT, HERE, MODES, digest


STEPS = POLICIES
YAGO = ("Forward", "Reverse", "Paired", "Meeting")
VARIANTS = (*MODES[:5], "Stream")
PREDICTIONS = DEFAULT.parent / "exposure.json"


def one_trace(prediction, detail, policy, positions, limit):
    """A refused trace has no measured full peak. Its predicted peak exceeds the cap."""
    for mode in ("Marks", "Stream"):
        row = detail[policy, mode]
        expected = prediction[mode]
        refusal = expected["peak_records"] > limit
        require(("failure" in row) == refusal, "wrong record admission")
        if refusal:
            continue
        actual = row["search"]
        for field in ("peak_records", "alias_reads", "suppressed"):
            require(actual[field] == expected[field], f"wrong {mode} {field}")
        seek = prediction["intervals" if positions else "seek_calls"]
        ordinal = prediction["positions"] if positions else 0
        require(actual["ends"] == prediction["ends"] and actual["seeks"] == seek
                and actual["positions"] == ordinal, "wrong prefix navigation")


def envelope(trace):
    m, s = trace["Marks"], trace["Stream"]
    reads = s["alias_reads"] - m["alias_reads"]
    skips = s["suppressed"] - m["suppressed"]
    extra = s["pending"] - m["pending"]
    require(reads == skips + extra and min(skips, extra) >= 0, "wrong alias bound")
    peak = s["peak_records"] - m["peak_records"]
    require(0 <= peak <= trace["max_gap"] + 1, "wrong record gap")
    for q in (m, s):
        require(0 <= q["peak_records"] - q["visible_peak"] <= 1, "wrong exposure peak")
    return Counter(traces=1, more_alias_reads=int(reads > 0), extra_alias_reads=reads,
                   extra_skips=skips, extra_pending=extra, more_pending=int(extra > 0),
                   larger_peak=int(peak > 0),
                   transient_peak=int(s["peak_records"] > s["visible_peak"]))


def verify_exposure(receipt):
    require(receipt["profiler"] == digest((HERE / "role_exposure.rs").read_bytes()),
            "unregistered exposure profiler")
    require(receipt["single"] == digest((HERE / "role_single.rs").read_bytes()),
            "unregistered per-root profiler")
    total = 0
    for yago, policies in ((False, STEPS), (True, YAGO)):
        for joint in (False, True):
            arm = "joint" if joint else "role"
            for key, _, _, expected in matrices(yago, joint):
                data = receipt["panels"][key]
                traces = data[arm]["policies"]
                require(set(traces) == set(policies), "incomplete schedules")
                for policy, t in traces.items():
                    require(expected[policy, "Marks"]["events"] == [t["forward"], t["reverse"]],
                            "exposure profile disagrees with verified policy")
                    envelope(t)
                    total += 1
    return total


def audit(root):
    raw = PREDICTIONS.read_bytes()
    receipt = json.loads(raw)
    require(verify_exposure(receipt) == 114, "missing logical traces")
    summary, campaigns = {}, {}
    for yago, policies in ((False, STEPS), (True, YAGO)):
        schedules = tuple(product(policies, VARIANTS))
        for joint in (False, True):
            arm = "joint" if joint else "role"
            source = ("yago-joint" if joint else "yago") if yago else "steps"
            counts = summary.setdefault(source, Counter())
            for key, q, checksum, expected in matrices(yago, joint):
                p = receipt["panels"][key][arm]["policies"]
                if yago:
                    folders = [(key + "-seek", False), (key + "-resume", True)]
                else:
                    label = "skew" if key == "10m-adaptive" else key.removeprefix("pilot-")
                    folders = [(f"{arm}-{label}", True)]
                for name, positions in folders:
                    folder = root / source / name
                    detail = {}
                    report = check(folder, arm, q, checksum, expected, schedule=schedules,
                                   positions=positions, detail=detail)
                    plan = json.loads((folder / "plan.json").read_bytes())
                    limit = plan["flags"]["records"]
                    report["record_limit"] = limit
                    report["positions"] = positions
                    counts.update(attempts=len(schedules), completed=report["completed"],
                                  budget=len(report["budget_slots"]))
                    for policy in policies:
                        one_trace(p[policy], detail, policy, positions, limit)
                        if "failure" not in detail[policy, "Stream"]:
                            counts.update(envelope(p[policy]))
                    campaigns[f"{source}/{name}"] = report
    return dict(exposure_sha256=digest(raw), summary=summary, campaigns=campaigns)


if __name__ == "__main__":
    folder, = sys.argv[1:]
    print(json.dumps(audit(Path(folder)), indent=2, sort_keys=True))
