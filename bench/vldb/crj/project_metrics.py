"""Separate matched timing, cold-residency, scheduler work and admission failures."""

from collections import Counter, defaultdict
from fractions import Fraction
from statistics import geometric_mean, median

from cache_pairs import classify
from check_trials import percentile
from project_calls import PROJECTIONS
from project_cases import MATCH


def matched(data):
    shared = None
    for rows in data.values():
        groups = defaultdict(list)
        for sample in rows:
            groups[sample["id"]].append(sample["status"])
        good = {name for name, states in groups.items() if set(states) == {"ok"}}
        shared = good if shared is None else shared & good
    return shared


def clocked(rows, mode, common):
    valid = [r for r in rows if r["id"] in common and r["repeat"] >= 0]
    out = []
    values = defaultdict(list)
    for r in valid:
        t = r[mode + "_ns"]
        out.append(t)
        values[r["block"], r["id"]].append(t)
    medians = {key: median(times) for key, times in values.items()}
    return valid, out, medians


def warm(table):
    for (split, layout, mode, phase, _), data in table.items():
        if phase != "timed":
            continue
        shared = matched(data)
        for arm, rows in data.items():
            valid, times, _ = clocked(rows, mode, shared)
            attempts = [r for r in rows if r["repeat"] >= 0]
            rate = sum(r["status"] == "ok" for r in attempts) * 1e9 / sum(r["wall_ns"] for r in attempts)
            yield (
                split,
                layout,
                mode,
                arm,
                len(attempts),
                len(valid),
                f"{rate:.1f}",
                *(f"{percentile(times, p):.3f}" if times else "-" for p in (50, 95, 99)),
                max(r.get("hwm_bytes", 0) for r in rows),
            )


def compare(left, right, mode):
    shared = matched({0: left, 1: right})
    a, b = [clocked(v, mode, shared)[2] for v in (left, right)]
    ratios = {key: a[key] / t for key, t in b.items()}
    if not ratios:
        return 0, "-", "-", "-", "-", "-"
    worst = min(ratios, key=ratios.get)
    return (
        len(shared),
        *(f"{geometric_mean(r for (j, _), r in ratios.items() if j == i):.3f}" for i in range(2)),
        sum(r < 1 for r in ratios.values()),
        f"{ratios[worst]:.3f}",
        f"{worst[1]}/{worst[0]}",
    )


def contrasts(table):
    for (split, layout, mode, phase, cap), data in table.items():
        if phase != "timed":
            continue
        sides = [("main", a) for a in data if a != "main"]
        if split == "held":
            sides += [("meeting", a) for a in MATCH] + [("paired", "matched")]
        else:
            sides += [
                ("frame-packed", "frame-project"),
                ("frame-carry", "frame-project-carry"),
                ("frame-project", "frame-project-carry"),
            ]
        for left, right in sides:
            yield (split, layout, mode, left, right, *compare(data[left], data[right], mode))
        if split == "frames" and layout != "control":
            base = table[split, "control", mode, phase, cap]
            for arm in ("frame-carry", "frame-project-carry"):
                yield split, layout, mode, "control/" + arm, arm, *compare(base[arm], data[arm], mode)


def diagnostics(table):
    for (split, layout, mode, phase, cap), data in table.items():
        if phase != "diagnostic":
            continue
        for arm, rows in data.items():
            complete = [
                d
                for row in rows
                if row["status"] == "ok"
                for d in row["batches"]
                if d["eligible"] and not d["fallback"]
            ]
            if not complete:
                continue
            aggregate = Counter()
            for rec in complete:
                aggregate.update(
                    {
                        k: rec.get(k, 0)
                        for k in (
                            "events",
                            "edges",
                            "scheduler_ns",
                            "matching_ns",
                            "seeks",
                            "frame_advances",
                            "lane_reads",
                            *PROJECTIONS,
                        )
                    }
                )
            yield (
                split,
                layout,
                mode,
                cap,
                arm,
                len(complete),
                aggregate["events"],
                aggregate["edges"],
                aggregate["scheduler_ns"],
                aggregate["matching_ns"],
                aggregate["seeks"],
                aggregate["frame_advances"],
                aggregate["lane_reads"],
                *(aggregate[k] for k in PROJECTIONS),
                max(r["peak_bytes"] for r in complete),
            )


def failures(table):
    for (split, layout, mode, phase, cap), data in table.items():
        for arm, rows in data.items():
            failures = Counter(r["status"] for r in rows if r["status"] != "ok")
            fallback = sum(d["fallback"] for r in rows for d in r.get("batches", []))
            if failures or fallback:
                yield (
                    split,
                    layout,
                    mode,
                    phase,
                    cap,
                    arm,
                    len(rows),
                    failures["memory_limit"],
                    failures["timeout"],
                    fallback,
                )


def exception_cases(table):
    """Retain case-specific pressure effects without repeating identical strata."""
    signatures = defaultdict(list)
    for (split, layout, mode, phase, cap), data in table.items():
        for arm, rows in data.items():
            failed = tuple((r["id"], r["status"]) for r in rows if r["status"] != "ok")
            refused = tuple(r["id"] for r in rows for d in r.get("batches", []) if d["fallback"])
            if failed or refused:
                signatures[split, phase, cap, failed, refused].append((layout, mode, arm))
    for (split, phase, cap, failed, refused), strata in signatures.items():
        groups = tuple(", ".join(sorted({s[i] for s in strata})) for i in range(3))
        yield (
            split,
            phase,
            cap,
            len(strata),
            *groups,
            ", ".join(f"{name} ({reason})" for name, reason in failed) or "—",
            ", ".join(refused) or "—",
        )


def dense_prices(table):
    for (split, _, mode, phase, cap), data in table.items():
        if split != "held" or phase != "diagnostic" or cap != 32:
            continue
        for arm in ("meeting", *MATCH):
            for row in data[arm]:
                if not row["id"].startswith("dense-") or row["status"] != "ok":
                    continue
                (batch,) = row["batches"]
                if batch["fallback"]:
                    continue
                n = int(row["id"].split("-")[-1])
                optimum = 2 * n + 2
                events = batch["events"]
                yield mode, arm, n, events, optimum, Fraction(events, optimum)


def cold(table):
    for (_, layout, mode, phase, _), data in table.items():
        if phase != "cache":
            continue
        pairs = {a: list(zip(r[::2], r[1::2], strict=True)) for a, r in data.items()}
        states = {a: [classify(c, w) for c, w in v] for a, v in pairs.items()}
        common = set.intersection(
            *({i for i, s in enumerate(v) if s == "paired"} for v in states.values())
        )
        for arm, group in pairs.items():
            counts = Counter(states[arm])
            valid = [group[i] for i in sorted(common)]

            def ms(values):
                return f"{median(values) / 1e6:.3f}" if valid else "-"

            yield (
                layout,
                mode,
                arm,
                len(group),
                counts["still_resident"],
                counts["restarted"],
                counts["incomplete"],
                len(valid),
                ms([c["startup_ns"] for c, _ in valid]),
                ms([c["wall_ns"] for c, _ in valid]),
                ms([w["wall_ns"] for _, w in valid]),
            )
