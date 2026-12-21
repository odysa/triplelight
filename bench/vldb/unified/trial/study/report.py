"""Summarize audited starts. Positive results and the earlier pilot remain separate."""

from collections import defaultdict
import json
import math
from statistics import median
from .verify import PINS, audit, require


def latencies(events):
    ns = sorted(r["ns"] for r in events)
    logical = [r["read_bytes"] for r in events]
    return dict(
        requests=len(ns),
        sum_ns=sum(ns),
        quantiles_ns=[ns[math.ceil(p * len(ns) / 100) - 1] for p in (50, 95, 99)],
        read_bytes=None if None in logical else sum(logical),
        **{
            k: sum(r[k] for r in events)
            for k in ("buffered", "decoded", "sorted", "rows")
        },
    )


def samples(base, positive, observations):
    for arm, starts in observations.items():
        for i, obs in enumerate(starts):
            phases = obs["receipt"]["phases"]
            timed = phases[-1]
            classes = timed["header"]["size"].copy()
            payload = classes.pop("total")
            if arm == "native":
                classes["framing"] -= 96
                payload -= 96
            require(sum(classes.values()) == payload, "physical bytes")
            completed = dict(
                arm=arm,
                start=i,
                parts=classes,
                index_bytes=payload,
                total_bytes=payload + base["manifest_bytes"] + base["dictionary_bytes"],
                proof_rss=phases[-2]["max_rss_bytes"],
                query_rss=timed["max_rss_bytes"],
                query_open_ns=timed["header"]["open_ns"],
                query_process_ns=timed["wall_ns"],
                query_cpu_s=timed["user_s"] + timed["system_s"],
                overall=latencies(obs["timed"]),
            )
            if arm != "native":
                build = phases[0]
                info = build["header"]
                completed.update(
                    image=build["image"]["sha256"],
                    build_rss=build["max_rss_bytes"],
                    scratch_sample=build["temporary_peak_sampled_bytes"],
                    build_process_ns=build["wall_ns"],
                    build_cpu_s=build["user_s"] + build["system_s"],
                    phases_ns=[info[k] for k in ("load_ns", "build_ns", "persist_ns")],
                )
            per_op = defaultdict(list)
            for question, result in zip(positive, obs["timed"], strict=True):
                per_op[question["op"]].append(result)
            completed["operators"] = {
                k: latencies(group) for k, group in per_op.items()
            }
            yield completed


def nondominated(vectors):
    return sorted(
        key
        for key, row in vectors.items()
        if not any(
            other != row and all(b <= a for a, b in zip(row, other, strict=True))
            for other in vectors.values()
        )
    )


def panel(graph):
    base, mixed, positive, obs = audit(graph)
    raw = list(samples(base, positive, obs))
    names = sorted(obs)
    stats = {}
    for arm in names:
        pair = [run for run in raw if run["arm"] == arm]
        require(
            len(pair) == 2 and pair[0]["parts"] == pair[1]["parts"], "byte stability"
        )
        size = pair[0]["total_bytes"]
        stats[arm] = dict(
            total=size,
            index=pair[0]["index_bytes"],
            reduction=round(1 - size / base["native_bytes"], 6),
            bytes_per_triple=round(size / base["rows"], 6),
            kernel_ns=median(p["overall"]["sum_ns"] for p in pair),
            query_rss=max(p["query_rss"] for p in pair),
        )
        if arm != "native":
            stats[arm].update(
                construction_ns=median(sum(p["phases_ns"]) for p in pair),
                scratch_sample=max(p["scratch_sample"] for p in pair),
                build_rss=max(p["build_rss"] for p in pair),
            )
    axes = ("total", "construction_ns", "build_rss", "kernel_ns")
    vectors = {arm: [m[k] for k in axes] for arm, m in stats.items() if arm != "native"}
    by_start = [
        {
            r["arm"]: [
                r["total_bytes"],
                sum(r["phases_ns"]),
                r["build_rss"],
                r["overall"]["sum_ns"],
            ]
            for r in raw
            if r["start"] == i and r["arm"] != "native"
        }
        for i in (0, 1)
    ]
    return dict(
        graph=graph,
        base=base,
        pilot_proofs=10 * (len(mixed) + len(positive)),
        proofs=len(positive) * len(raw),
        matrix=raw,
        summaries=stats,
        local_axes=axes,
        local_frontier=nondominated(vectors),
        order_frontiers=list(map(nondominated, by_start)),
    )


if __name__ == "__main__":
    print(json.dumps({g: panel(g) for g in PINS}, sort_keys=True, indent=2))
