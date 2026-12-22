"""Check phase charges and the bytes flushed before interruption, independent of timings."""

from collections import Counter
import json
from math import isfinite

import scale_audit as audit
from scale_policy import read, require
from scale_public import HOT, sensitivity
from resources import identity


def process(phase, build):
    status, code = phase["status"], phase["exit_code"]
    require(
        type(code) is int and status in ("ok", "failed", "timeout"), "exit metadata"
    )
    require(
        status == "timeout" or (code == 0) == (status == "ok"), "exit classification"
    )
    require(phase["wall_ns"] > 0, "nonpositive wall interval")
    for k in audit.COSTS:
        n = phase[k]
        if not build and k in audit.COSTS[-2:]:
            require(n is None, "unmeasured disk")
        else:
            require(
                type(n) in (float, int) and isfinite(n) and n >= 0,
                "resource field " + k,
            )
    if build:
        require(phase["temporary_samples"] > 0, "no disk samples")
    return {key: phase[key] for key in ("exit_code", *audit.COSTS)}


def dimensions(header):
    size = header["size"]
    fields = ("framing", "payload", "navigation", "replicas")
    require(
        all(type(size[k]) is int and size[k] >= 0 for k in (*fields, "total")),
        "storage bytes",
    )
    require(sum(size[k] for k in fields) == size["total"], "unbalanced sections")
    return size


def prefix(path, engine, proof, size, gold):
    """A kill may split the last line. Count only newline-terminated records."""
    lines = path.read_bytes().split(b"\n")
    partial = len(lines.pop())
    state = dict(tail_bytes=partial, flushed=0, mismatches=[], header=False)
    if not lines:
        return state
    header = json.loads(lines[0])
    require(
        header["engine"] == engine
        and header["native"] is False
        and header["proof"] is proof
        and header["format"] == "unified-query-v1"
        and type(header["open_ns"]) is int
        and header["open_ns"] >= 0
        and header["queries"] == len(gold)
        and len(lines) - 1 <= len(gold)
        and dimensions(header) == size,
        "query header",
    )
    state.update(header=True, open_ns=header["open_ns"])
    for slot, line in enumerate(lines[1:]):
        row = json.loads(line)
        expected = gold[slot]
        same = all(
            type(row[k]) is type(expected[k]) and row[k] == expected[k]
            for k in ("slot", "rows", "fold", "scalar")
        )
        if not same or row["sha256"] != (expected["sha256"] if proof else None):
            state["mismatches"].append(slot)
        state["flushed"] += 1
    return state


def inspect(folder, phase, engine, source, gold=None):
    """Use the same validator online and again during independent replay."""
    action, status = phase["action"], phase["status"]
    build = action == "build"
    result = dict(action=action, status=status, cache=phase["cache"]["state"])
    good = status != "cache_misspecification"
    audit.cache(phase["cache"], result["cache"], source["bytes"], good, build)
    stdout = folder / "stdout"
    if not good:
        require(
            not stdout.exists() and "exit_code" not in phase and "wall_ns" not in phase,
            "cache refusal",
        )
        return result
    result["process"] = process(phase, build)
    for name in ("stdout", "stderr"):
        require(identity(folder / name) == phase[name], "altered child file " + name)
    if build:
        if status == "ok":
            header = read(stdout)
            require(header["engine"] == engine, "engine drift")
            dimensions(header)
            result.update(audit.build_output(stdout, phase))
        return result
    trace = prefix(stdout, engine, action == "proof", source["sections"], gold)
    result["answers"] = trace
    if trace["mismatches"]:
        result["status"] = "incorrect"
    elif status == "ok":
        require(
            trace["flushed"] == len(gold) and not trace["tail_bytes"],
            "incomplete stream",
        )
        result.update(audit.answer_output(stdout, phase, gold))
    return result


def summary(folder, record, part, planned, spec, gold, prior, archive):
    """Reconstruct all slots. No cached answer can replace a new proof."""
    require(
        record["requests"] == len(gold) == planned["requests"][part], "request count"
    )
    require(
        record["settings"] == spec.settings and record["command"] == spec.command,
        "invocation",
    )
    require(record["historical"] is spec.historical, "binary choice")
    require(record["seconds"] == planned["phases"][part], "phase limit")
    if prior is not None:
        require(record["reused"] == prior["image"], "reused image")
    else:
        require(part == "mixed" and "reused" not in record, "missing input")
    sequence = [] if prior else [("build", planned["input"])]
    sequence += [("proof", planned["proof"]), *(("time", s) for s in planned["cache"])]
    rows = record["phases"]
    require(0 < len(rows) <= len(sequence), "attempt count")
    stages = []
    stopped = False
    for i, (action, state) in enumerate(sequence):
        where = folder / str(i)
        if stopped:
            require(len(rows) <= i and not where.exists(), "continued after refusal")
            stages.append(dict(action=action, cache=state, status="not_started"))
            continue
        require(i < len(rows), "missing attempt")
        ph = rows[i]
        require(ph["action"] == action and ph["cache"]["state"] == state, "phase order")
        if action == "build":
            info = inspect(where, ph, spec.engine, archive.dump)
            if info["status"] == "ok":
                prior = info
        else:
            source = dict(prior["image"], sections=prior["sections"])
            info = inspect(where, ph, spec.engine, source, gold)
            if action == "time" and info["status"] == "ok" and part == "mixed":
                info["sensitivity"] = sensitivity(where, info, archive.distinct)
                rows_by_slot = list(
                    map(json.loads, (where / "stdout").read_bytes().splitlines()[1:])
                )
                info["other"] = audit.latencies(
                    [r["ns"] for r in rows_by_slot if r["slot"] not in HOT]
                )
                info["focus"] = [rows_by_slot[i] for i in HOT]
        stages.append(info)
        stopped = action != "time" and info["status"] != "ok"
    require(not (folder / str(len(sequence))).exists(), "unexpected phase")
    require("error" not in record, "online verification failed")
    outcome = next((r["status"] for r in stages if r["status"] != "ok"), "ok")
    return dict(status=outcome, phases=stages), prior


PANELS = ("mixed", "scans", "fanout")


def check_run(base, archive, root, planned, start, arm, spec):
    """Record every failed panel. Continue on an independently verified image."""
    prior = archive.build(0, spec.reuse) if spec.reuse else None
    outcome = {}
    for part in PANELS:
        folder = base if part == "mixed" else base / part
        if not prior and part != "mixed":
            require(not folder.exists(), "unverified image")
            outcome[part] = {"status": "not_started", "phases": []}
            continue
        _, gold, pins = archive.packet(root, part, start)
        receipt = read(folder / "receipt.json")
        require(receipt["arm"] == arm and receipt["packet"] == pins, "wrong panel")
        panel, prior = summary(
            folder, receipt, part, planned, spec, gold, prior, archive
        )
        outcome[part] = panel
    return outcome, prior


def totals(attempts, part, requests):
    proofs = Counter()
    times = Counter()
    for entry in attempts.values():
        panel = entry[part]
        if not panel["phases"]:
            proofs[panel["status"]] += 1
            times[panel["status"]] += requests * 2
            continue
        proof, cold, warm = panel["phases"][-3:]
        proofs[proof["status"]] += 1
        for ph in (cold, warm):
            times[ph["status"]] += requests
    require(sum(times.values()) == 2 * requests * len(attempts), "lost timing slots")
    return dict(proofs=dict(proofs), timed_queries=dict(times))


def replay(root, archive, plan, arms):
    runs = root / "runs"
    attempts = {}
    images = {}
    for start, names in enumerate(plan["launches"]):
        for arm in names:
            name = f"{start:02}-{arm}"
            base = runs / name
            if (base / "rejected.json").exists():
                error = read(base / "rejected.json")
                require(
                    error["name"] == name and error["reason"], "unidentified rejection"
                )
                attempts[name] = {
                    p: dict(status="invalid", error=error, phases=[]) for p in PANELS
                }
                continue
            entry, image = check_run(base, archive, root, plan, start, arm, arms[arm])
            if image is not None:
                sig = image["image"]
                require(
                    images.setdefault(arm, sig) == sig, "nondeterministic build " + name
                )
                if arm in ("E-current", "E-combined"):
                    require(
                        sig == archive.build(start, "E-anchors-fold")["image"],
                        "adaptive image drift",
                    )
            attempts[name] = entry
    require(
        {p.name for p in runs.iterdir()} == set(attempts), "unregistered arm directory"
    )
    return dict(
        attempts=attempts,
        images=images,
        totals={p: totals(attempts, p, n) for p, n in plan["requests"].items()},
    )
