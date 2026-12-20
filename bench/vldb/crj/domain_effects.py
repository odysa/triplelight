"""Validate endpoint masks and quantify the cost of replacing repeated probes."""
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from bridge_effects import cases
from producer_effects import compare
from trials import require


def pair(rows, pilot):
    result = {}
    for a, b in zip(rows["domain-scalar"], rows["domain-bits"]):
        require(a["id"] == b["id"] and a["status"] == b["status"] == "ok", "unpaired domain cases")
        name = a["id"]
        scalar, mask = a["domain_stats"], b["domain_stats"]
        require(len(scalar) == len(mask) == 1, "missing or repeated producer")
        scalar, mask = scalar[0], mask[0]
        require(scalar["strategy"] == "scalar" and mask["strategy"] == "bits", "wrong arm")
        require(all(scalar[k] == mask[k] for k in scalar if k not in ("strategy", "pivots")), "producer drift")
        if not scalar["complete"]:
            require(name.startswith("overflow-") and not scalar["pivots"], "unexpected producer failure")
            for x in (a, b):
                require([(v["reason"], v["fallback"]) for v in x["batches"]] ==
                        [("producer", not pilot), ("eligible", False)], "missing exact fallback")
            result[name] = {"fallback": True}
            continue
        require(len(a["batches"]) == len(b["batches"]) == 1, "unexpected replay")
        x, y = a["batches"][0], b["batches"][0]
        require(all(x[k] == y[k] for k in ("rows", "pairs", "events", "edges", "rounds", "seeks")),
                "different demand or physical work")
        require(not x["fallback"] and not y["fallback"] and scalar["pivots"] == x["rows"]
                and mask["pivots"] == x["pairs"], "wrong number of calls")
        result[name] = {"fallback": False, "scalar": scalar["pivots"], "bits": mask["pivots"],
                        "rows": mask["emitted"], "events": x["events"], "reserved": mask["reserved"]}
    return result


def report(root, work, pilot):
    summary = json.loads((root / "summary.json").read_bytes())
    output = {}
    for suite in ("small", "large", "pressure"):
        data = {}
        for mode in ("ids", "http"):
            rows = cases(root, work, suite, mode)
            metrics = pair(rows, pilot)
            require(data.setdefault("diagnostic", metrics) == metrics, "different interface work")
            stats = summary[f"{suite}-{mode}-timed"]
            values = stats["query_ms_or_status"]
            pairs = [("domain-scalar", "domain-bits")]
            if suite != "pressure":
                pairs.extend([("main", "domain-bits"), ("meeting", "meeting_filter"),
                              ("meeting_filter", "domain-scalar"), ("meeting_filter", "domain-bits")])
            data[mode] = dict(diagnostic={a: dict(Counter(x["status"] for x in group))
                                          for a, group in rows.items()},
                              timed={a + "/" + b: compare(values, a, b) for a, b in pairs})
        completed = [v for v in data["diagnostic"].values() if not v["fallback"]]
        data["totals"] = {k: sum(x[k] for x in completed) for k in ("scalar", "bits", "rows", "events")}
        output[suite] = data
    return output


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(report(Path(sys.argv[1]), Path(tmp), sys.argv[2:] == ["--pilot"]), indent=2))
