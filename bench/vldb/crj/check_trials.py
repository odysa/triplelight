#!/usr/bin/env python3
"""Validate each start and digest before comparing common completed requests."""
import argparse
from collections import Counter, defaultdict
import json
from math import ceil
from pathlib import Path
from statistics import geometric_mean, median

from trials import checksum, controls, schedule, require


def percentile(ns, percent):
    return sorted(ns)[ceil(len(ns) * percent / 100) - 1] / 1e6


def check_settings(settings, recorded):
    """A legacy receipt can omit a complete generation of inactive controls."""
    expected = settings
    if recorded == expected:
        return
    for group in (("open",), ("domain",), ("bridge",), ("support", "closed")):
        require(all(controls[k] is None for controls in expected.values() for k in group),
                "missing active policy controls")
        expected = {arm: {k: v for k, v in values.items() if k not in group}
                    for arm, values in expected.items()}
        if recorded == expected:
            return
    raise ValueError("policy controls changed")


def inspect(root, *, resolve=controls):
    def read(name):
        return json.loads((root / name).read_bytes())

    m = read("manifest.json")
    require(m["format"] == "crj-trials-v1", "wrong format")
    receipt = read("complete.json")
    files = receipt["digests"]
    require({"manifest.json", "samples.jsonl"} <= files.keys(), "missing receipt")
    for name, sha in files.items():
        require(Path(name).name == name and checksum(root / name) == sha, "changed file")
    arms = list(dict.fromkeys(tag for _, tag in m["schedule"]))
    if "policy_controls" in m:
        settings = {a: resolve(a) for a in arms}
        check_settings(settings, m["policy_controls"])
        require(m["factor_policy"] == {a: c["factor"] for a, c in settings.items() if c["factor"]},
                "factor overrides changed")
    blocks = 1 + m["schedule"][-1][0]
    expected = ([(0, arm) for arm in arms] if m["diagnostics"] else list(schedule(arms, blocks)))
    require([list(e) for e in expected] == m["schedule"], "invalid mirror order")
    all_rows = defaultdict(list)
    verdicts = {}
    clock = m["mode"] + "_ns"
    totals = Counter()
    with (root / "samples.jsonl").open("rb") as records:
        for worker, (block, arm) in enumerate(expected):
            for name in m["query_sha256"]:
                for i in range(-m["warmups"], m["runs"]):
                    sample = json.loads(next(records))
                    require([sample[k] for k in ("worker", "block", "arm", "id", "repeat")] ==
                            [worker, block, arm, name, i], "missing, duplicated or reordered attempt")
                    require(("batches" in sample) == m["diagnostics"], "mixed diagnostics and timing")
                    status = sample["status"]
                    totals[status] += 1
                    if status == "ok":
                        answer = sample["typed"]
                        require(len(answer) == 2 and type(answer[0]) is int and 0 <= answer[0] <= m["max_rows"]
                                and len(bytes.fromhex(answer[1])) == 32, "invalid fingerprint")
                        require(verdicts.setdefault(name, answer) == answer, "typed answer drift")
                        require(0 < sample[clock] <= sample["wall_ns"], "invalid clock")
                    all_rows[arm].append(sample)
        require(not records.read(), "unexpected extra attempts")
    require(totals == receipt["counts"], "status count drift")
    require(not ({"mismatch", "invalid_answer"} & totals.keys()), "failed correctness")
    paired = any("resident_bytes" in row or "startup_ns" in row for rows in all_rows.values() for row in rows)
    require(paired == ("cache_pair" in m), "cache marker drift")
    return m, all_rows


def summarize(root):
    m, data = inspect(root)
    if "cache_pair" in m:
        import cache_pairs
        return cache_pairs.summarize(m, data)
    clock = m["mode"] + "_ns"
    names = list(m["query_sha256"])
    result = dict(mode=m["mode"], diagnostics=m["diagnostics"], attempts=sum(map(len, data.values())), arms={})
    good = {arm: {name for name in names if all(x["status"] == "ok" for x in rows if x["id"] == name)}
            for arm, rows in data.items()}
    common = set.intersection(*good.values())
    result["common"] = [name for name in names if name in common]
    medians = {}
    for arm, rows in data.items():
        out = result["arms"][arm] = dict(status=dict(Counter(r["status"] for r in rows)),
                                         completed=len(good[arm]), hwm_bytes=max(r.get("hwm_bytes", 0) for r in rows))
        if m["diagnostics"]:
            out["events"] = dict(sum_counters(r for sample in rows for r in sample["batches"]))
            continue
        timed = [x for x in rows if x["repeat"] >= 0 and x["id"] in common]
        if not timed:
            continue
        values = defaultdict(list)
        for x in timed:
            values[x["block"], x["id"]].append(x[clock])
        medians[arm] = {k: median(v) for k, v in values.items()}
        ns = [x[clock] for x in timed]
        out.update({f"p{p}_ms": percentile(ns, p) for p in [50, 95, 99]})
        out["serial_qps"] = len(timed) * 1e9 / sum(x["wall_ns"] for x in timed)
        out["sum_query_medians_ms"] = sum(median(v for (i,q),v in medians[arm].items() if q == name)
                                           for name in common) / 1e6
        if "main" in medians:
            out["paired_gm_by_block"] = [geometric_mean(medians["main"][b,q] / medians[arm][b,q] for q in common)
                                          for b in range(1 + m["schedule"][-1][0])]
    return result


def sum_counters(records):
    total = Counter()
    for b in records:
        if b["eligible"]:
            for k in ("rows", "pairs", "events", "edges", "rounds", "seeks", "scheduler_ns", "probe_ns", "counts"):
                total[k] += b[k]
            total["eligible"] += 1
            total["fallback"] += b["fallback"]
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    print(json.dumps(summarize(parser.parse_args().root), indent=2))
