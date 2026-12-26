"""Keep operator-stage observations separate from the role/root prefix objective."""

from collections import Counter
import json

from ...wdbench.prepare import digest
from .report import check, fingerprint, natural

PRODUCT = ("out", "components", "leaves", "passes", "keys", "links", "witnesses",
           "counts", "leaf_ids", "cells", "bits")
HANDOFF = ("seeds", "pending", "slots", "scanned", "proof_steps", "staged", "out")


def product(event):
    """Validate the terminal SELECT's expansion without projecting it onto CRJ events."""
    values = event.get("counters")
    outcome = event.get("outcome")
    check(event.get("mode") == "anchors" and event.get("consumer") == "select"
          and outcome in ("accepted", "budget", "frontier", "overflow")
          and isinstance(values, dict) and set(values) == set(PRODUCT) and all(map(natural, values.values())),
          "invalid product stage")
    width = values["components"] + values["leaves"]
    out = values["out"]
    check(2 <= values["components"] <= 4 and values["keys"] == values["links"]
          and values["passes"] in (1, 2) and values["bits"] <= 128, "invalid product counts")
    if outcome == "accepted":
        check(values["cells"] == width * out and values["passes"] == 1 + int(out > 0)
              and values["bits"] == out.bit_length(), "invalid product expansion")
    else:
        check(out == 0, "partial product output")
    return dict(outcome=outcome, **values)


def handoff(event):
    outcome, observed = event.get("outcome"), event.get("observed")
    check(outcome in ("accepted", "nodes", "work", "budget", "output", "no-progress")
          and observed in ("resume", "early", "frontier", "preflight")
          and all(natural(event.get(k)) for k in HANDOFF)
          and 1 <= event["pending"] <= event["seeds"]
          and event["proof_steps"] <= 8 * event["slots"] and event["staged"] <= event["scanned"]
          and event["out"] == (event["staged"] if outcome == "accepted" else 0),
          "invalid anchor handoff")
    return dict(outcome=outcome, observed=observed, **{k: event[k] for k in HANDOFF})


def observe(row):
    trace = row.get("trace")
    check(row["mode"] == "ids" and not {"ids_ns", "http_ns", "wall_ns"}.intersection(row)
          and isinstance(trace, dict) and "error" in trace and trace["error"] is None, "unexpected clock, interface or trace failure")
    body = {k: v for k, v in trace.items() if k not in ("error", "signature_sha256")}
    fields = {"plans", "batches", "handoffs"}
    check(fields <= body.keys() <= fields | {"physical"}
          and digest(json.dumps(body, separators=(",", ":"), sort_keys=True).encode()) == trace.get("signature_sha256"),
          "changed diagnostic signature")
    plans = body["plans"]
    check(isinstance(plans, dict) and isinstance(body["handoffs"], list) and isinstance(body["batches"], list)
          and isinstance(body.get("physical", []), list)
          and all(isinstance(e, dict) for e in body["handoffs"])
          and all(isinstance(e, dict) and "axis" in e for e in body.get("physical", ())),
          "invalid diagnostic fields")
    products = [product(event) for event in body.get("physical", ()) if event["axis"] == "product"]
    handoffs = [handoff(event) for event in body["handoffs"]]
    check(all(map(natural, plans.values())) and plans.get("anchor-reuse", 0) == len(handoffs)
          and plans.get("anchor-product", 0) == len(products), "missing or extra anchor markers")
    ok = row["status"] == "ok"
    check(ok == ("typed" in row), "invalid typed result state")
    reported = row.get("id_rows")
    check(reported is None or natural(reported), "invalid result rows")
    if ok:
        count, sha = row["typed"]
        check(natural(count) and fingerprint(sha) and count == reported, "invalid typed result")
    for event in products:
        if event["outcome"] == "accepted" and reported is not None:
            check(event["out"] == reported, "product output and ID frame disagree")
    return dict(reported_rows=reported, typed_rows=reported if ok else None, products=products, handoffs=handoffs)


def outside_prefix(stages):
    return bool(stages["products"] or stages["handoffs"])


def require_prefix_only(sample):
    """Check the complete collector row before a private, single-request cut."""
    observed = observe(sample)
    check(not outside_prefix(observed), "anchor work has no role/root prefix ratio")
    return observed


def unpriced(row):
    check("crj_tape" not in row and not row["trace"]["batches"], "expected product-only diagnostic")
    stages = observe(row)
    return dict(id=row["case"], status=row["status"], stages=stages, ratio=None,
                evidence="product_stage" if stages["products"] else "no_product_marker")


def summary(rows):
    observed = [row["stages"] for row in rows]
    reported = [s["reported_rows"] for s in observed if s["reported_rows"] is not None]
    typed = [s["typed_rows"] for s in observed if s["typed_rows"] is not None]
    return dict(
        requests=len(rows),
        typed_answers=len(typed),
        typed_rows=sum(typed) if typed else None,
        reported_answers=len(reported),
        reported_rows=sum(reported) if reported else None,
        products=Counter(p["outcome"] for s in observed for p in s["products"]),
        handoffs=Counter(p["outcome"] for s in observed for p in s["handoffs"]),
    )
