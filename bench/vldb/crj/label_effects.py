#!/usr/bin/env python3
"""Two-by-two contrasts on the same completed queries in each mirrored block."""
from collections import Counter
import json
from pathlib import Path
from statistics import geometric_mean, median
import sys
from tempfile import TemporaryDirectory

from check_trials import inspect
from replay_campaign import unpack
from trials import require

CONTRASTS = {
    "second_label": ("hub", "two"),
    "second_label_after_matching": ("matching", "two_matched"),
    "match_one_label": ("hub", "matching"),
    "match_two_labels": ("two", "two_matched"),
}


def compare(manifest, by_arm):
    """Compute baseline / treatment. Retain failed cases in the completion table."""
    names = list(manifest["query_sha256"])
    blocks = 1 + manifest["schedule"][-1][0]
    clock = manifest["mode"] + "_ns"
    required = {a for pair in CONTRASTS.values() for a in pair}
    require(required == set(by_arm) and not manifest["diagnostics"], "wrong factorial design")
    failure = {}
    medians = {}
    for arm, rows in by_arm.items():
        for query in names:
            series = [r for r in rows if r["id"] == query]
            require(series, "missing condition")
            counts = Counter(r["status"] for r in series)
            if set(counts) != {"ok"}:
                failure.setdefault(query, {})[arm] = dict(counts)
                continue
            for b in range(blocks):
                values = [r[clock] for r in series if r["block"] == b and r["repeat"] >= 0]
                require(len(values) == 2 * manifest["runs"] and min(values) > 0, "missing or invalid duration")
                medians[arm, query, b] = median(values)
    common = [q for q in names if q not in failure]
    effects = {}
    for key, (a, b) in CONTRASTS.items():
        ratios = {q: [medians[a, q, i] / medians[b, q, i] for i in range(blocks)] for q in common}
        by_block = [round(geometric_mean(ratios[q][i] for q in common), 8) for i in range(blocks)] if common else []
        effects[key] = dict(control=a, treatment=b, geometric_mean_by_block=by_block,
                            by_query={q: [round(x, 8) for x in ratios[q]] for q in common})
    return dict(common=common, failures=failure, effects=effects)


def run(root):
    with TemporaryDirectory() as d:
        result = {}
        for mode in ("ids", "http"):
            tmp = Path(d) / mode
            unpack(root / f"labels-{mode}-timed", tmp)
            m, rows = inspect(tmp)
            require(m["mode"] == mode, "swapped modes")
            result[mode] = compare(m, rows)
        return result


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
