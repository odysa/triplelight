"""Replay typed SELECTs and COUNT mirrors separately. A plan marker is required to claim activation."""

from collections import Counter
import json
import re

from . import terms
from audit_pack import require, uint
from factor_compressed_receipts import ABORTS, memory, observed
from factor_panel import expected_document
from prepare import digest
from run import unique_object
from worker import PIPE_STATUSES

TRACE = rb"plan_trace strategy=anchor-product "
METRICS = ("components", "leaves", "passes", "keys", "links", "witnesses", "counts", "leaf_ids", "cells", "bits")
PATTERN = re.compile(TRACE + rb"patterns=0 in=1 out=([0-9]+) us=[0-9]+ consumer=(count|select)"
                     + b"".join(b" " + key.encode() + rb"=([0-9]+)" for key in METRICS)
                     + rb" outcome=(accepted|budget|frontier|overflow)")


def term(node):
    category = node["type"]
    if not isinstance(node["value"], str):
        return False
    if category in ("uri", "bnode"):
        return set(node) == {"type", "value"} and bool(node["value"])
    return (category == "literal" and node.keys() <= {"type", "value", "xml:lang", "datatype"}
            and not {"xml:lang", "datatype"} <= node.keys()
            and all(isinstance(v, str) and v for k, v in node.items() if k not in ("type", "value")))


def compare(query, rows, raw, extra=None):
    """Return the strongest supported conclusion without treating a length as a bag."""
    try:
        data = json.loads(raw, object_pairs_hook=unique_object)
        if query.scalar:
            return "scalar" if rows == 1 and data == expected_document(query.size) else "wrong_scalar"
        names = data["head"]["vars"]
        bag = data["results"]["bindings"]
        if (not isinstance(names, list) or tuple(sorted(names)) != query.names or not isinstance(bag, list)
                or len(bag) != rows or not all(isinstance(r, dict) and r.keys() == set(names)
                                              and all(term(value) for value in r.values()) for r in bag)):
            return "malformed"
        if rows != query.size:
            return "wrong_length"
        signature = terms.normalized(query.names, bag)
        if signature["status"] == "linked_blanks":
            return "linked_blanks"
        if query.expected is not None:
            return "typed" if signature["status"] == "typed" and signature["sha256"] == query.expected else "wrong_bag"
        if extra is None:
            return "length"
        if any(signature[key] != extra[key] for key in signature):
            return "wrong_bag"
        return "hdt_" + signature["status"]
    except (TypeError, KeyError, ValueError, IndexError, UnicodeError):
        return "malformed"


def route(raw, query, mode):
    hits = [line for line in raw.splitlines() if line.startswith(TRACE)]
    if not hits:
        return ("ordinary" if mode == "off" or query.family != "eligible" else "unconfirmed"), {}
    if mode != "product" or query.family != "eligible":
        return "unexpected_activation", {}
    if len(hits) != 1 or not (match := PATTERN.fullmatch(hits[0])):
        return "invalid_trace", {}
    out, consumer, *values, outcome = match.groups()
    work = dict(zip(METRICS, map(int, values), strict=True))
    if consumer != (b"count" if query.scalar else b"select"):
        return "wrong_consumer", work
    if not (2 <= work["components"] <= 4 and work["components"] + work["leaves"] == len(query.names)
            and work["passes"] <= 2 and work["bits"] <= 128):
        return "invalid_work", work
    if outcome != b"accepted":
        return (outcome.decode() if int(out) == 0 else "partial"), work
    if query.scalar:
        shape = int(out) == 1 and not work["leaf_ids"] and not work["cells"] and work["passes"] == 1
    else:
        shape = (int(out) == query.size and work["cells"] == query.size * len(query.names)
                 and work["leaf_ids"] <= query.size * work["leaves"] and work["passes"] == 1 + bool(query.size))
    if work["bits"] != query.size.bit_length() or not shape:
        return "invalid_work", work
    return "accepted", work


def score(folder, record, query, mode, extra=None):
    require(record["query"] == digest(query.query) and record["mode"] == mode, "different assignment")
    reply = record["reply"]
    status = reply["status"]
    if status in ("window", "space"):
        require(set(record) == {"query", "mode", "reply"} and reply == {"status": status}, "partial skip")
        return dict(status=status, check="skipped", route="unstarted", work={})
    require(status in PIPE_STATUSES | ABORTS and record["shutdown"] in ("complete", "aborted", "failed"),
            "unknown worker outcome")
    require(reply.get("aborted", False) == (record["shutdown"] == "aborted"), "shutdown mismatch")
    active, work = route((folder / "trace").read_bytes(), query, mode)
    observed_memory = memory(folder, record["shutdown"])
    result = dict(status=status, route=active, work=work, shutdown=record["shutdown"],
                  memory=observed_memory, process=observed(record["samples"]))
    rows = reply.get("id_rows")
    if status == "ok":
        require(uint(rows) and isinstance(record["body"], str), "missing result")
        result["check"] = compare(query, rows, bytes.fromhex(record["body"]), extra)
    else:
        require(record.get("body") is None, "unexpected provisional payload")
        if status in ("oversized_rows", "oversized_bytes"):
            require(uint(rows), "missing complete row count")
            result["check"] = "length" if not query.scalar and rows == query.size else "wrong_length"
        else:
            result["check"] = "unavailable"
    if record["shutdown"] != "complete":
        result["provisional"] = result["check"]
        result["check"] = "unclean"
    return result


def aggregate(rows):
    paid = [row["memory"] for row in rows if row.get("memory")]
    process = [row["process"] for row in rows if row.get("process")]
    def peak(records, key):
        return max((r[key] for r in records if key in r), default=None)
    return dict(assigned=len(rows), outcomes=Counter(row["status"] for row in rows),
                conclusions=Counter(row["check"] for row in rows), routes=Counter(row["route"] for row in rows),
                shutdown=Counter(row.get("shutdown", "unstarted") for row in rows),
                work={k: sum(r["work"].get(k, 0) for r in rows) for k in METRICS},
                ledger=len(paid), peak_reserved=peak(paid, "peak_reserved_bytes"),
                reported={k: sum(r[k] for r in paid) for k in ("refusals", "spill_bytes", "materialized_rows", "flat_rows")},
                sampled=sum("rss" in r for r in process), peak_rss=peak(process, "rss"),
                peak_footprint=peak(process, "footprint"))
