"""Forecast full-ID comparisons and charge arithmetic separately on packed rosters."""

from collections import Counter
from functools import lru_cache
import json

from . import role_bytes as lanes, role_hull_profile as hull
from .role_costs import require


@lru_cache(maxsize=32768)
def unit(n, m, y, d, f, v, kind):
    plain = CLIPPED.unit(n, m, y, v) if n else Counter(comparisons=f)
    work = Counter(calls=1, control=plain["comparisons"] + plain["probes"])
    work[kind] = 1
    if kind in ("long_axis", "multiple"):
        work[kind + "_tests"] = work["control"]
        for metric in ("comparisons", "probes", "exact", "skipped", "clamped", "legacy"):
            work[metric] += plain[metric]
    elif kind.startswith("edge_"):
        work["comparisons"] += 1
    elif kind.startswith("middle_"):
        work["probes"] += 1
        work["exact"] += kind == "middle_hit"
    total = work["comparisons"] + work["probes"]
    require(total <= work["control"] <= d, "more ID tests than the original")
    work["saved"] = work["control"] - total
    if kind not in ("empty", "long_axis"):
        work["filtered"] = 1
        work["lanes"] = 16
    return work


CLIPPED = hull.Meter(b"")


def row(line):
    out = Counter(n=1)
    for *args, zone, mult in lanes.outcomes(line):
        out[zone] += mult
        event = unit(*args)
        if event["filtered"]:
            out["same_tests"] += mult * int(not event["saved"])
        for key, value in event.items():
            out[key] += mult * value
    out["lower"] = int(out["saved"] > 0)
    return out


def quotes(data, family):
    traffic = json.loads(lanes.masks.calls.threshold.PACKET.read_bytes())
    for name, lines in data[family].items():
        earlier = traffic[family][name]
        history = lanes.masks.calls.threshold.decode(earlier)
        for line, control in zip(lines, earlier, strict=True):
            mode, policy, star, *_ = control.split()
            work = row(line)
            prior = history[mode, policy, int(star)]
            work["wide"] = prior["wide"]
            work["descriptor_bytes"] = 64
            if not prior["wide"]:
                for name_axis in ("source_limit", "target_limit"):
                    k = prior[name_axis]
                    if 1 <= k <= 16:
                        work["descriptors"] += 1
                        work["prepared"] += k
                        work["setup_reads"] += k + 2
            work["long_requests"] = int(work["long_axis"] > 0)
            work["clash_requests"] = int(work["multiple"] > 0)
            work["active_requests"] = int(work["filtered"] > 0)
            require(
                work["empty"] == prior["finger_empty"] and work["calls"] == prior["leaders"],
                "changed active query count",
            )
            require(
                work["filtered"] + work["long_axis"] + work["empty"] == work["calls"],
                "inconsistent filter applicability",
            )
            for view in ("Marks", "Stream") if mode == "Marks" else (mode,):
                yield name, (view, policy, int(star)), work


def report(data):
    lanes.verify(data)
    groups = {}
    for family in ("panels", "extras"):
        for _, (_, policy, _), work in quotes(data, family):
            for group in (family, family + "/" + policy):
                groups.setdefault(group, Counter()).update(work)
    old = json.loads(hull.PACKET.with_name("hull-clipped.json").read_bytes())
    for name, work in groups.items():
        earlier = old["groups"][name]
        require(
            work["control"] == earlier["comparisons"] + earlier["probes"]
            and work["calls"] == earlier["calls"],
            "different projected Clipped reference",
        )
        work["tests"] = work["comparisons"] + work["probes"]
        work["scalar_bytes"] = 8 * work["tests"]
        work["vector_payload"] = 16 * work["filtered"]
    return dict(groups=groups, inputs=lanes.digest(lanes.masks.encode(data)))


if __name__ == "__main__":
    print(json.dumps(report(lanes.payload()), sort_keys=True, indent=2))
