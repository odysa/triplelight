"""Check logical certificates and projected frame work in complete native trials."""

from collections import Counter
import re

from cover_ledger import audit, check_selection
from frame_metrics import LOGICAL, check_work
from project_cases import BASELINES, PROJECTED, SPLITS
from trials import require

PROJECTIONS = ("project_probes", "project_plain", "project_gap", "project_shared", "project_fallback")
MATCH_FIELDS = ("matched_pairs", "matching_probes", "matching_passes", "opened_forward", "opened_reverse")


def projection(batch, layout):
    """Check the provenance of each credited tail, including declined projections."""
    for key in PROJECTIONS:
        require(type(batch.get(key)) is int and batch[key] >= 0, "invalid " + key)
    probes, plain, gap, shared, declined = (batch[k] for k in PROJECTIONS)
    require(
        probes == {"control": 0, "adaptive": 2, "shared": 1, "combined": 2}[layout],
        "wrong projection capability",
    )
    accepted = plain + gap + shared
    attempts = accepted + declined
    require(
        (probes or not attempts)
        and accepted <= batch["lane_seeks"]
        and attempts <= batch["lane_reads"]
        and (probes < 2 or attempts == batch["lane_reads"]),
        "unfunded projection",
    )
    if layout in ("control", "adaptive"):
        require(not shared, "no OSP donor")
    if layout == "shared":
        require(not plain and not gap, "native adaptive encoding unavailable")


def compare(control, candidate, policy, joint=False):
    fields = (*LOGICAL, "demand_sha256") + (MATCH_FIELDS if joint else ())
    require(all(control[k] == candidate[k] for k in fields), "changed contact order or decision")
    require(control["seeks"] == candidate["seeks"] + candidate["frame_advances"], "unpriced seek")
    extra = candidate["peak_bytes"] - control["peak_bytes"]
    bound = 49152 if policy in PROJECTED else 8192 if policy in ("packed", "carry") else 0
    require(0 <= extra <= bound, "unexplained frame reservation")


def check_joint(batch, arm, case, plan):
    strategy, policy = arm.split("+")
    require(
        batch["strategy"] == strategy
        and batch["eligible"]
        and batch["reason"] == "eligible"
        and re.fullmatch("[a-f0-9]{64}", batch["demand_sha256"]),
        "wrong joint traversal",
    )
    check_selection(batch, case, plan)
    turns = 2 if strategy == "matched" else 1
    require(
        batch["events"] == batch["seeks"] + batch["frame_advances"] == batch["rounds"] * turns
        and batch["edges"] <= batch["events"],
        "unfunded joint advance",
    )
    require(
        0 <= batch["frame_ends"] <= batch["frame_advances"] <= batch["frame_resumes"] <= batch["edges"]
        and batch["frame_ends"] <= batch["events"] - batch["edges"],
        "invalid joint continuation",
    )
    if policy == "control":
        require(
            batch["frame_resumes"] == batch["direct_rounds"] == batch["root_questions"] == 0
            and "lane_reads" not in batch,
            "accelerated joint control",
        )
    else:
        require(
            batch["direct_rounds"] == (batch["rounds"] if turns == 2 else 0)
            and batch["lane_advances"] <= batch["frame_advances"]
            and batch["lane_members"] <= batch["root_members"]
            and max(batch["lane_seeks"], batch["lane_reads"]) <= batch["seeks"],
            "invalid joint lane",
        )
    return policy


def check_physical(rows, layout, joint, cases, plans):
    complete = {}
    for arm, samples in rows.items():
        for row in samples:
            batches = row["batches"]
            if arm in BASELINES:
                require(not batches, "baseline instrumentation")
                continue
            require(len(batches) <= 1, "multiple physical batches")
            if row["status"] != "ok":
                continue
            require(len(batches) == 1, "no physical batch")
            batch = batches[0]
            if batch["fallback"]:
                require(batch["reason"] == "capacity", "unexpected physical fallback")
                continue
            if joint:
                key = row["id"]
                policy = check_joint(batch, arm, cases[key], plans[key])
            else:
                policy = arm.removeprefix("frame-") if arm.startswith("frame-") else "off"
                check_work(batch, "carry" if policy in PROJECTED else policy, ordered=policy != "off")
            if policy in PROJECTED:
                projection(batch, layout)
            else:
                require(not set(PROJECTIONS).intersection(batch), "projection outside control")
            complete.setdefault(row["id"], {})[arm] = (batch, policy)
    for results in complete.values():
        for arm, (batch, policy) in results.items():
            control = arm.split("+")[0] + "+control" if joint else "frame-control"
            if control not in results or arm == control:
                continue
            baseline = results[control][0]
            if policy == "off":
                require(
                    all(baseline[k] == batch[k] for k in LOGICAL) and baseline["seeks"] == batch["seeks"],
                    "wrong unframed batch",
                )
            else:
                compare(baseline, batch, policy, joint)


def check_answers(split, layout, run, rows, reference):
    meta, digest, plans = reference
    require(
        run["dataset"] == dict(split=split, workload_sha256=digest, graph_sha256=meta["graph_sha256"])
        and run["expected_triples"] == meta["triples"],
        "changed graph or query population",
    )
    expected = {case["id"]: case for case in meta["cases"]}
    require(
        list(run["query_sha256"].items()) == [(k, c["query_sha256"]) for k, c in expected.items()],
        "wrong query order",
    )
    totals = Counter()
    for arm, samples in rows.items():
        for row in samples:
            status = row["status"]
            totals[status] += 1
            if status == "ok":
                require(row["typed"] == expected[row["id"]]["typed"], "wrong typed answer")
            if arm in BASELINES:
                require(not row.get("batches"), "dispatch on engine baseline")
    require(set(totals) <= {"ok", "memory_limit", "timeout"}, "unclassified outcome")
    if run["diagnostics"]:
        if split in SPLITS:
            audit({a: s for a, s in rows.items() if a != "main"}, meta, plans)
        else:
            check_physical(rows, layout, split == "joint", expected, plans)
    return totals
