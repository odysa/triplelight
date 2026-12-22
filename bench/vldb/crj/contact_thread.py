"""Same data, payments and schedule, replacing the explicit deadline queue."""

import contact_memory as memory
from contact_demo import require
import contact_mixed as mixed
import contact_park as old
from contact_rent_yago import read
from contact_yago import Panel

SOURCE = "f46d1be60081669f23b837a1d567f1ce2498fdf3"
TREE = "10a23ebbffec092cd9d318564c948ec7c7508ae5"
ARMS = (*old.ARMS, "contact-thread")
PANEL = Panel((SOURCE, TREE), ARMS, frozenset(ARMS[1:]))
PRIOR = old.PRIOR.parent / "park"


def counters(d):
    """Bound dynamic work separately from checked allocation sizes."""
    plan = d["contact_policy"]
    if plan != "thread":
        require("thread_active" not in d, "unrequested short path")
        old.accounting(d)
        return
    n = min(d["sources"], d["targets"])
    expected = (
        bool(d["contact_index_bytes"])
        and not d["saturation_declined"]
        and max(n, d["saturation_opened"]) <= 65535
    )
    require(d["thread_active"] == expected, "wrong short path selection")
    if expected:
        require(not d["park_declined"] and not d["park_bytes"], "charged an external queue")
    drains, passes, moved = (d["thread_" + k] for k in ("drains", "passes", "moved"))
    require(0 <= drains <= d["park_count"] and 0 <= passes <= 16 * drains, "too many sorted lists")
    require(2 * passes <= moved <= 16 * d["park_count"], "wrong radix work")
    if not expected:
        require(not (drains or passes or moved), "inactive schedule did work")
    # Apply the same accounting invariants while substituting exactly
    # the queue payload already checked above.
    old.accounting(d, compact=expected)


def compare(d, ref):
    """Match old physical order. The only allowed adaptive differences are storage and time."""
    counters(d)
    thread = d["contact_policy"] == "thread"
    require(ref["contact_policy"] == ("park" if thread else d["contact_policy"]), "wrong reference")
    exempt = {"contact_policy", "park_bytes", "peak_bytes"} if thread else set()
    for key, v in ref.items():
        if not key.endswith("_ns") and key not in exempt:
            require(d[key] == v, f"replay drift at {key}")
    if thread:
        # A smaller initial queue can change the growth tier at a cap.
        # All admissions are verified independently of the queue saving.
        require(d["peak_bytes"] > 0, "no peak")


def verify(data, cap):
    counts, _ = mixed.verify_inputs(data, cap, PANEL)
    # The original 64 MiB run contains interrupted calls. Each successful
    # sweep also has a 128 MiB reference using the same native graph.
    prior = read(PRIOR / ("classes.json.gz" if cap is None else "degree-128.json.gz"))
    refs = {
        (r["name"], r["sweep"], r["plan"]): r["dispatch_path"][0]
        for r in prior["rows"]
        if r["status"] == "ok" and r["factor_path"]
    }
    for r in data["rows"]:
        for d in r["dispatch_path"]:
            if d.get("contact_policy"):
                memory.accounting(d, data["meta"]["memory_mb"])
                counters(d)
        if r["status"] == "ok" and r["factor_path"]:
            (d,) = r["dispatch_path"]
            base = "contact-park" if r["plan"] == "contact-thread" else r["plan"]
            compare(d, refs[r["name"], r["sweep"], base])
    return counts


if __name__ == "__main__":
    mixed.run(PANEL, verify, __doc__)
