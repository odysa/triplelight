"""Derive tables only from validated starts. First/warm are passes in one
process, without a verified page state. Paired speedups are control ns / arm
ns. For the four original slots, tail_speedup compares the two maxima.
Timing ratios require resolved clocks and complete starts. Unknown reads
remain blank. The original four slots retain both duplicate spellings.
"""

from collections import Counter
import csv
import json

import hot_slots

WORK = ("read_bytes", "decoded", "buffered", "sorted")
CONTROLS = ("A", "D-fixed")


def events(key, plan, start, verdicts):
    count = len(plan["gold"])
    for phase in ("proof", "time"):
        states = verdicts[phase]
        rows = start.get(phase, {}).get("log", [])[1:]
        for i, state in enumerate(states):
            window = "proof" if phase == "proof" else ("first" if i < count else "warm")
            gold = plan["gold"][i % count]
            row = rows[i] if i < len(rows) else {}
            trace = (row.get("extra") or {}).get("reverse", {})
            yield dict(
                key,
                window=window,
                slot=i,
                label=gold["label"],
                verdict=state,
                expected_rows=gold["rows"],
                clock_unresolved=row.get("ns") == 0,
                **{k: row.get(k) for k in ("rows", "scalar", "sha256", "fold", "ns", *WORK)},
                **{
                    k: trace.get(k)
                    for k in (
                        "lookups",
                        "hits",
                        "comparisons",
                        "fence_probes",
                        "block_headers",
                        "opened_blocks",
                        "residual_probes",
                    )
                },
            )


def construction(key, start, size, base, plan, *, anchor=0):
    build = start.get("build", {})
    header = build["log"][0] if size else {}
    process = build.get("resources", {})
    ids = start.get("image", {})
    auxiliary = size["total"] - base if base and size and key["arm"] != "A" else None
    proof = start.get("proof", {}).get("log", [])
    lists = (proof[1]["extra"] or {}).get("lists") if len(proof) > 1 else None
    return dict(
        key,
        predicate=plan["queries"][anchor]["scan"][1],
        object=plan["queries"][anchor]["scan"][2],
        posting_rows=plan["gold"][anchor]["rows"],
        start_ns=start.get("start_ns"),
        end_ns=start.get("end_ns"),
        **{
            phase + "_status": start.get(phase, {}).get("resources", {}).get("status", "blocked")
            for phase in ("build", "proof", "time")
        },
        time_wall_ns=start.get("time", {}).get("resources", {}).get("wall_ns"),
        time_open_ns=(start.get("time", {}).get("log") or [{}])[0].get("open_ns"),
        image_sha256=ids.get("sha256"),
        image_bytes=ids.get("bytes"),
        auxiliary_bytes=auxiliary,
        budget_bytes=base // 25 if auxiliary is not None else None,
        auxiliary_fraction=auxiliary / base if auxiliary is not None else None,
        list_count=len(lists) if lists is not None else None,
        selected=any(item["po"] == plan["queries"][anchor]["scan"][1:] for item in lists)
        if lists is not None
        else None,
        **{k: (size or {}).get(k) for k in ("payload", "navigation", "replicas", "framing")},
        **{k: header.get(k) for k in ("input_rows", "load_ns", "build_ns", "persist_ns")},
        **{
            k: process.get(k)
            for k in ("wall_ns", "max_rss_bytes", "temporary_peak_sampled_bytes", "temporary_samples")
        },
    )


def totals(rows):
    def total(field):
        if all(r[field] is not None for r in rows):
            return sum(r[field] for r in rows)
        return None

    ns = total("ns")
    worst = max(rows, key=lambda r: r["ns"]) if ns is not None else {}
    return dict(
        ns=ns,
        max_ns=worst.get("ns"),
        max_label=worst.get("label"),
        unresolved=sum(r["clock_unresolved"] for r in rows),
        **{k: total(k) for k in WORK},
    )


def paired(key, control, candidate, baseline):
    """Expose failed pairs in place. Never pool over orders or impute a time."""
    for window in ("first", "warm"):
        arm_rows = [r for r in candidate if r["window"] == window]
        control_rows = [r for r in baseline if r["window"] == window]
        groups = [(a["label"], [a], [b]) for a, b in zip(arm_rows, control_rows, strict=True)]
        groups.append(("four", arm_rows[:4], control_rows[:4]))
        for label, sample, ref in groups:
            a, b = totals(sample), totals(ref)
            valid = all(r["status"] == "ok" and r["verdict"] == "completed" for r in sample + ref)
            resolved = valid and not (a["unresolved"] or b["unresolved"])
            yield dict(
                key,
                control=control,
                control_position=ref[0]["position"],
                control_status=ref[0]["status"],
                window=window,
                label=label,
                speedup=b["ns"] / a["ns"] if resolved else None,
                tail_speedup=b["max_ns"] / a["max_ns"] if resolved and label == "four" else None,
                read_ratio=b["read_bytes"] / a["read_bytes"]
                if valid and a["read_bytes"] and b["read_bytes"] is not None
                else None,
                **a,
                **{"control_" + k: v for k, v in b.items()},
            )


class Report:
    def __init__(self):
        self.starts = []
        self.events = []
        self.pairs = []
        self.hot_slots = []

    def add_panel(self, plan, pilot, matched, jobs, checked, base):
        by_arm = {}
        details = []
        missing = ["blocked"] * len(plan["gold"])
        blocked = {"proof": missing, "time": missing * 2}
        for job in jobs:
            trial, slot, arm = job
            start, size, verdicts, status = checked.get(job, ({}, None, blocked, "not_started"))
            key = dict(
                name=plan["name"],
                pilot=pilot,
                archived=matched,
                trial=trial,
                position=slot,
                arm=arm,
                status=status,
            )
            self.starts.append(construction(key, start, size, base, plan))
            rows = list(events(key, plan, start, verdicts))
            by_arm[trial, arm] = key, rows
            self.events.extend(rows)
            details.extend(hot_slots.explain(plan, start, rows))
        self.hot_slots.extend(hot_slots.compare(details))
        for (trial, arm), (key, rows) in by_arm.items():
            if arm not in CONTROLS:
                for control in CONTROLS:
                    if (trial, control) in by_arm:
                        baseline = by_arm[trial, control][1]
                        self.pairs.extend(paired(key, control, rows, baseline))

    def summary(self):
        result = {}
        for pilot, group in ((False, "measured"), (True, "pilot")):
            starts = [s for s in self.starts if s["pilot"] == pilot]
            if not starts:
                continue
            counts = dict(starts=Counter(r["status"] for r in starts))
            for window in ("proof", "first", "warm"):
                rows = [r for r in self.events if r["pilot"] == pilot and r["window"] == window]
                counts[window] = dict(
                    verdicts=Counter(r["verdict"] for r in rows),
                    clock_unresolved=sum(r["clock_unresolved"] for r in rows),
                )
            result[group] = counts
        return result

    def write(self, directory):
        directory.mkdir()
        for name, rows in (
            ("starts", self.starts),
            ("events", self.events),
            ("pairs", self.pairs),
            ("hot_slots", self.hot_slots),
        ):
            if rows:
                with (directory / (name + ".tsv")).open("x", newline="") as output:
                    writer = csv.DictWriter(
                        output, fieldnames=list(rows[0]), dialect="excel-tab", lineterminator="\n"
                    )
                    writer.writeheader()
                    writer.writerows(rows)
        (directory / "summary.json").write_text(json.dumps(self.summary(), indent=2) + "\n")
