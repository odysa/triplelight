"""Validate every native assignment and pair, including failures and independent clocks."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "wd-rotations-01"))
from lx_schema import (CACHES, CASES, MODES, PAGES, check_sample, check_workers,
                       decode, digest, encoded, equal, exact, natural, require)

ARMS = ("stock", "main-meeting", "forward", "heuristic", "paired", "meeting",
        "calibrated0-paired", "calibrated0-meeting", "endpoint-paired",
        "endpoint-meeting", "calibrated-paired", "calibrated-meeting")
BLOCKS = range(len(ARMS))


def order(block):
    """Rotate the even Williams square. Mirror the HTTP order and shift it by three."""
    natural(block, 0, len(ARMS)-1)
    square = (0, 1, 11, 2, 10, 3, 9, 4, 8, 5, 7, 6)
    for i in range(len(ARMS)):
        for mode in (MODES[::-1] if block % 2 else MODES):
            offset = square[i] if mode == "ids" else square[-1-i] + 3
            yield ARMS[(block + offset) % len(ARMS)], mode


def assignments(block):
    for i, (policy, mode) in enumerate(order(block)):
        for j, cache in enumerate(CACHES):
            yield dict(block=block, position=2*i + j, slot=i//2, policy=policy, mode=mode, cache=cache)


def validate_session(record, assignment):
    exact(record, assignment.keys() | {"elapsed_ns", "bracket_ns", "before", "after", "gap_ns",
                                        "advice", "before_ns", "after_ns", "rc", "workers",
                                        "samples", "peer"})
    equal({k: record[k] for k in assignment}, assignment, "assignment")
    for label in ("before", "after"):
        pages = record[label]
        require(type(pages) is list and len(pages) == len(PAGES), "page vector")
        for n, limit in zip(pages, PAGES):
            natural(n, 0, limit)
        natural(record[label + "_ns"])
    require(record["advice"] is (record["cache"] == "cold"), "eviction schedule")
    require(not record["advice"] or sum(record["before"]) == 0, "cold start residency")
    if record["position"]:
        natural(record["gap_ns"])
    else:
        require(record["gap_ns"] is None, "first gap")
    natural(record["elapsed_ns"], 1)
    natural(record["bracket_ns"], record["elapsed_ns"])
    rows = record["samples"]
    require(type(rows) is list and len(rows) == len(CASES), "query denominator")
    for q, r in zip(CASES, rows):
        check_sample(r, q, record["mode"])
    check_workers(record["workers"], rows, record["mode"])
    for worker in record["workers"]:
        group = [r["cgroup"] for r in rows if r["start"] == worker["start"]]
        start, end = worker["ready"], worker["final"]
        peaks = [start["peak_bytes"], *(r["peak_bytes"] for r in group), end["peak_bytes"]]
        require(peaks == sorted(peaks), "worker high water mark")
        for key in ("max_events", "oom", "oom_kill"):
            deltas = [r[key + "_delta"] for r in group]
            require(start[key] + sum(v for v in deltas if v is not None) <= end[key], "counter drift")
    require(sum(r["wall_ns"] for r in rows) <= record["elapsed_ns"], "query walls exceed session")
    equal(record["rc"], int(any(r["reference"] == "mismatch" for r in rows)), "session status")


def check_block(panel, block):
    wanted = list(assignments(block))
    require(type(panel) is list and len(panel) == len(wanted), "complete block required")
    for record, assignment in zip(panel, wanted):
        validate_session(record, assignment)
    by_key = {(s["block"], s["policy"], s["mode"], s["cache"]): s for s in panel}
    for s in panel:
        b, p, m, c = (s[k] for k in ("block", "policy", "mode", "cache"))
        peers = {}
        if c == "repeat":
            peers["cold"] = by_key[b, p, m, "cold"]
        if m == "http":
            peers["ids"] = by_key[b, p, "ids", c]
        exact(s["peer"], peers.keys())
        for name, left in peers.items():
            grades = s["peer"][name]
            require(type(grades) is list and len(grades) == len(CASES), "peer denominator")
            for a, z, grade in zip(left["samples"], s["samples"], grades):
                refs = {a["reference"], z["reference"]}
                if "incomplete" in refs:
                    allowed = {"incomplete"}
                elif refs == {"match"}:
                    allowed = {"agree"}
                elif refs == {"mismatch"}:
                    allowed = {"mismatch", "agree"}
                else:
                    allowed = {"mismatch"}
                require(grade in allowed, "peer grade")
                if grade == "agree":
                    require(a["typed_rows"] == z["typed_rows"], "peer cardinalities")


def check_panel(panel):
    span = len(ARMS) * len(MODES) * len(CACHES)
    require(type(panel) is list and len(panel) == len(BLOCKS) * span, "expected twelve blocks")
    for i in BLOCKS:
        check_block(panel[i*span:(i+1)*span], i)
    # The V3 grades are recorded facts. Only the row counts are independently visible.
    cardinalities = (9, 189, 234, 209, 21220, 709993, 0, 198, 10, 13)
    for record in panel:
        for sample, length in zip(record["samples"], cardinalities, strict=True):
            if sample["reference"] == "match":
                equal(sample["typed_rows"], length, "V3 length")
