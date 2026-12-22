"""Post hoc comparison to the previous reader's scalar controls. No new physical runs."""
import argparse
import json
from pathlib import Path

from role_checks import records, require
from source_plan import ARMS, BLOCKS, CACHES, PANELS, PRIOR
from source_release import PAIRS, contrast, read, replay


def collect(items, label):
    result = {}
    for item in items:
        _, cache, panel, arm, i = item["job"]
        if arm not in label:
            continue
        key = cache, panel, arm, i
        require(key not in result and item["status"] == "ok", "missing or duplicate case")
        replies = records(item["samples"])["sample"]
        require(len(replies) == 4, "expected four ordered calls")
        result[key] = replies
    return result


def history(folder, report):
    require(not report["failures"] and not report["physical"]["prior_errors"],
            "historical comparison requires exact reproduction of the disabled controls")
    old, new = read(PRIOR), read(folder / "physical.json.gz")
    require(old["registration"]["cases"] == new["registration"]["cases"], "case drift")
    observed = collect(old["samples"], ("cursor",))
    observed.update(collect(new["samples"], ARMS))
    results = {}
    for cache in CACHES:
        for panel in PANELS:
            scalar = [observed[cache, panel, "cursor", i] for i in range(BLOCKS)]
            for arm in ("cursor", *ARMS):
                sequences = [observed[cache, panel, arm, i] for i in range(BLOCKS)]
                for control, candidate in zip(scalar, sequences, strict=True):
                    require(all(a[f] == b[f] for a, b in zip(control, candidate, strict=True)
                                for f in ("count", "digest")), "changed historical answers")
                phases = {f: [sum(s[j][f] for s in sequences) for j in range(4)]
                          for f in ("bytes", "reads", "probes")}
                deltas = [sum(a["bytes"] - b["bytes"] for a, b in zip(x, y, strict=True))
                          for x, y in zip(sequences, scalar, strict=True)]
                results[f"{cache}-{panel}-{arm}"] = dict(phase=phases, vs_cursor=contrast(deltas))
    return results


def cohorts(groups):
    """Combine signs across the four cells. Report bounds on cell medians, never their average."""
    result = {}
    for stage in ("first", "four"):
        for left, right in PAIRS:
            for role in ("capture", "replay", "refused", "bypass"):
                if stage == "first" and role == "replay":
                    continue
                suffix = f"{stage}-{role}-{left}-{right}"
                cells = [groups[f"{c}-{p}-{suffix}"] for c in CACHES for p in PANELS]
                stats = {f: sum(row[f] for row in cells) for f in ("n", "lower", "higher", "equal", "total")}
                stats.update(median_min=min(row["median"] for row in cells),
                             median_max=max(row["median"] for row in cells),
                             minimum=min(row["minimum"] for row in cells),
                             maximum=max(row["maximum"] for row in cells))
                result[suffix] = stats
    return result


def compare(folder):
    report = replay(folder)
    return dict(post_hoc=True, history=history(folder, report), cohorts=cohorts(report["paired"]["call_ns"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.folder), indent=2, sort_keys=True))
