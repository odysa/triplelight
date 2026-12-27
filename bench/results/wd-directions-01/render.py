#!/usr/bin/env python3
"""Render within-interface contrasts for one independently pinned direction replay."""
from collections import Counter
from pathlib import Path
import argparse
import gzip
import hashlib
import json

ROOT = Path(__file__).resolve().parent
LOCK = "799976c7848178173d8e31ad53779499723186735d036c7e604e8ccb90923008"
LINK = "730c1012ec95ecb3a4f117541adb7ccfd6026f48e2987504a3c28ca1553f9575"
MODES = (("ids", "Embedded Rust"), ("http", "HTTP server"))
ARMS = ("baseline", "forward", "reverse", "heuristic", "independent", "paired", "meeting")
# This list was selected post hoc in the earlier W1 experiment.
FOUR = frozenset(f"c2rpqs/{case}" for case in (125, 129, 132, 133))
STATUS = {"memory_limit", "no_reference", "oversized_bytes", "oversized_rows",
          "timeout", "unsupported_bnode", "verified_match"}


def check(holds, msg):
    if not holds:
        raise ValueError(msg)


def load():
    """Read the published reports. Run replay.py and index_link.py to rebuild them."""
    root = ROOT / "evidence"
    lock = (root / "lock.json").read_bytes()
    check(hashlib.sha256(lock).hexdigest() == LOCK, "report lock")
    check(hashlib.sha256((ROOT / "link.json").read_bytes()).hexdigest() == LINK, "collector link")
    files = json.loads(lock)["reports"]
    for key in ("summary", "cases"):
        raw = (root / (key + ".json.gz")).read_bytes()
        check(hashlib.sha256(raw).hexdigest() == files[key]["archive_sha256"], key)
        clear = gzip.decompress(raw)
        check(hashlib.sha256(clear).hexdigest() == files[key]["content_sha256"], key)
        yield json.loads(clear)


def distribution(values):
    tree = sorted(values)
    check(tree and all(type(x) is int and x > 0 for x in tree), "invalid native clock")
    return dict(n=len(tree), total=sum(tree), **{
        f"p{p}": tree[(p * len(tree) - 1) // 100] for p in (50, 95, 99)
    })


def contrast(base, trial, eligible):
    check(base.keys() == trial.keys() and FOUR <= eligible <= trial.keys(), "different cohort")
    delta = {k: trial[k] - base[k] for k in sorted(trial)}
    large = [k for k in delta if 2 * trial[k] > 3 * base[k]]
    return dict(
        four_ns=sum(delta[k] for k in FOUR),
        rest_ns=sum(delta[k] for k in delta if k not in FOUR),
        eligible_ns=sum(delta[k] for k in eligible),
        total_ns=sum(delta.values()),
        regressions=large,
    )


def derive(summary, cases):
    order = summary["order"]
    check(order == cases["order"] and sorted(order) == sorted(
        f"{arm}-{mode}" for mode, _ in MODES for arm in ARMS
    ), "different schedule")
    rows = cases["rows"]
    n = len(rows)
    check(n == 2658 and summary["attempted"] == summary["scheduled"] == n * len(order)
          and not summary["problems"], "unreviewed changes")
    primary = {}
    population = {}
    for i, name in enumerate(order):
        counts = Counter(r["outcome"][i] for r in rows.values())
        check(set(counts) == STATUS and counts == summary["runs"][name]["all"]["outcomes"], name)
        primary[name] = {k for k, r in rows.items() if r["outcome"][i] == "verified_match"}
        population[name] = counts
    common = set.intersection(*primary.values())
    check(len(common) == 1236 and all(p == common for p in primary.values()), "primary selection")
    eligible = set(summary["historical_observer"]["eligible"])
    check(len(eligible) == 10 and len(eligible & common) == 9, "observer exposure")
    check(len(set(summary["supplemental"]["common_agreement"])) == 16, "secondary answers")
    result = {}
    for mode, _ in MODES:
        for arm in ARMS:
            name = f"{arm}-{mode}"
            idx = order.index(name)
            times = {k: rows[k]["native_ns"][idx] for k in common}
            clock = distribution(times.values())
            ref = summary["common"]["both"]["verified_clocks"][name]["native"]
            check(clock == ref["clock_ns"], "native distribution")
            if arm == "baseline":
                base = times
            diff = contrast(base, times, eligible & common)
            check(diff["total_ns"] == diff["four_ns"] + diff["rest_ns"], "decomposition")
            rec = summary["runs"][name]
            window = summary["residency"][name]
            mem = rec["memory"]
            check(window["before_pages"] == 0 and mem["lifetime"]["oom_kill"]["total"] == 0, "limits")
            check(window["interval_ns"] > 0, "duration")
            result[name] = dict(
                outcomes=population[name], native_ns=clock, contrast=diff,
                interval_ns=window["interval_ns"], segments=mem["segments"],
                peak_bytes=mem["max_worker_peak_bytes"],
            )
    return result



def metrics(results):
    yield "# Latency, completion and memory"
    yield ""
    yield "Each sweep attempted all 2,658 cases. The same 1,236 primary matches supply all latency columns."
    yield "Each duration is in seconds. Each tail is a nearest-rank percentile in milliseconds."
    yield "The rates divide all attempts, completed bodies or primary matches by the full sweep window."
    yield "Peak is the largest worker cgroup lifetime high-water mark in GiB, including file pages."
    yield "Workers is the number of worker segments. Zero OOM kills were recorded."
    yield ""
    for mode, label in MODES:
        yield f"## {label}"
        yield ""
        yield "| Policy | p50 | p95 | p99 | Sum | Window | Attempts/s | Completed/s | Verified/s | Peak | Workers |"
        yield "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"
        for arm in ARMS:
            record = results[f"{arm}-{mode}"]
            ns = record["native_ns"]
            ok = ns["n"]
            done = ok + record["outcomes"]["no_reference"]
            window = record["interval_ns"] / 1e9
            times = [ns[k] / 1e6 for k in ("p50", "p95", "p99")]
            times += [ns["total"] / 1e9, window]
            rates = [n / window for n in (sum(record["outcomes"].values()), done, ok)]
            numbers = [f"{x:.3f}" for x in times] + [f"{x:.4f}" for x in rates]
            numbers += [f"{record['peak_bytes'] / 2**30:.2f}", str(record["segments"])]
            yield "| " + " | ".join([arm, *numbers]) + " |"
        yield ""

        yield "### Changes from baseline in seconds"
        yield ""
        yield "| Policy | Earlier four | Other 1,232 | All 1,236 | Eligible nine | Other 1,227 | Over 1.5× |"
        yield "|---|---:|---:|---:|---:|---:|---:|"
        for arm in ARMS[1:]:
            data = results[f"{arm}-{mode}"]["contrast"]
            delta = [data[f"{k}_ns"] for k in ("four", "rest", "total", "eligible")]
            delta.append(data["total_ns"] - data["eligible_ns"])
            row = [arm, *(f"{x/1e9:+.3f}" for x in delta), str(len(data["regressions"]))]
            yield "| " + " | ".join(row) + " |"
        yield ""
    yield "The two splits overlap. Each sums to the all-query difference before rounding."
    yield "The earlier four are a subset of the nine historical candidates with matching answers."
    yield "Over 1.5× counts strict individual regressions among all 1,236 primary matches."
    yield "The [individual IDs](contrast.json) and [complete outcome counts](tables.md) accompany each policy."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="create the output files next to this script")
    args = parser.parse_args()
    import sys
    sys.path.insert(0, str(ROOT))
    from figure import draw

    result = derive(*load())
    outputs = {
        "contrast.json": json.dumps(result, indent=2, sort_keys=True) + "\n",
        "metrics.md": "\n".join(metrics(result)) + "\n",
        "contrast.svg": draw(result, MODES, ARMS),
    }
    for name, text in outputs.items():
        path = ROOT / name
        if args.write:
            with path.open("x", encoding="utf8") as out:
                out.write(text)
        check(path.read_bytes() == text.encode(), name)
    print("Reproduced differences, threshold losses and diagram for 14 sweeps.")


if __name__ == "__main__":
    main()
