"""Measure an outstanding exception against the identical mixed witness scheduler."""

from contact_demo import require
import contact_memory as memory
import contact_mixed as mixed
from contact_park_model import PLANS
from contact_rent_yago import read
from contact_yago import Panel

SOURCE = "f894bd7a21d6c33810a32afcbbc031cb77f84fec"
TREE = "7b1e5a0492ce910ad9e03f1dbebff8d9a0e8617d"
ARMS = tuple("contact-" + x for x in PLANS)
PANEL = Panel((SOURCE, TREE), ARMS, frozenset())
REVERSED = Panel(PANEL.pin, ARMS[::-1], frozenset())
PRIOR = mixed.PRIOR.parent / "mixed"
COUNTERS = ("tentative", "released", "expired", "count", "peak", "resumed", "negative", "skipped")


def accounting(d, *, compact=False):
    """Test invariants shared by full and interrupted visits, including optional denials."""
    n = min(d["sources"], d["targets"])
    live = bool(d["contact_index_bytes"] and not d["saturation_declined"])
    require(d["saturation_bytes"] == (4 * n if live else 0), "wrong suffix charge")
    if not d["fallback"] and live:
        require(d["saturation_opened"] == d["window_resumed"], "incomplete active domain")
    if d["contact_policy"] == "mixed":
        mixed.witness(d, n)
        require("park_bytes" not in d, "unexpected debt capacity")
        return
    require(d["contact_policy"] in ("park", "thread", "wide"), "wrong plan")
    p = {k: d["park_" + k] for k in COUNTERS}
    require(all(type(v) is int and v >= 0 for v in p.values()), "negative debt counter")
    admitted = live and not d["park_declined"]
    require(d["park_bytes"] == (16 * n if admitted and not compact else 0), "wrong debt charge")
    if not admitted:
        require(not any(p.values()), "debt after denial")
    require(
        p["peak"] <= p["count"] <= n and p["count"] <= d["saturation_prepaid"],
        "impossible active debt",
    )
    require(p["negative"] <= p["resumed"] <= d["pairs"], "lost deadline")
    require(
        p["count"] + p["released"] + p["expired"] <= p["tentative"] <= d["pairs"],
        "reused tentative",
    )
    pending = p["count"] - p["resumed"] - p["skipped"]
    require(0 <= pending <= p["peak"], "missing or duplicate obligation")
    require(d["fallback"] or pending == 0, "successful with unresolved debt")
    require(
        d["saturation_columns"] + p["count"] <= d["contact_closed_columns"], "duplicate closure"
    )
    require(d["saturation_labels"] <= d["edges"] + n, "duplicate group skip")
    require(
        d["saturation_expired"] <= d["saturation_hits"] + p["tentative"],
        "unfunded group interior",
    )
    require(d["saturation_prepaid"] <= d["contact_future_pairs"], "unpaid future")


def compare(d, reference):
    require(d["paid_sha256"] == reference["paid_sha256"], "event order changed")
    for key in memory.PROOFS:
        if key in reference or key in d:
            require(d[key] == reference[key], f"different paired work in {key}")
    require(d["pairs"] <= reference["pairs"], "more decisions")
    require(
        d["contact_bulk"] + d["pairs"] == reference["contact_bulk"] + reference["pairs"],
        "wrong decision partition",
    )
    if d["contact_policy"] == "mixed":
        for k in ("pairs", "demand_sha256", "peak_bytes", "contact_closed_columns"):
            require(d[k] == reference[k], f"mixed reference changed {k}")


def verify(data, cap, *, panel=PANEL):
    counts, _ = mixed.verify_inputs(data, cap, panel)
    old = read(PRIOR / ("classes.json.gz" if cap is None else f"degree-{cap}.json.gz"))
    refs = {
        (r["name"], r["sweep"]): r["dispatch_path"][0]
        for r in old["rows"]
        if r["status"] == "ok" and r["plan"] == "contact-mixed" and r["factor_path"]
    }
    for r in data["rows"]:
        for d in r["dispatch_path"]:
            if d.get("contact_policy"):
                memory.accounting(d, data["meta"]["memory_mb"])
                accounting(d)
        if r["status"] == "ok" and r["factor_path"]:
            (d,), (f,) = r["dispatch_path"], r["factor_path"]
            require(d["window_bytes"] == 8 * max(f["sources"], f["targets"]), "opening charge")
            compare(d, refs[r["name"], r["sweep"]])
    return counts


if __name__ == "__main__":
    mixed.run(PANEL, verify, __doc__)
