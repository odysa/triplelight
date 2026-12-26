"""Frozen slots, query order and worker budgets for one W2 campaign."""
import gzip
from pathlib import Path

from audit_pack import LIMITS, STORE, parse, require
from paired_cases import FULL, PINS, SELECTION, validate
from prepare import digest
import run

RESULTS = Path(__file__).resolve().parents[3] / "results"
IMPORT = "ee223f88e1d9c1b535daf06c45cc22025bf3ee67af19439cad1c14112218ff1c"
ROSTER = "acf975ecd66ded172658fc488fd89b431630030f9f056112fe9ba6454e256930"
INVENTORY = "0263406a021a23d24627a7dc2761885395dca3499fc4b165f57ffd2f979e4dd1"
DRIVER = "88846e5d1b19711930f416a0c8878c4078a764c1c4b1848ed5f81cc3d12fb1e7"
COLLECTOR = "542344d5fae65897b4231c52122fe120cf38d8f3"
REFERENCE = SELECTION["reference_sha256"]
MAIN, TAIL = "reference-limits", "ids-tail"
CAPS = (12288, 8192, 4096, 2048)
CUTOFF = 1500
SKIP = "no qualifying main kill observed"
FORMAT = "wdbench-linux-memory-v1"


def inputs():
    raw = (RESULTS / "wd-linux-import-01/baseline.json.gz").read_bytes()
    require(digest(raw) == IMPORT, "wrong Linux import")
    baseline = parse(gzip.decompress(raw))["arms"]["baseline"]
    raw = (RESULTS / "wd-linux-full-01/roster.json").read_bytes()
    require(digest(raw) == ROSTER, "wrong W1 roster")
    roster = parse(raw)
    require(baseline["store"]["MANIFEST"] == roster["store_manifest_sha256"] == STORE
            and roster["reference_sha256"] == REFERENCE and roster["query_manifest_sha256"] == FULL,
            "incompatible store, schedule or reference")
    panels = {}
    for name in (MAIN, TAIL):
        raw = (Path(__file__).resolve().parents[1] / "paired_cases" / (name + ".json")).read_bytes()
        require(digest(raw) == PINS[name], "panel commitment")
        panels[name] = parse(raw)["query_sha256"]
        validate(name, panels[name])
    require(len(panels[MAIN]) == 11 and len(panels[TAIL]) == 13
            and len(panels[MAIN].keys() & panels[TAIL].keys()) == 3, "panel overlap")
    return roster, baseline["verified_bytes"], panels


def registration(roster):
    workers = {arm: roster["slots"][arm + "-ids"]["worker_sha256"] for arm in "AP"}
    return dict(format=FORMAT, collector=COLLECTOR, driver_sha256=DRIVER, roster_sha256=ROSTER,
                import_sha256=IMPORT, manifest_sha256=STORE, expected_triples=run.TRIPLES,
                reference_sha256=REFERENCE, blank_node_check=run.ISOLATED_BNODES,
                panel_sha256={p: PINS[p] for p in (MAIN, TAIL)}, binaries=workers,
                mode="ids", requested=roster["requested"], same_boot_as_w1=True, cold_requested=True,
                startup_timeout_s=300, memory_mib=1024, admission_s=CUTOFF, rayon_threads=4, **LIMITS)


def positions():
    for phase, panel, cache, caps, orders in (
        ("main", MAIN, 6144, CAPS, ("AP", "PA", "AP", "PA")),
        ("fallback", MAIN, 256, CAPS, ("PA", "AP", "PA", "AP")),
        ("tail", TAIL, 6144, CAPS[::-1], ("AP", "PA", "AP", "PA")),
    ):
        for cap, arms in zip(caps, orders, strict=True):
            for arm in arms:
                yield dict(phase=phase, panel=panel, cap_mib=cap, cache_mib=cache, arm=arm)


def controls(slot):
    return {"memory.max": slot["cap_mib"] << 20, "memory.swap.max": 0, "memory.oom.group": 1}


def label(index, slot):
    return f"{index:02}-{slot['phase']}-{slot['cap_mib']}-{slot['arm']}i"


def source_names(slots):
    names = ["plan.json", "summary.json"]
    for index, (pos, slot) in enumerate(zip(positions(), slots, strict=True), 1):
        if "skipped" in slot:
            continue
        prefix = label(index, pos) + "/"
        names.extend(prefix + f for f in ("after.json", "audit.json", "before.json", "command.json",
                                         "driver.log", "exit.json"))
        names.extend(prefix + "subset/" + f for f in ("coverage.json", "receipt.json", "samples.jsonl",
                                                       "cgroups.jsonl", "summary.json"))
    return sorted(names)


def config(slot):
    return dict(cgroup_v2=controls(slot), blank_node_check=run.ISOLATED_BNODES, reference_sha256=REFERENCE,
                panel=slot["panel"], **LIMITS)


def qualifies(leaf):
    return (leaf["reason"] in ("startup_oom", "worker_oom")
            and leaf["final"]["oom"] > 0 and leaf["final"]["oom_kill"] > 0)
