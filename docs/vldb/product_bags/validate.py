"""Keep payload check, trace admission, memory outcomes and shutdown independent."""

import json

from ..anchors import comparison
from . import blanks, design
from .partition import require
from audit_pack import uint
from factor_compressed_receipts import ABORTS, memory, observed
from prepare import digest
from run import unique_object
from worker import PIPE_STATUSES


def compare(query, rows, raw, independent=None):
    if query.scalar or query.expected is not None:
        require(independent is None, "misapplied HDT reference")
        return comparison.compare(query, rows, raw)
    try:
        payload = json.loads(raw, object_pairs_hook=unique_object)
        names = payload["head"]["vars"]
        bag = payload["results"]["bindings"]
        if (
            not isinstance(names, list)
            or tuple(sorted(names)) != query.names
            or not isinstance(bag, list)
            or len(bag) != rows
        ):
            return "malformed"
        if rows != query.size:
            return "wrong_length"
        signature = blanks.normalize(names, bag)
        if signature["status"] not in ("typed", "renamed"):
            return signature["status"]
        if independent is None:
            return "length"
        if any(value != independent[key] for key, value in signature.items()):
            return "wrong_bag"
        return "hdt_" + signature["status"]
    except (AttributeError, IndexError, ValueError, KeyError, TypeError, UnicodeError):
        return "malformed"


def score(folder, record, query, mode, answer=None):
    require(
        record["query"] == digest(query.query) and mode in design.MODES and record["mode"] == mode,
        "changed assignment",
    )
    reply = record["reply"]
    status = reply["status"]
    if status in ("space", "window"):
        require(
            set(record) == {"query", "mode", "reply"} and reply == {"status": status},
            "partial unstarted request",
        )
        return dict(status=status, check="skipped", route="unstarted", work={})
    shutdown = record["shutdown"]
    require(
        status in PIPE_STATUSES | ABORTS and shutdown in ("complete", "aborted", "failed"),
        "unknown worker status",
    )
    require(reply.get("aborted", False) == (shutdown == "aborted"), "inconsistent abort")
    # The mixed eligibility rule dispatches the unmodified product consumer and trace.
    consumer = "product" if mode == "mixed" else "off"
    route, work = comparison.route((folder / "trace").read_bytes(), query, consumer)
    result = dict(
        status=status,
        route=route,
        work=work,
        shutdown=shutdown,
        memory=memory(folder, shutdown),
        process=observed(record["samples"]),
    )
    rows = reply.get("id_rows")
    if status == "ok":
        require(uint(rows) and isinstance(record["body"], str), "missing complete response")
        result["check"] = compare(query, rows, bytes.fromhex(record["body"]), answer)
    else:
        require(record.get("body") is None, "payload on failed result")
        result["check"] = "unavailable"
        if status in ("oversized_rows", "oversized_bytes"):
            require(uint(rows), "missing full length")
            result["check"] = "length" if not query.scalar and rows == query.size else "wrong_length"
    if shutdown != "complete":
        result["provisional"] = result["check"]
        result["check"] = "unclean"
    return result
