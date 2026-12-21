"""Independent registration for the fixed two-surface projection campaign."""

import hashlib
import json
import re

from cover_ledger import roles
from replay_campaign import generate
from trials import checksum, controls, require

BASE = "3277b5eb5cfcefe8a07dbd938090fbd392db7e01"
CANDIDATE = "b7ce0ab2cc8c7d0e78b462b85eaecebd4783a729"
BASELINES = ("main", "disabled")
MATCH = ("cover", "cover-reverse", "matched")
COVER = (*BASELINES, "forward", "reverse", "heuristic", "independent", "paired", "meeting", *MATCH)
PROJECTED = ("project", "project-carry")
PHYSICAL = (
    *BASELINES,
    "meeting",
    *(f"frame-{s}" for s in ("control", "meeting", "packed", "carry", *PROJECTED)),
)
JOINT = tuple(f"{strategy}+{frame}" for strategy in MATCH for frame in ("control", "project-carry"))
COLD = (*BASELINES, "meeting", "frame-meeting", "frame-project-carry")
LAYOUTS = ("control", "adaptive", "shared", "combined")
SPLITS = ("tiny", "train", "tradeoff", "held")
MODES = ("http", "ids")


def jobs():
    for mode in MODES:
        for split in SPLITS:
            yield split, "control", mode, "diagnostic", 32, COVER
        yield "held", "control", mode, "diagnostic", 1, COVER
        yield "held", "control", mode, "timed", 32, COVER
        yield "joint", "combined", mode, "diagnostic", 32, JOINT
    for i, layout in enumerate(LAYOUTS):
        for mode in MODES[:: 1 if i % 2 == 0 else -1]:
            for cap in (1, 32):
                yield "frames", layout, mode, "diagnostic", cap, PHYSICAL
            yield "frames", layout, mode, "timed", 32, PHYSICAL
            yield "cold", layout, mode, "cache", 32, COLD


def name(job):
    return "-".join(map(str, job[:-1]))


def resolve(arm):
    """Historical controls scoped to these receipts only."""
    if arm in JOINT:
        strategy, frame = arm.split("+")
        return dict(controls(strategy), frame=frame)
    if arm.startswith("frame-") and arm.removeprefix("frame-") in PROJECTED:
        return dict(controls("meeting"), frame=arm.removeprefix("frame-"))
    require(arm in COVER or arm in PHYSICAL, "unregistered projection arm")
    return controls(arm)


def fixtures(root):
    inputs = {}
    for split in (*SPLITS, "frames"):
        path = root / split
        meta = generate.generate(path, split, generate.SIZES[split])
        make = {"frames": generate.frame_cases, "tradeoff": generate.tradeoff}.get(
            split, generate.families
        )
        graph = generate.Graph()
        selections = {
            f"{query.family}-{n}": roles(query) for n in meta["sizes"] for query in make(graph, n)
        }
        inputs[split] = meta, checksum(path / "manifest.json"), selections
    for split in ("cold", "joint"):
        meta = dict(inputs["frames"][0], split=split)
        if split == "cold":
            meta["cases"] = [c for c in meta["cases"] if c["id"] == "woven-miss-16384"]
            require(len(meta["cases"]) == 1, "wrong cold query")
        raw = (json.dumps(meta, sort_keys=True, indent=2) + "\n").encode()
        inputs[split] = meta, hashlib.sha256(raw).hexdigest(), inputs["frames"][2]
    return inputs


def check_schedule(record):
    require(
        record["format"] == "crj-projection-matrix-v1"
        and (record["baseline"], record["candidate"]) == (BASE, CANDIDATE),
        "wrong source pair",
    )
    require(record["schedule"] == json.loads(json.dumps(list(jobs()))), "registration changed")
    require(
        re.fullmatch("[a-f0-9]{64}", record["boot_sha256"])
        and len(record["cpu"]) == 1
        and type(record["cpu"][0]) is int
        and record["cpu"][0] >= 0,
        "missing boot or affinity",
    )
    builds = record["binaries"]
    require(
        set(builds) == {"main", "release"} and all(set(v) == set(MODES) for v in builds.values()),
        "binary assignment",
    )
    hashes = {h for pair in builds.values() for h in pair.values()}
    require(
        len(hashes) == 4 and all(re.fullmatch("[a-f0-9]{64}", h) for h in hashes),
        "missing or reused worker",
    )
