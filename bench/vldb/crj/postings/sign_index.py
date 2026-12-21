"""Count logical verdict, weight, index, head, chain and row-mask accesses."""
import json

from .sign_prefix import compositions, predict

CONTROLS = {"list": "minority", "bitmap": "minority", "list-exact": "exact", "bitmap-exact": "exact"}


def estimate(weights, arm):
    control = CONTROLS.get(arm, arm)
    plan = predict(weights, control)
    d, k, n = len(weights), plan.labels, sum(map(abs, weights))
    chunks = (n+31)//32
    indexed = words = overhead = 0
    if arm.startswith("list"):
        indexed = words = min(k, n-chunks)
        # Preserve the head, overwrite its high word. A selected label's
        # link is read as part of the usual occurrence-head load.
        overhead = 2*words
    elif arm.startswith("bitmap"):
        indexed, words = k, k//32
        # A completed chunk is merged into a head then read during marking.
        overhead = 3*words
    marked = [(w > 0) != plan.complement for w in weights]
    selected = sum(marked[:indexed])
    labels = sum(marked)
    if d and control != "linked":
        if (labels > min(d-1, plan.marks) or selected > min(labels, indexed, k-1)
                or plan.marks > n//2 or words > n-chunks):
            raise AssertionError("sign-index bound violated")
    weight_reads = sum(w > 0 for w in weights) if control == "minority" else k
    answers = k+d-indexed
    # Logical reads and writes. No inference about retired instructions,
    # cache misses, backing allocation layout, or machine cycles.
    total = answers + weight_reads + overhead + labels + 3*plan.marks + 2*chunks
    return plan, dict(indexed_labels=indexed, selected_labels=selected, index_words=words,
                      marked_labels=labels, marked_rows=plan.marks, inspected=k, answers=answers,
                      weights=weight_reads, index_accesses=overhead, mask_words=chunks, total=total)


def audit(limit=10):
    counts = {arm: dict(tight_selected=0, covered_all=0, fewer_lookups=0, fewer_accesses=0,
                        more_accesses=0, tied_accesses=0) for arm in CONTROLS}
    seen = 0
    for n in range(1, limit+1):
        for weights in compositions(n):
            seen += 1
            baseline = {c: estimate(weights, c) for c in ("minority", "exact")}
            for arm, control in CONTROLS.items():
                plan, obs = estimate(weights, arm)
                ref, start = baseline[control]
                k, h, delta = plan.labels, obs["indexed_labels"], start["total"]-obs["total"]
                if ref != plan or obs["answers"]+h != start["answers"]:
                    raise AssertionError("non-equivalent index")
                if arm.startswith("bitmap"):
                    if delta != k-3*(k//32) or 32*delta < 29*k:
                        raise AssertionError("bitmap access bound")
                elif delta != -h:
                    raise AssertionError("unexpected list delta")
                counter = counts[arm]
                counter["covered_all"] += h == k
                counter["fewer_lookups"] += h > 0
                counter["fewer_accesses"] += delta > 0
                counter["tied_accesses"] += delta == 0
                counter["more_accesses"] += delta < 0
                counter["tight_selected"] += 0 < obs["selected_labels"] == min(k-1, plan.marks, h)
    return dict(limit=limit, compositions=seen, arms=counts)


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2))
