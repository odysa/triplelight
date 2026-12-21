"""Check the private measurements before releasing any pooled evidence."""
from collections import Counter
import re

from .selection import (
    CACHE_MIB, CAP, FILES, MAX_BYTES, REASONS, ROLES, STORE, VARIANTS,
    WALL_SECONDS, matrix, protocol, require, signature,
)

FIELDS = """\
 peak_reserved_bytes admitted_bytes reserved_bytes refusals refused_bytes unwound_bytes
 materialized_rows materialized_bytes flat_rows flat_bytes spill_bytes peak_spill_bytes
 live_spill_bytes aborted_spill_bytes cleanup_failures packed_index_selections
 packed_index_fallbacks packed_index_bytes spill_replacement_requested_bytes
 spill_replacement_committed_bytes spill_replacement_denied_bytes spill_replacement_failed_bytes
 spill_trials spill_rewinds spill_discarded_rows spill_trial_records spill_trial_consumed_bytes
 spill_trial_fetched_bytes spill_replay_records spill_replay_consumed_bytes
 spill_replay_fetched_bytes spill_checkpoint_rows spill_skipped_probe_records
 spill_skipped_probe_bytes spill_checkpoint_matches spill_checkpoint_invalidations
 spill_price_positions spill_price_evaluations spill_price_selections spill_price_certificates
 saturated""".split()
STATUSES = {
    "ok", "timeout", "memory_limit", "unsupported", "syntax", "storage_error", "cancelled",
    "graph_error", "unexpected_result", "oversized_rows", "oversized_bytes", "binding_marker",
}


def rss_unit(system):
    return {"Darwin": "bytes", "Linux": "KiB"}.get(system, "native")


def number(value):
    return type(value) is int and 0 <= value < 2**64


def sha(value, size=64):
    return type(value) is str and re.fullmatch(f"[a-f0-9]{{{size}}}", value)


def parse(frame):
    require(frame.endswith(b"\n"), "incomplete header")
    fields = frame.decode("ascii").split()
    require(len(fields) == 6 + len(FIELDS) and fields[0] in STATUSES,
            "unknown frame")
    first = fields[4]
    fields[4] = "0" if first == "-" else first
    require(all(v.isdecimal() for v in fields[1:]), "malformed counter")
    count, size, query, binding, encoded_ns, *values = map(int, fields[1:])
    require(size <= MAX_BYTES and (size > 0) == (fields[0] == "ok"), "unexpected body")
    return dict(status=fields[0], rows=count, size=size, query_ns=query,
                binding_ns=None if first == "-" else binding, encoded_ns=encoded_ns,
                ledger=dict(zip(FIELDS, values, strict=True)))


def check_plan(plan):
    required = protocol()
    require(plan.keys() == set(required) | {"census", "pairs"}
            and all(plan[k] == v for k, v in required.items()), "different protocol")
    census = plan["census"]
    require(census["queries"] == 2658 and sum(census["counts"].values()) == 2658
            and census["counts"].keys() == set(REASONS), "missing shape classes")
    require(census["families"].keys() == FILES.keys(), "missing family")
    folded = Counter()
    for name, stats in census["families"].items():
        require(stats["queries"] == FILES[name][0], "wrong family denominator")
        require(sha(stats["classification_sha256"]) and sum(stats["counts"].values()) == stats["queries"],
                "malformed family census")
        folded.update(stats["counts"])
    require(folded == Counter(census["counts"]), "lost family labels")
    pairs = plan["pairs"]
    require(pairs.keys() == {"denominators", "labels", "selected", "preflight", "cardinalities_sha256"},
            "unexpected selection fields")
    require(pairs["denominators"] == dict(oversized_rows=9, large_input=14, empty_input=5,
            empty_answer=3, small=5, active=16) and sha(pairs["cardinalities_sha256"]),
            "unexpected selection denominator")
    require(all(sha(k) for k in pairs["labels"]) and Counter(pairs["labels"].values()) == pairs["denominators"],
            "missing pair exclusion")
    require(sum(pairs["preflight"]["counts"].values()) == 544 and sha(pairs["preflight"]["signature"]),
            "missing preflight")
    require(pairs["selected"].keys() == set(ROLES), "missing stratum")
    taken = set()
    for role, row in pairs["selected"].items():
        label = {"empty": "empty_answer", "small": "small"}.get(role, "active")
        require(row.keys() == {"answer", "variants", "original"}, "unexpected selection details")
        variants = row["variants"]
        size, answer = row["answer"]
        require(number(size) and size <= CAP and sha(answer) and (size == 0) == (role == "empty"),
                "malformed independent bag")
        require(variants.keys() == set(VARIANTS) and all(sha(v) for v in variants.values())
                and row["original"] == variants["original"] and pairs["labels"][row["original"]] == label,
                "malformed selected sibling")
        taken.update(variants.values())
    require(len(taken) == len(ROLES) * len(VARIANTS), "duplicated sibling")


def check_ledger(report, cap, policy):
    require(report.keys() == set(FIELDS) and all(number(v) for v in report.values()),
            "missing or invalid runtime counters")
    for name in ("reserved_bytes", "live_spill_bytes", "cleanup_failures", "saturated"):
        require(report[name] == 0, "failed release or saturated ledger")
    peak = report["peak_reserved_bytes"]
    require(peak <= cap and peak <= report["admitted_bytes"], "invalid peak")
    require(report["peak_spill_bytes"] <= report["spill_bytes"]
            and report["aborted_spill_bytes"] <= report["spill_bytes"],
            "unaccounted scratch bytes")
    require(report["spill_replacement_requested_bytes"] >= sum(report["spill_replacement_"+outcome+"_bytes"]
            for outcome in ("committed", "failed", "denied")), "unaccounted replacement")
    for phase in ("trial", "replay"):
        require(report[f"spill_{phase}_fetched_bytes"] >= report[f"spill_{phase}_consumed_bytes"],
                "consumer overtook byte source")
    require(report["spill_rewinds"] <= report["spill_trials"]
            and report["spill_price_positions"] >= report["spill_price_evaluations"]
            >= report["spill_price_selections"] >= report["spill_price_certificates"],
            "inconsistent trial counters")
    if policy != "observed":
        require(report["spill_trials"] == 0, "observer leaked into another arm")
    if policy not in ("packed", "observed"):
        require(report["packed_index_selections"] == 0, "packed build on decoded arm")


def check_sample(plan, expected, row):
    role, variant, _, quota, policy, _ = expected
    chosen = plan["pairs"]["selected"][role]
    require(sha(row["opening"]) and row.keys() == {"opening", "label", "query_sha256", "status", "rows", "size", "query_ns", "binding_ns",
                           "encoded_ns", "wall_ns", "ledger", "validation", "typed"},
            "unknown sample fields")
    require(row["label"] == list(expected) and row["query_sha256"] == chosen["variants"][variant],
            "wrong ticket or query fingerprint")
    require(row["status"] in STATUSES and all(number(row[k]) for k in
            ("rows", "size", "query_ns", "encoded_ns", "wall_ns")), "unexpected reply")
    require(row["query_ns"] <= row["encoded_ns"] <= row["wall_ns"] <= WALL_SECONDS * 10**9,
            "inconsistent clocks")
    binding = row["binding_ns"]
    if row["status"] == "ok":
        require(0 < row["size"] <= MAX_BYTES and row["validation"] == "ok"
                and row["typed"] == chosen["answer"] and row["rows"] == chosen["answer"][0],
                "typed answer mismatch")
        if row["rows"]:
            require(number(binding) and row["query_ns"] <= binding <= row["encoded_ns"],
                    "missing first complete binding")
        else:
            require(binding is None, "nonexistent binding")
    else:
        require(row["typed"] is None and row["validation"] == "no_body" and not row["size"]
                and binding is None, "unexpected partial answer")
    check_ledger(row["ledger"], quota << 20, policy)
    if variant == "original":
        require(not row["ledger"]["spill_bytes"], "blocking spill on excluded original")


def check_worker(plan, capture):
    check_plan(plan)
    metadata = capture["metadata"]
    require(capture["close"] == dict(status="complete", store_sha256=STORE, exit=0),
            "incomplete worker session")
    require(metadata.keys() == {"plan_sha256", "binary_sha256", "revision", "driver", "store_sha256",
                                "started_ns", "cache_mib", "host", "system", "machine"}
            and metadata["plan_sha256"] == signature(plan) and sha(metadata["binary_sha256"])
            and all(sha(metadata[k], 40) for k in ("revision", "driver")) and metadata["store_sha256"] == STORE
            and number(metadata["started_ns"]) and metadata["cache_mib"] == CACHE_MIB and metadata["host"] == "shared"
            and all(re.fullmatch(r"[\w.-]{1,50}", metadata[k], flags=re.ASCII) for k in ("system", "machine")),
            "missing worker identity")
    process = capture["process"]
    require(process.keys() == {"workers", "startup_ns", "shutdown_ns", "session_ns", "maxrss",
                               "rss_unit", "minflt", "majflt"}
            and all(number(process[k]) for k in process if k != "rss_unit")
            and process["workers"] == 1 and process["maxrss"] > 0
            and process["rss_unit"] == rss_unit(metadata["system"]),
            "missing or inconsistent process accounting")
    require(process["session_ns"] >= process["startup_ns"]+process["shutdown_ns"],
            "session clock omitted startup or shutdown")


def check(plan, capture):
    require(capture.keys() == {"metadata", "samples", "close", "process"}, "invalid private capture")
    check_worker(plan, capture)
    process, samples = capture["process"], capture["samples"]
    require(len(samples) == len(matrix()) == len({row["opening"] for row in samples}),
            "missing calls or repeated openings")
    for label, row in zip(matrix(), samples, strict=True):
        check_sample(plan, label, row)
    require(process["session_ns"] >= process["startup_ns"]+process["shutdown_ns"]
            + sum(row["wall_ns"] for row in samples), "session clock omitted requests")
