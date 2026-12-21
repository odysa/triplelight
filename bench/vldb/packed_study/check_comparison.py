#!/usr/bin/env python3
"""Reject incomplete integrated campaigns and reproduce paired quantiles from raw calls."""
from collections import defaultdict
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from statistics import median
import sys
from uuid import UUID

# The shared benchmark scripts put wdbench first to import their helpers.
# Restore the caller's path so discovering this suite still finds its own report.
_search_path = sys.path.copy()
try:
    from catalog import catalog
    from plan import FRAME_WINDOWS, ITEMS, LIMITS, PANELS, POLICIES, SOURCE, STORES, TRIPLES, sessions
    import layout_trials as layout
    import packed_carry
    import packed_fetch
    import packed_search
    from packed_dispatch import events
    from verify_frames import BLOCK, windows
finally:
    sys.path[:] = _search_path


def require(valid, message):
    if not valid:
        raise ValueError(message)


def digest(value):
    return bool(re.fullmatch("[0-9a-f]{64}", value))


def check_inputs(manifest, extra=None):
    UUID(manifest["boot"])
    require(manifest["kernel"] and manifest["host"], "missing environment")
    require(manifest["stats"] is False and manifest["rayon_threads"] == 4, "different reader settings")
    require(manifest["limits"] == LIMITS, "different limits")
    binaries = manifest["binaries"]
    commits = manifest["commits"]
    require(set(commits) == set(binaries) == {"main", "candidate"}
            and len(set(commits.values())) == 2
            and all(re.fullmatch("[0-9a-f]{40}", sha) for sha in commits.values()), "bad source identity")
    for group in binaries.values():
        require(set(group) == set(layout.EXECUTABLES) and all(map(digest, group.values())),
                "bad binary identity")
    require(all(binaries["main"][name] != binaries["candidate"][name] for name in layout.EXECUTABLES),
            "identical executables")
    source, total, texts, answers = catalog(ITEMS, True, extra)
    require(source == manifest["source_sha256"] == SOURCE and total == manifest["triples"] == TRIPLES,
            "wrong input")
    hashes = {name: sha256(" ".join(text.splitlines()).encode()).hexdigest() for name, text in texts.items()}
    require(hashes == manifest["query_sha256"], "wrong query text")
    return answers


def check_setup(manifest):
    require(manifest["version"] == 1 and manifest["frame_windows"] == FRAME_WINDOWS, "wrong study")
    require(manifest["builds"] == list(STORES + STORES[::-1]), "different deployment order")
    require(manifest["policies"] == {k: list(v) for k, v in POLICIES.items()}, "different ablation policies")
    return check_inputs(manifest)


def check_builds(rows, schedule):
    builds = defaultdict(list)
    ledger, identities = {}, {}
    for ordinal, arm in enumerate(schedule):
        row = next(rows)
        require(row["kind"] == "build" and row["ordinal"] == ordinal
                and row["arm"] == row["label"] == row["verify"]["label"] == arm, "wrong build order")
        files = row["files"]
        require(set(files) == set(layout.FILES) and all(digest(f["sha256"]) and f["bytes"] > 0
                                                       for f in files.values()), "incomplete inventory")
        layout.parity(ledger, arm, files)
        require(set(row["identities"]) == set(layout.FILES[2:])
                and all(map(digest, row["identities"].values()))
                and identities.setdefault(arm, row["identities"]) == row["identities"], "bad index identity")
        require(row["formats"] == layout.formats(arm), "wrong layout")
        require(sum(v["bytes"] for v in files.values()) == row["store_bytes"]
                and row["bytes_per_triple"] == row["store_bytes"] / TRIPLES, "incorrect bytes")
        require(row["sample_period_ms"] == LIMITS["interval"] and row["samples"] > 0
                and 0 <= row["peak_temporary_bytes"] <= row["peak_allocated_bytes"], "bad scratch sampling")
        for phase in (row, row["verify"]):
            require(phase["wall_s"] > 0 and phase["peak_rss_bytes"] > 0, "missing build measurement")
        require(row["triples_per_s"] == TRIPLES / row["wall_s"], "wrong ingestion rate")
        builds[arm].append(row)

    summary = {
        arm: dict(bytes=pair[0]["store_bytes"], bytes_per_triple=pair[0]["bytes_per_triple"],
                  median_triples_per_s=median(r["triples_per_s"] for r in pair),
                  max_rss_bytes=max(r["peak_rss_bytes"] for r in pair),
                  max_sampled_scratch_bytes=max(r["peak_temporary_bytes"] for r in pair))
        for arm, pair in builds.items()
    }
    return summary, identities


def check_frames(frames, identities):
    require(set(frames) == set(STORES[1:]), "incomplete frame checks")
    checked = [i for window in windows(math.ceil(TRIPLES / BLOCK), None, FRAME_WINDOWS, 2, 44) for i in window]
    total = sum(min(BLOCK, TRIPLES - BLOCK * i) for i in checked)
    hashes = {}
    for arm, results in frames.items():
        for order, row in zip(layout.FILES[2:], results, strict=True):
            require(row["order"] == order and row["rows"] == TRIPLES and row["checked_rows"] == total
                    and row["checked_blocks"] == len(checked) and row["full"] is False, "wrong coverage")
            pair = ("main", arm)
            require(row["formats"] == [layout.formats(name)[order] for name in pair]
                    and row["identities"] == [identities[name][order] for name in pair], "wrong sampled files")
            value = row["checked_sha256"]
            require(digest(value) and hashes.setdefault(order, value) == value, "sampled answers changed")


def timings(mode, rows):
    """Nearest rank over calls. ID time excludes serialization, wall time includes it."""
    key = "ids_ns" if mode == "ids" else "wall_ns"
    elapsed = sorted(row[key] for row in rows)
    wall = sum(row["wall_ns"] for row in rows)
    ranks = {f"p{q}_ns": elapsed[math.ceil(q * len(rows) / 100) - 1] for q in (50, 95, 99)}
    result = dict(calls=len(rows), **ranks,
                  clock_qps=len(rows) * 1e9 / sum(elapsed), wall_qps=len(rows) * 1e9 / wall)
    if all("hwm_bytes" in row for row in rows):
        result.update(max_hwm_bytes=max(row["hwm_bytes"] for row in rows),
                      sum_read_bytes=sum(row["incremental_read_bytes"] for row in rows))
    return result


def check_calls(rows, answers, *, schedule=sessions, panels=PANELS, evict=True, controls=None):
    buckets = defaultdict(list)
    medians = defaultdict(list)
    for ordinal, tag in enumerate(schedule()):
        mode = tag["mode"]
        expected = answers[tag["query"]]
        startup, resident, read = None, None, 0
        for repeat in range(LIMITS["runs"] + 1):
            row = next(rows)
            require(row["kind"] == "query" and row["ordinal"] == ordinal and row["repeat"] == repeat
                    and all(row[k] == v for k, v in tag.items()), "incorrect process schedule")
            require(row["status"] == "ok" and row["start"] == 1 and row["typed"] == expected
                    and row["bytes"] > 0, "failure or answer mismatch")
            key = "ids_ns" if mode == "ids" else "wall_ns"
            require(0 < row[key] <= row["wall_ns"] and row["startup_ns"] > 0, "missing clocks")
            if evict:
                require(row["hwm_bytes"] > 0 and row["read_bytes"] >= read
                        and row["resident_bytes"] >= 0, "missing resources")
            else:
                require(row["resident_bytes"] is None, "residency on uncontrolled worker")
            if mode == "ids":
                require(row["id_rows"] == expected[0], "ID cardinality mismatch")
            if not repeat:
                startup, resident = row["startup_ns"], row["resident_bytes"]
            require((startup, resident) == (row["startup_ns"], row["resident_bytes"]), "worker changed")
            first = ("first_residual" if resident else "cold") if evict else "uncontrolled"
            phase = "warm" if repeat else first
            buckets[tag["panel"], mode, tag["arm"], phase].append(
                dict(row, incremental_read_bytes=row.get("read_bytes", 0) - read))
            read = row.get("read_bytes", 0)
            medians[tag["panel"], mode, phase, tag["arm"], tag["query"], tag["turn"]].append(row[key])
    by_arm = {"/".join(k): timings(k[1], v) for k, v in sorted(buckets.items())}
    pairs = {}
    for (panel, mode, arm, phase), _ in sorted(buckets.items()):
        names, arms = panels[panel]
        baselines = controls(arms, arm) if controls else dict.fromkeys(arms[:2] if arms[0] == "main" else arms[:1])
        for control in baselines:
            if arm == control:
                continue
            deltas = {}
            for query in names:
                groups = [[medians[panel, mode, phase, method, query, turn] for turn in range(2)]
                          for method in (control, arm)]
                if all(all(group) for group in groups):
                    baseline, tested = (median(map(median, group)) for group in groups)
                    deltas[query] = tested / baseline
            pairs["/".join((panel, mode, phase, control, arm))] = deltas
    return dict(timings=by_arm, paired_time_ratios=pairs)


def check_trace(rows):
    traces, counts = {}, {}
    order = dict.fromkeys((tag["arm"], tag["query"]) for tag in sessions() if POLICIES[tag["arm"]][1])
    for arm, query in order:
        row = next(rows)
        require(row["kind"] == "trace" and row["arm"] == arm and row["query"] == query,
                "missing or reordered diagnostic")
        traces[arm, query] = row["events"]
        counters = events("\n".join(row["events"]).encode())
        counts[arm, query] = counters
        if POLICIES[arm][0] in ("adaptive", "combined"):
            require(not counters["frames.direct"], "V6 used a V5-only projection")

    def compare(methods, audit):
        case = audit([{q: ("ok", counts[method, q]) for q in PANELS["seek"][0]} for method in methods])
        require(not case["incomplete"] and not case["changed_dispatch"], "different logical search")
        return case["by_query"]

    carried = {}
    for query in PANELS["seek"][0]:
        kind = ("filter", "fence") if query.startswith(("13-", "20-")) else ("multi", "feedback")
        carried[query] = packed_carry.reconcile(traces["fence", query], traces["carry", query], *kind)
    return dict(events={"/".join(key): value for key, value in counts.items()}, carry=carried,
                search=compare(("carry", "resume", "gallop"), packed_search.analyze),
                fetch=compare(("gallop", "exact", "twice", "quad"), packed_fetch.analyze))


def summarize(manifest, frames, samples):
    answers = check_setup(manifest)
    rows = iter(samples)
    try:
        builds, identities = check_builds(rows, manifest["builds"])
        check_frames(frames, identities)
        calls = check_calls(rows, answers)
        trace = check_trace(rows)
    except StopIteration as exc:
        raise ValueError("truncated run") from exc
    require(next(rows, None) is None, "extra records")
    return dict(commits=manifest["commits"], builds=builds, **calls, diagnostics=trace)


def artifacts(root, names):
    complete = json.loads((root / "complete.json").read_bytes())
    require(set(complete) == set(names), "missing artifacts")
    data = {}
    for name, checksum in complete.items():
        path = root / name
        content = path.read_bytes() if path.is_file() else gzip.decompress((root / (name + ".gz")).read_bytes())
        require(sha256(content).hexdigest() == checksum, "artifact checksum mismatch")
        data[name] = content
    return data


def verify(root):
    data = artifacts(root, ("setup.json", "samples.jsonl", "frames.json"))
    return summarize(json.loads(data["setup.json"]), json.loads(data["frames.json"]),
                     map(json.loads, data["samples.jsonl"].splitlines()))


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1])), indent=2, sort_keys=True))
