"""Produce the same-boot tables from the complete matrix and a fresh independent replay."""
import argparse
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "bench/results/crj-corpus"
SOURCES = {"jena": (1065, 8201720), "earlier_hdt_only": (8, 22073),
           "supplement": (138, 656254), "challenge_464": (0, 0)}


def require(condition, why):
    if not condition:
        raise ValueError(why)


def checked(summary, replay):
    """Bind the independent scoring pass to exactly these 15 packs, allowing other campaigns."""
    require(replay["format"] == "wdbench-full-rescore-v1", "reference schema")
    cases = set()
    runs = summary["full"]
    require(len(runs) == 15 and not summary["pending"] and not any(summary["conflicts"].values()),
            "incomplete or discrepant matrix")
    end = 0
    for name, record in sorted(runs.items(), key=lambda x: x[1]["utc_seconds"]["started"]):
        _, release, mode, policy = name.split("-")
        packet = json.loads(gzip.decompress((ROOT / (name + ".json.gz")).read_bytes()))
        times, cohort = record["utc_seconds"], record["all"]
        require(end <= times["started"] and times["complete"] - times["started"] == record["elapsed_s"],
                f"overlapping run or duration drift in {name}")
        end = times["complete"]
        score = replay["logs"][name]
        pin = score["run"]
        require(pin["archive_sha256"] == packet["archive_sha256"] and pin["boot_sha256"] == summary["boot_sha256"]
                and pin["binary_sha256"] == summary["builds"][release]["workers"][mode]
                and pin["settings"] == record["controls"] and pin["policy"] == policy
                and pin["mode"] == mode and pin["revision"] == summary["builds"][release]["source"],
                f"unbound run {name}")
        require(score["attempts"] == cohort["selected"] == 2658
                and score["incomplete"] == {k: v for k, v in cohort["statuses"].items() if k != "ok"}
                and not score["mismatches"] and not score["no_reference"] and not score["count_only"]["disagree"],
                f"unverified answer or status in {name}")
        typed = score["typed"]
        require(score["matched"] == typed and typed["queries"] == cohort["complete"] == 1211
                and typed["rows"] == cohort["rows"] == 8880047 and cohort["empty"] == 110
                and typed["clock_ns"] == {k: cohort["typed_clock"][k + "_ns"] for k in ("p50", "p95", "p99")}
                and {k: (v["queries"], v["rows"]) for k, v in score["matched_by_source"].items()} == SOURCES,
                f"typed population or clocks changed in {name}")
        cases.add(typed["cases_sha256"])
        clocks = {k: ns for k, (_, ns) in packet["clocks"][mode].items() if ns is not None}
        require(len(clocks) == typed["queries"], "typed clock coverage")
        yield name, clocks, (mode, policy, record)
    require(len(cases) == 1, "drift in typed case IDs")


def table(header, rows):
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * 2 + "---:|" * (len(header) - 2))
    for row in rows:
        require(len(row) == len(header), "table width")
        print("| " + " | ".join(map(str, row)) + " |")


def time_row(mode, policy, run):
    clock = run["all"]["typed_clock"]
    start = datetime.fromtimestamp(run["utc_seconds"]["started"], timezone.utc)
    group = run["subsets"]["active"]["typed_clock"]
    return [mode, policy, start.strftime("%m-%d %H:%M:%S"),
            *(f'{clock["p" + p + "_ns"] / 1e6:.3f}' for p in ("50", "95", "99")),
            f'{group["sum_ns"] / 1e9:.3f}', run["elapsed_s"], f'{run["submitted_per_s"]:.4f}',
            f'{run["typed_per_s"]:.4f}', f'{run["resources"]["peak_bytes"] / 2**30:.3f}']


def attempt_row(mode, policy, run):
    wall = run["all"]["attempt_wall"]
    return [mode, policy, *(f'{wall["p" + p + "_ns"] / 1e6:.3f}' for p in ("50", "95", "99")),
            f'{wall["sum_ns"] / 1e9:.3f}', run["resources"]["max_events"], run["resources"]["read_bytes"]]


def status_row(mode, policy, run):
    status, resources = run["all"]["statuses"], run["resources"]
    return [mode, policy, *(status.get(k, 0) for k in ("ok", "memory_limit", "oversized_rows", "oversized_bytes",
                                                       "unsupported_bnode", "timeout")),
            resources["restarts"], resources["oom_kill"]]


def pair_rows(summary, attribution, clocks):
    require(attribution["packs_sha256"] == summary["packs_sha256"]
            and attribution["active"] == summary["observation"]["active"], "cohort provenance")
    for mode, pairs in attribution["estimates"].items():
        for pair in pairs:
            left, right = pair["control"], pair["treatment"]
            active, typed, attempts = pair["selected"], pair["typed"], pair["attempts"]
            old = active["left_typed_clock"]["sum_ns"]
            new = active["right_typed_clock"]["sum_ns"]
            x, y = clocks[left], clocks[right]
            require(x.keys() == y.keys(), "mismatched typed clocks")
            losses = sum(y[k] > ns for k, ns in x.items())
            if left.endswith("-base"):
                require(losses == summary["pairs"][right]["all"]["slower"], "wrong full loss count")
            selected = x.keys() & set(attribution["active"])
            require(len(selected) == 9 and sum(y[k] > x[k] for k in selected) == active["slower"]
                    and sum(y[k] < x[k] for k in selected) == active["faster"], "wrong active gain or loss count")
            yield [mode, f'{left.split("-")[-1]} → {right.split("-")[-1]}', f"{old / new:.3f}",
                   active["faster"], active["slower"], losses,
                   f'{typed["all_active_complete_floor_ns"]["p99_ns"] / 1e6:.3f}', typed["min_changed"],
                   f'{typed["min_displacement_ns"] / 1e6:.3f}', attempts["min_changed"],
                   f'{attempts["min_displacement_ns"] / 1e6:.3f}']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path)
    args = parser.parse_args()
    summary = json.loads((ROOT / "summary.json").read_bytes())
    attribution = json.loads((ROOT / "attribution.json").read_bytes())
    runs = list(checked(summary, json.loads(args.replay.read_bytes())))
    ordered = [item for _, _, item in runs]
    clocks = {tag: values for tag, values, _ in runs}
    print("# Full WDBench matrix\n")
    print("See the [analysis and replay commands](../crj-corpus-matrix.md). "
          "These runs share a boot. Each row covers 2,658 queries in the same order. "
          "The observer is instrumented.\n")
    print("## Typed latency and restart-inclusive job rates\n")
    print("Nearest ranks in ms over the same 1,211 completed bags. Active seconds sum the nine completed "
          "observer cases. Peak GiB is the largest worker cgroup high-water mark including file cache.\n")
    table(["Mode", "Policy", "Start UTC", "p50", "p95", "p99", "Active s", "Job s", "Attempts/s", "Typed/s",
           "Peak GiB"], (time_row(*row) for row in ordered))
    print("\n## Attempt clocks including failures\n")
    print("Nearest ranks in ms for all 2,658 request-level wall clocks. The sum excludes time outside those clocks. "
          "Worker cgroup counters describe the run. Max events count memory pressure at the limit.\n")
    table(["Mode", "Policy", "p50", "p95", "p99", "Request s", "Max events", "Bytes read"],
          (attempt_row(*row) for row in ordered))
    print("\n## Outcomes on all attempts\n")
    table(["Mode", "Policy", "Typed", "Memory", "Rows", "Bytes", "Blank", "Timeout", "Restarts", "OOM kills"],
          (status_row(*row) for row in ordered))
    print("\n## Active clocks and sharp lower bounds on changes outside the cohort\n")
    print("Ratio divides the left active total by the right. Wins and losses refer to the right arm. "
          "The full loss count covers all 1,211 pairs. The floor permits "
          "all ten active queries to return instantly. Both displacement columns are in ms.\n")
    table(["Mode", "Left → right", "Ratio", "Wins", "Losses", "All losses", "p99 floor", "Typed changes",
           "Typed L1", "Attempt changes", "Attempt L1"], pair_rows(summary, attribution, clocks))


if __name__ == "__main__":
    main()
