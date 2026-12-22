"""Widen the linked deadlines while retaining all earlier pressure behavior."""

from contact_demo import require
import contact_memory as memory
import contact_mixed as mixed
from contact_rent_yago import read
import contact_thread as prior
from contact_yago import Panel

SOURCE = "e5c5be1d645820dd58c37ca7b6edf196f9fc79e8"
TREE = "a37e84d30c7ee5b62e37079074fc84935d71e904"
ARMS = ("contact-thread", "contact-wide")
PANEL = Panel((SOURCE, TREE), ARMS, frozenset(ARMS))
PRIOR = prior.PRIOR.parent / "thread"


def counters(d):
    plan = d["contact_policy"]
    if plan != "wide":
        require("thread_bits" not in d, "unexpected width")
        prior.counters(d)
        return
    n = min(d["sources"], d["targets"])
    bits = max(16, max(n, d["saturation_opened"]).bit_length())
    active = bool(d["contact_index_bytes"]) and not d["saturation_declined"] and bits <= 21
    require(
        d["thread_active"] == active and d["thread_bits"] == (bits if active else 0),
        "bad ledger width",
    )
    require(not active or (not d["park_declined"] and not d["park_bytes"]), "reserved twice")
    drains, passes, moved = (d["thread_" + k] for k in ("drains", "passes", "moved"))
    require(0 <= drains <= d["park_count"] and 0 <= passes <= bits * drains, "repeated deadline")
    require(2 * passes <= moved <= bits * d["park_count"], "impossible list sort")
    if not active:
        require(not (drains or passes or moved), "sort after denial")
    prior.old.accounting(d, compact=active)


def compare(d, reference):
    """The old implementation uses a heap at widths where the new one uses the ledger."""
    counters(d)
    require(reference["contact_policy"] == "thread", "wrong control")
    skip = {"contact_policy", "thread_bits"}
    if d["contact_policy"] == "wide" and d["thread_bits"] > 16:
        skip.update(
            (
                "thread_active",
                "park_bytes",
                "thread_drains",
                "thread_passes",
                "thread_moved",
                "peak_bytes",
            )
        )
        saving = reference["peak_bytes"] - d["peak_bytes"]
        require(0 <= saving <= reference["park_bytes"], "unexplained peak change")

    def stable(r):
        return {k: v for k, v in r.items() if k not in skip and not k.endswith("_ns")}

    require(stable(d) == stable(reference), "changed ordered decisions or work")


def verify(data, cap):
    counts, _ = mixed.verify_inputs(data, cap, PANEL)
    refs = {}
    for archive in ("classes",) if cap is None else ("degree-64", "degree-128"):
        earlier = read(PRIOR / (archive + ".json.gz"))
        for row in earlier["rows"]:
            if row["status"] == "ok" and row["plan"] == "contact-thread" and row["factor_path"]:
                refs[row["name"], row["sweep"]] = row["dispatch_path"][0]
    for row in data["rows"]:
        for d in row["dispatch_path"]:
            if d.get("contact_policy"):
                memory.accounting(d, data["meta"]["memory_mb"])
                counters(d)
        if row["status"] == "ok" and row["factor_path"]:
            (d,) = row["dispatch_path"]
            compare(d, refs[row["name"], row["sweep"]])
    return counts


if __name__ == "__main__":
    mixed.run(PANEL, verify, __doc__)
