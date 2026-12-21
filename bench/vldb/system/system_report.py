"""Verified single-boot distributions. Keep query clocks and failures separate."""
import argparse
from collections import Counter, defaultdict
import json
from math import ceil, exp, fsum, log
from statistics import median

from audit import audit
from observation import require


def quantiles(values):
    """Nearest rank with the number of successful requests in the denominator."""
    if not values:
        return None
    seq = sorted(values)
    return {f"p{p}": seq[ceil(len(seq) * p / 100) - 1] for p in (50, 95, 99)}


def geomean(values):
    return exp(fsum(log(x) for x in values) / len(values)) if values else None


def completion(rows):
    counts = Counter(row["status"] for row in rows)
    return dict(assigned=len(rows), statuses=dict(counts), fraction=counts["ok"] / len(rows) if rows else None)


def usage(sample, start=None):
    """The RSS high water is cumulative over the worker lifetime."""
    if not sample:
        return None
    start = start or {}
    delta = {k: sample[k] - start.get(k, 0) for k in
             ("read_bytes", "write_bytes", "minor", "major", "user_ticks", "system_ticks")}
    require(min(delta.values()) >= 0, "process counter reversal")
    delta["cpu_s"] = (delta["user_ticks"] + delta["system_ticks"]) / sample["ticks_per_s"]
    return dict(delta, process_hwm_bytes=sample["hwm_bytes"])


def build_summary(results):
    by_layout = defaultdict(list)
    for item in results:
        launch = item["launch"]
        if launch["kind"] == "build":
            end = item["receipt"]
            row = dict(half=launch["half"], status=end["status"])
            if "build" in end:
                obs = end["build"]
                for field in ("store_bytes", "bytes_per_triple", "triples_per_s", "wall_s", "cpu_s",
                              "peak_rss_bytes", "peak_allocated_bytes", "peak_temporary_bytes",
                              "read_bytes", "write_bytes", "input_blocks", "output_blocks"):
                    if field in obs:
                        row[field] = obs[field]
                row["dictionary_bytes"] = obs["files"]["dictionary.unified"]["bytes"]
                row["index_bytes"] = sum(obs["files"][x]["bytes"] for x in ("spo", "pso", "osp", "pos"))
                row["temp_per_store"] = obs["peak_temporary_bytes"] / obs["store_bytes"]
                row["formats"] = obs["formats"]
            by_layout[launch["layout"]].append(row)
    return dict(by_layout)


def distributions(results, smoke):
    groups = defaultdict(list)
    starts = []
    for item in results:
        launch, end = item["launch"], item["receipt"]
        if launch["kind"] not in ("latency", "throughput"):
            continue
        mode = launch["mode"]
        half = launch["half"]
        start = {k: launch[k] for k in ("kind", "layout", "policy", "mode", "half")}
        start.update(index=item["index"], status=end["status"], startup_ns=end.get("startup_ns"),
                     process=usage(end.get("final")), after_open=end.get("after_open"))
        if launch["kind"] == "throughput":
            prime = end.get("priming", [])
            success = sum(x["status"] == "ok" for x in item["requests"])
            valid = end["status"] == "complete" and all(r["status"] == "ok" for r in prime)
            valid = valid and len(prime) == len(item["requests"]) and not smoke
            start.update(clients=launch["clients"], priming=completion(prime),
                         success_qps=1e9 * success / end["makespan_ns"] if valid else None,
                         timed_work=usage(end.get("final"), end.get("primed")) if valid else None)
        starts.append(start)
        for request in item["requests"]:
            key = (launch["kind"], launch["layout"], launch["policy"], mode,
                   launch.get("clients"), request["cache"], request["query"])
            groups[key].append((half, request, start))
    samples = []
    for key, records in groups.items():
        kind, layout, policy, mode, clients, cache, query = key
        clock = mode + "_ns"
        passed = [row[clock] for _, row, _ in records if row["status"] == "ok"]
        summary = completion([r for _, r, _ in records])
        paired = not smoke and len(records) == len(passed) and all(
            s["status"] == "complete" and (kind != "throughput" or s["success_qps"] is not None)
            for _, _, s in records)
        by_half = [[row[clock] for h, row, _ in records if h == half and row["status"] == "ok"]
                   for half in (0, 1)]
        comparable = paired and all(by_half)
        samples.append(dict(kind=kind, layout=layout, policy=policy, mode=mode, clients=clients,
                            cache=cache, query=query, **summary,
                            clock=clock, successful_ns=quantiles(passed) if not smoke else None,
                            paired_medians_ns=list(map(median, by_half)) if comparable else None))
    return starts, samples


def contrasts(samples):
    """Both halves must pass on both arms. Each query receives equal weight."""
    refs = {(r["mode"], r["cache"], r["query"]): r for r in samples
            if r["kind"] == "latency" and r["layout"] == "main" and r["policy"] == "default"}
    groups = defaultdict(list)
    for r in samples:
        if r["kind"] != "latency" or r["layout"] == "main":
            continue
        mode, cache, query = (r[k] for k in ("mode", "cache", "query"))
        key = (r["layout"], r["policy"], mode, cache)
        ref = refs.get((mode, cache, query))
        a, b = (x and x["paired_medians_ns"] for x in (ref, r))
        g = geomean([base / arm for base, arm in zip(a, b, strict=True)]) if a and b else None
        groups[key].append(dict(query=query, has_control=ref is not None, speedup=g))
    for (layout, policy, mode, cache), paired in groups.items():
        values = [p["speedup"] for p in paired if p["speedup"] is not None]
        yield dict(layout=layout, policy=policy, mode=mode, cache=cache,
                   assigned_queries=len(paired), comparable_queries=len(values),
                   common_geomean=geomean(values),
                   all_assigned_geomean=geomean(values) if len(values) == len(paired) else None,
                   per_query=paired)


def probes(results):
    for item in results:
        launch = item["launch"]
        if launch["kind"] != "probe":
            continue
        for row in item["requests"]:
            base = dict(launch=item["index"], layout=launch["layout"], policy=launch["policy"],
                        query=row["query"], status=row["status"])
            if row["status"] == "ok":
                trace = row["evidence"]
                paths = trace["paths"]
                memory = trace["memory"]
                base.update(packed=trace["packed"], packed_inputs=trace["packed_inputs"],
                            weighted=trace["rectangle"], strategy=trace["strategy"],
                            contacts=[{k: v for k, v in path.items() if k.startswith("contact")}
                                      for path in paths if "contact" in path],
                            reservations={k: memory[k] for k in
                                          ("peak_reserved_bytes", "materialized_rows", "flat_rows",
                                           "materialized_bytes", "refusals", "peak_spill_bytes")},
                            traversal={k: sum(p.get(k, 0) for p in paths) for k in
                                       ("pairs", "events", "edges", "seeks", "pruned_edges",
                                        "gap_hits", "walk_hits", "scheduler_ns", "project_gap",
                                        "project_shared", "project_fallback")}, factors=trace["factors"])
            yield base


def report(record):
    spec = record["contract"]["spec"]
    smoke = spec["settings"]["smoke"]
    results = record["results"]
    launches, samples = distributions(results, smoke)
    all_calls = [r for item in results for r in item["requests"]]
    priming = [r for item in results for r in item["receipt"].get("priming", [])]
    return dict(format="system-report-v1", smoke=smoke, boot=record["boot"],
                fingerprint=record["contract"]["fingerprint"],
                revisions={role: spec[role]["revision"] for role in ("main", "candidate")},
                workload={k: record["workload"][k] for k in ("family", "split", "size", "triples")},
                workers=completion([i["receipt"] for i in results])["statuses"],
                requests=completion(all_calls), priming=completion(priming),
                builds=build_summary(results), launches=launches, samples=samples,
                latency=list(contrasts(samples)), diagnostics=list(probes(results)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result")
    args = parser.parse_args()
    print(json.dumps(report(audit(args.result)), sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
