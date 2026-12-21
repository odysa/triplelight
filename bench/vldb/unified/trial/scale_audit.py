"""Validate individual launches. Keep incomplete and invalid attempts in the denominator."""

from collections import Counter, defaultdict
import json
from hashlib import sha256

import matrix
from questions import encoded
from scale_policy import DRAWS, SAMPLE, design, dispatch, read, require
from resources import identity

MEASURES = ("decoded", "buffered", "sorted", "read_bytes")
COSTS = (
    "wall_ns",
    "max_rss_bytes",
    "user_s",
    "system_s",
    "minor_faults",
    "major_faults",
    "in_blocks",
    "out_blocks",
    "temporary_peak_sampled_bytes",
    "temporary_samples",
)


ENGINES = {
    "A": "A-production",
    "B": "B-independent",
    "C": "C-shared",
    "D": "succinct",
    "E": "adaptive",
    "E-anchors-fold": "adaptive",
    "F": "radical",
    "F-runs-reverse": "radical",
    "G-role": "role-fibers",
    "G-joint": "joint-fibers",
}


def latencies(ns):
    ranked = sorted(ns)
    count = len(ns)
    return dict(
        count=count,
        total_ns=sum(ns),
        **{f"p{p}_ns": ranked[(count * p + 99) // 100 - 1] for p in (50, 95, 99)},
    )


def cache(row, state, expected_bytes, success, is_build):
    require(row["state"] == state, "wrong page treatment")
    if state == "unknown":
        require(success and row == {"state": state}, "unexpected proof condition")
        return
    require(row.get("verified") is success, "wrong cache status")
    (entry,) = row["pages"]
    pages = (expected_bytes + 4095) // 4096
    expected = 0 if state == "cold" else pages
    require(entry["file"] == ("rows.bin" if is_build else "image"), "wrong input")
    require(
        entry["pages"] == pages
        and 0 <= entry["resident"] <= pages
        and (entry["resident"] == expected) is success,
        "page mismatch",
    )


def answer_output(stdout, phase, gold):
    proof = phase["action"] == "proof"
    header = matrix.validate(stdout, gold, proof)
    require(
        phase["header"] == header
        and header["format"] == "unified-query-v1"
        and header["native"] is False,
        "query metadata",
    )
    rows = list(map(json.loads, stdout.read_bytes().splitlines()[1:]))
    by_kind = defaultdict(list)
    accounting = Counter()
    metering = {item["metered"] for item in rows}
    require(len(metering) == 1, "inconsistent metering")
    measured = metering.pop()
    for item, ref in zip(rows, gold, strict=True):
        require(type(item["ns"]) is int and item["ns"] >= 0, "time")
        require((item["sha256"] is not None) == proof, "proof/timing mix")
        by_kind[ref["op"]].append(item["ns"])
        for k in MEASURES:
            if k == "read_bytes" and not measured:
                require(item[k] is None, "unknown reads must stay unknown")
                continue
            require(type(item[k]) is int and item[k] >= 0, "work")
            accounting[k] += item[k]
    total = latencies([item["ns"] for item in rows])
    return dict(
        timings=total,
        wall_qps=len(rows) * 1e9 / phase["wall_ns"],
        operations={k: latencies(ns) for k, ns in by_kind.items()},
        work={k: accounting.get(k) for k in MEASURES},
        rows_emitted=sum(x["rows"] for x in rows),
        open_ns=header["open_ns"],
    )


def build_output(stdout, phase):
    header = read(stdout)
    require(
        phase["header"] == header
        and header["format"] == "unified-build-v1"
        and header["input_rows"] == SAMPLE,
        "construction",
    )
    parts = header["size"]
    require(
        sum(parts[k] for k in ("payload", "navigation", "replicas", "framing"))
        == parts["total"]
        == phase["image"]["bytes"],
        "physical components",
    )
    return dict(
        sections=parts,
        image=phase["image"],
        index_bytes_per_triple=parts["total"] / SAMPLE,
        constructor_tps=SAMPLE * 1e9 / header["build_ns"],
        wall_tps=SAMPLE * 1e9 / phase["wall_ns"],
        load_ns=header["load_ns"],
        persist_ns=header["persist_ns"],
        build_ns=header["build_ns"],
    )


def summarize(folder, arm, policy, gold, *, prepared=None):
    require(not (folder / "audit-error.json").exists(), "online verification failed")
    row = read(folder / "receipt.json")
    require(row["arm"] == arm and row["settings"] == policy["settings"][arm], "arm")
    require(row["requests"] == len(gold), "request count")
    stages = []
    if prepared is None:
        require("reused" not in row, "build replaced")
        stages.append(("build", policy["input"]))
    else:
        require(
            prepared["status"] == "ok"
            and prepared["action"] == "build"
            and row["reused"] == prepared["image"],
            "different prebuilt image",
        )
    stages.append(("proof", policy["proof"]))
    stages.extend(("time", x) for x in policy["cache"])
    require(0 < len(row["phases"]) <= len(stages), "phase count")
    observations = []
    outcome = "ok"
    for i, (action, state) in enumerate(stages):
        obs = dict(action=action, cache=state, status="not_started")
        observations.append(obs)
        if i >= len(row["phases"]):
            require(outcome != "ok", "unexplained missing phase")
            continue
        phase = row["phases"][i]
        require(phase["action"] == action, "stage mismatch")
        obs["status"] = status = phase["status"]
        is_build = action == "build"
        control = observations[0] if prepared is None else prepared
        expected_bytes = 24 * SAMPLE if is_build else control["image"]["bytes"]
        cache(
            phase["cache"],
            state,
            expected_bytes,
            status != "cache_misspecification",
            is_build,
        )
        if status != "cache_misspecification":
            require(
                type(phase["exit_code"]) is int and phase["wall_ns"] > 0,
                "process metadata",
            )
            require(
                all(
                    type(phase[k]) in (int, float) and 0 <= phase[k] < float("inf")
                    for k in COSTS[:-2]
                ),
                "negative or missing counters",
            )
            if is_build:
                require(
                    phase["temporary_samples"] >= 1
                    and phase["temporary_peak_sampled_bytes"] >= 0,
                    "missing disk samples",
                )
            else:
                require(all(phase[k] is None for k in COSTS[-2:]), "unmeasured disk")
            obs["process"] = {k: phase[k] for k in COSTS}
            obs["exit"] = phase["exit_code"]
        if status != "ok":
            require(
                status in {"failed", "timeout", "cache_misspecification"},
                "unclassified process failure",
            )
            if status == "cache_misspecification":
                require(
                    "exit_code" not in phase
                    and "wall_ns" not in phase
                    and not (folder / str(i) / "stdout").exists(),
                    "cache refusal",
                )
            else:
                require(phase["exit_code"] or status == "timeout", "false failure")
            if action != "time":
                require(
                    i + 1 == len(row["phases"]), "continued after prerequisite failed"
                )
            if outcome == "ok":
                outcome = status
            continue
        require(phase["exit_code"] == 0 and phase["wall_ns"] > 0, "process")
        stdout = folder / str(i) / "stdout"
        require(
            phase["header"]["engine"] == ENGINES[matrix.engine(arm)], "wrong engine"
        )
        if action == "build":
            obs.update(build_output(stdout, phase))
            continue
        require(
            phase["header"]["size"] == control["sections"], "changed reopened bytes"
        )
        obs.update(answer_output(stdout, phase, gold))
    require("error" not in row, "driver or correctness failure")
    require(
        outcome == "ok"
        or len(row["phases"]) <= len(stages) - len(policy["cache"])
        or len(row["phases"]) == len(stages),
        "missing timed attempt",
    )
    return dict(arm=arm, status=outcome, phases=observations)


def replay(root, campaign, packet):
    header = read(root / "binding.json")
    policy = design()
    require(
        header["design"] == policy == read(root / "design.json"), "different policy"
    )
    host = read(root / "host.json")
    require(
        host["boot"] == header["boot"] and host["binary"] == header["release"],
        "changed host",
    )
    require(header["dump"]["bytes"] == 24 * SAMPLE, "wrong scale")
    manifest = read(packet / "manifest.json")
    require(
        manifest == header["oracle"]
        and len(manifest["sample"]) == DRAWS
        and sha256(encoded(manifest["sample"])).hexdigest()
        == manifest["sampled_sha256"]
        and manifest["labels"] == dispatch(manifest["lanes"], SAMPLE)
        and 0 < manifest["witnesses"] <= policy["rows_retained_at_most"],
        "changed oracle",
    )
    _, gold, pins = matrix.packet(packet, header["dump"])
    require(
        pins == header["packet"] and len(gold) == manifest["requests"] == 41 * DRAWS,
        "changed reference",
    )
    captured = read(campaign / "design.json")
    for key in ("dump", "packet", "boot", "python"):
        require(captured[key] == header[key], "changed " + key)
    require(
        captured["schema"] == "relation-matrix-v1"
        and captured["native"] is None
        and captured["order"] == policy["launches"]
        and captured["binary"] == header["release"]
        and captured["system"] == "Linux"
        and captured["arch"] == "x86_64"
        and captured["limit_s"] == policy["phase_seconds"]
        and captured["input_cache"] == policy["input"]
        and captured["cache"] == policy["cache"],
        "wrong controls",
    )
    attempts = {}
    accepted = {}
    for i, arms in enumerate(policy["launches"]):
        for arm in arms:
            key = f"{i:02}-{arm}"
            child = campaign / key
            try:
                item = summarize(child, arm, policy, gold)
                if item["phases"][0]["status"] == "ok":
                    signature = item["phases"][0]["image"]
                    require(
                        accepted.setdefault(arm, signature) == signature,
                        "unstable serialization",
                    )
                attempts[key] = item
            except (
                IndexError,
                KeyError,
                TypeError,
                ValueError,
                OSError,
                ArithmeticError,
            ) as exc:
                attempts[key] = dict(
                    arm=arm,
                    status="invalid" if child.exists() else "unstarted",
                    error=type(exc).__name__ + ": " + str(exc).replace(str(child), key),
                )
    require(
        {p.name for p in campaign.iterdir() if p.is_dir()} <= set(attempts),
        "extra attempted arms",
    )
    return dict(
        binding=identity(root / "binding.json"),
        attempts=attempts,
        starts=Counter(item["status"] for item in attempts.values()),
        planned_time_queries=len(gold) * len(policy["cache"]) * len(attempts),
        verified_time_queries=sum(
            ph["timings"]["count"]
            for item in attempts.values()
            for ph in item.get("phases", [])
            if ph["action"] == "time" and ph["status"] == "ok"
        ),
    )
