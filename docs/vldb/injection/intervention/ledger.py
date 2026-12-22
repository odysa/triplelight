"""A wall-clock process ledger with strict acquisition order and explicit spillover."""
from . import register, wire
from ...cardinality.capture import canonical
from audit_pack import parse, require, same, uint
from prepare import digest

FULL = ("BASE", "REPLAY")
LIVE = ("LIVE_BASE", "LIVE_HINT")
BOTH = FULL + LIVE
ARMS = dict(complete=BOTH, deferred=FULL, followup=LIVE)


def labels(stage):
    result = ["created", "registration", "preflight", "graph"]
    for mode in ARMS[stage]:
        result.extend((mode + "_start", mode + "_exit", mode + "_verified"))
        if mode == "BASE":
            result.append("proposal")
        if mode == "REPLAY":
            result.append("live_threshold")
    result.append("complete")
    return result


def bundle(folder, stage, parent=None):
    require((stage == "followup") == bool(parent), "missing or extraneous parent")
    names = ["events.jsonl", *(arm + ".out" for arm in ARMS[stage])]
    if stage != "followup":
        names.append("proposal.json")
    return dict(format="cache-state-ledger-v1", stage=stage, parent=parent,
                inputs=digest(canonical(parse((register.EVIDENCE / "registration.json").read_bytes()))),
                files={name: digest((folder / name).read_bytes()) for name in names})


def events(folder, plan, stage, receipt):
    lines = (folder / "events.jsonl").read_bytes().splitlines()
    points = {}
    previous = 0
    for key, line in zip(labels(stage), lines, strict=True):
        item = parse(line)
        require(item["label"] == key and item["elapsed_ns"] == previous + item["stage_ns"]
                and uint(item["stage_ns"]) and uint(item["unix_ns"])
                and item["free_kib"] > register.LIMITS["minimum_free_kib"], "event chronology")
        previous = item["elapsed_ns"]
        points[key] = item
    require(points["registration"]["digest"] == receipt["inputs"] == digest(canonical(plan)),
            "changed registration")
    budget = register.LIMITS["minimum_live_seconds"] * 10**9
    if stage != "followup":
        require((points["live_threshold"]["remaining_ns"] >= budget) == (stage == "complete"),
                "wrong live follow-up decision")
    if stage == "followup":
        require(points["graph"]["remaining_ns"] >= budget, "insufficient live-pair allowance")
    for mode in ARMS[stage]:
        entry, result = points[mode + "_start"], points[mode + "_exit"]
        packet = wire.checksum(entry["packet"])
        signed = plan["order"]["fixed_sha256"]
        if mode != "REPLAY":
            require(packet == signed[mode], "changed request packet")
        require(result["output"] == receipt["files"][mode + ".out"]
                and result["code"] == 0 and result["reason"] == "exit"
                and uint(result["max_rss_bytes"], 1)
                and result["minimum_free_kib"] > register.LIMITS["minimum_free_kib"], "invalid exit")
        wire.checksum(result["stderr"])
        for variable in ("user_ns", "system_ns", "faults", "minor_faults"):
            require(uint(result[variable]), "invalid process measurement")
    return points


def read(folder):
    plan = parse((register.EVIDENCE / "registration.json").read_bytes())
    receipt = parse((folder / "receipt.json").read_bytes())
    stage = receipt["stage"]
    require(stage in ARMS and same(receipt, bundle(folder, stage, receipt["parent"])), "receipt mismatch")
    return plan, receipt, events(folder, plan, stage, receipt)
