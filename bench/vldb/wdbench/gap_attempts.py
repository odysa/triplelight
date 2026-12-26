"""Replay ordinary run.py samples while preserving missing and non-typed outcomes."""

from collections import Counter
from itertools import product

from docs.vldb import rescore_full
from audit_pack import ABORTS, FAILURES, ordered, require, same, segments, uint
from cgroup_v2 import COUNTERS
from owned_audit import exit_code
from owned_protocol import fingerprint
import run

GAUGES = {"current_bytes", "peak_bytes", "anon_bytes", "file_bytes"}
BASE = {"status", "wall_ns", "start", "mode", "case", "reference"}
CAPS = {"oversized_bytes", "oversized_rows"}


def snapshot(values, delta):
    counters = {k + "_delta" for k in COUNTERS} if delta else set(COUNTERS)
    optional = counters if delta else {"read_bytes", "pgmajfault"}
    require(
        values.keys() == GAUGES | counters
        and all(uint(v) or (k in optional and v is None) for k, v in values.items())
        and values["peak_bytes"],
        "invalid cgroup sample",
    )


def check_sample(row, config, bag):
    """Check the worker frame, the body protocol and its comparison independently."""
    mode, status = row["mode"], row["status"]
    clock = mode + "_ns"
    numbers = {clock, "bytes", "blank_nodes", "observed_rows", "id_rows" if mode == "ids" else "http_status"}
    fields = BASE | numbers | {"typed", "worker_exit", "aborted", "cross_mode", "cgroup"}
    require(
        BASE <= row.keys() <= fields
        and all(uint(row[k]) for k in row.keys() & numbers)
        and uint(row["wall_ns"], 1)
        and uint(row["start"], 1),
        "invalid sample",
    )
    require(("cgroup" in row) == ("cgroup_v2" in config), "missing or unexpected cgroup")
    if "cgroup" in row:
        snapshot(row["cgroup"], True)
    aborted = row.get("aborted", False)
    require(
        type(aborted) is bool
        and aborted == ("worker_exit" in row)
        and exit_code(row.get("worker_exit"))
        and (not aborted or status in ABORTS)
        and (aborted or status not in ABORTS - {"oversized_bytes"}),
        "abort status",
    )
    if clock in row:
        require(row[clock] <= row["wall_ns"], "worker clock outside request")
    if "bytes" in row:
        require(
            0 < row["bytes"] <= config["max_bytes"]
            and clock in row
            and status in {"ok", "unsupported_bnode", "invalid_answer", "oversized_rows"},
            "unexpected body",
        )
    if "http_status" in row:
        require(
            100 <= row["http_status"] <= 599
            and row["http_status"] != 200
            and clock in row
            and status
            in {"syntax", "storage_error", "unsupported", "error", "timeout", "memory_limit", "worker_oom"},
            "HTTP status",
        )
    if status == "ok":
        require("bytes" in row and fingerprint(row["typed"], config["max_rows"]), "invalid typed completion")
        if mode == "ids":
            require(row["id_rows"] == row["typed"][0], "wrong embedded count")
        if "blank_nodes" in row:
            require(
                config.get("blank_node_check") == run.ISOLATED_BNODES
                and 1 <= row["blank_nodes"] <= row["typed"][0],
                "invalid blank protocol",
            )
    else:
        require(status in FAILURES and not row.keys() & {"typed", "blank_nodes"}, "partial answer claim")
    if "observed_rows" in row:
        require(
            mode == "http"
            and status == "oversized_rows"
            and "bytes" in row
            and row["observed_rows"] > config["max_rows"],
            "invalid row overflow",
        )
    if status == "unsupported_bnode":
        require("bytes" in row, "missing blank body")
    if mode == "ids":
        if status in CAPS:
            require("bytes" not in row, "embedded cap cannot have a body")
        if status != "worker_oom":
            require(("id_rows" in row) == (status in CAPS or "bytes" in row), "missing or unexpected ID count")
        if status in CAPS | {"unsupported_bnode"}:
            require(
                not aborted
                and clock in row
                and (row["id_rows"] > config["max_rows"]) == (status == "oversized_rows"),
                "wrong cap",
            )
    elif status in CAPS:
        require(aborted if status == "oversized_bytes" else "observed_rows" in row, "HTTP cap")
    require(row["reference"] == run.compare(row, bag), "incorrect reference label")


def records(config, rows, bags):
    """Each attempted assignment must occur once, in the frozen suite order."""
    selected = ordered("full")
    output = {mode: {} for mode in config["binaries"]}
    order = {(mode, case.key): i for i, (mode, case) in enumerate(product(output, selected))}
    starts = dict.fromkeys(output, 1)
    previous = -1
    for row in rows:
        mode, key = row["mode"], row["case"]
        index = order.get((mode, key), -1)
        require(index > previous, "unknown, duplicate or reordered assignment")
        previous = index
        check_sample(row, config, bags.get(key))
        require(row["start"] == starts[mode], "worker sequence")
        if row.get("aborted"):
            starts[mode] += 1
        if mode == "ids" and "http" in output:
            require(
                key in output["http"] and row.get("cross_mode") == run.agreement(row, output["http"][key]),
                "incorrect cross-mode label",
            )
        else:
            require("cross_mode" not in row, "unexpected cross-mode result")
        output[mode][key] = row
    return selected, output


def workers(config, modes, leaves):
    """Only complete cgroup lifetimes can certify a complete worker ledger."""
    if "cgroup_v2" not in config:
        require(leaves is None, "unexpected worker ledger")
        return True
    if leaves is None:
        return False
    grouped = {mode: [] for mode in modes}
    for leaf in leaves:
        require(
            leaf.keys() == {"mode", "start", "worker_exit", "reason", "controls", "ready", "final"}
            and leaf["mode"] in modes
            and exit_code(leaf["worker_exit"])
            and uint(leaf["start"], 1)
            and same(leaf["controls"], config["cgroup_v2"]),
            "invalid worker",
        )
        for phase in ("ready", "final"):
            if phase == "ready" and leaf[phase] is None:
                continue
            snapshot(leaf[phase], False)
        require(
            leaf["reason"] in ABORTS | {"complete", "interrupted", "startup_oom", "exited_between_requests"}
            and (leaf["reason"] in {"worker_oom", "startup_oom"}) == bool(leaf["final"]["oom_kill"]),
            "unbound worker exit",
        )
        grouped[leaf["mode"]].append(leaf)
    require(leaves == [leaf for group in grouped.values() for leaf in group], "worker order")
    for mode, group in grouped.items():
        rows = list(modes[mode].values())
        if len(group) != (rows[-1]["start"] if rows else 0) or any(
            leaf["ready"] is None or leaf["reason"] not in ABORTS | {"complete"} for leaf in group
        ):
            return False
        segments(group, rows, config["cgroup_v2"])
    return True


def summary(samples, selected, bags, counts, blanks=None):
    """Each assignment has one primary outcome. Count-only checks are a separate diagnostic."""
    if blanks is None:
        blanks = {rescore_full.BLANK: 1}
    failures, comparisons, count_only = Counter(), Counter(), Counter()
    disputes = {}
    wrong, invalid, blank_conflicts = [], [], []
    for key, row in samples.items():
        status = row["status"]
        if status == "ok":
            comparisons[row["reference"]] += 1
            if row["reference"] == "mismatch":
                wrong.append(key)
            if row["reference"] == "match":
                require(row.get("blank_nodes", 0) == blanks.get(key, 0), "contradictory blank count on match")
            if key in blanks and row.get("blank_nodes") != blanks[key]:
                blank_conflicts.append(key)
        elif status == "invalid_answer":
            invalid.append(key)
        else:
            failures[status] += 1
            if status in CAPS | {"unsupported_bnode"}:
                n = row.get("id_rows", row.get("observed_rows"))
                if n is not None:
                    if key not in counts:
                        count_only["unverified"] += 1
                    elif counts[key] == n:
                        count_only["agree"] += 1
                    else:
                        count_only["disagree"] += 1
                        disputes[key] = dict(observed=n, expected=counts[key])
    return dict(
        assigned=len(selected),
        attempted=len(samples),
        missing=len(selected) - len(samples),
        reference_cases=len(bags),
        typed_match=comparisons["match"],
        typed_unverified=comparisons["unverified"],
        typed_wrong=len(wrong),
        invalid_answer=len(invalid),
        incomplete=dict(failures),
        count_only=dict(count_only),
        count_disputes=disputes,
        wrong_cases=wrong,
        invalid_cases=invalid,
        blank_conflicts=blank_conflicts,
    )
