"""Offline replay of sealed sparse stack observations. No endpoint, database binary or build required."""

import argparse
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from packet import (
    FINAL,
    HERE,
    captures,
    digest,
    need,
    observations,
    protocol,
    provenance,
    receipt,
    reference,
    report,
    stable_hash,
    verify_kit,
    wire,
)


def positive(n):
    return type(n) is int and n > 0


def session(job, measurement, calls):
    """Reunite native and wall durations with a verified worker, in assignment order."""
    peak, clocks = measurement
    need(positive(peak), "resident peak")
    steps = list(captures.assignments(job))
    need(len(clocks) == (len(steps) if job["block"] else 0), "duration count")
    rows = []
    for i, (phase, name) in enumerate(steps):
        row = next(calls, None)
        need(row is not None and row[:3] == [job["name"], phase, name], "clock assignment")
        status, _, _, _, verdict, correct, event, _, admitted = row[3:]
        need(
            admitted
            and (
                (status == "ok" and verdict == "match" and correct is True)
                or (status == verdict == "memory_limit" and correct is False)
            ),
            "unverified call",
        )
        native = wall = None
        if job["block"]:
            native, wall = clocks[i]
            need(positive(native) and positive(wall) and native <= wall, "invalid duration")
            need(correct and event is None, "timed worker activation or failure")
        rows.append(
            dict(
                case=name,
                phase=phase,
                status=status,
                native=native,
                wall=wall,
                verdict=verdict,
                correct=correct,
                event=event,
            )
        )
    return rows, dict(peak_rss_bytes=peak, safe=True)


def reconstruct(packet, profile, cases, jobs, recorded, measured):
    attempts = {}
    receipts = {}
    calls = iter(packet["rows"])
    for job, item in zip(jobs, measured["workers"], strict=True):
        name = job["name"]
        attempts[name], receipts[name] = session(job, item, calls)
    need(next(calls, None) is None, "surplus call")
    plan = dict(assigned=profile["assigned"], config=profile, schedule=jobs)
    audit = report.summarize(plan, cases, attempts, receipts, True)
    need(not audit["comparison_errors"], "producer counters")
    replay = dict(pin=packet["plan"], valid=True, closed=len(receipts), unsafe=[], **audit)
    need(stable_hash(replay) == measured["stable"], "producer report digest")
    if digest(wire(replay)) != measured["report"]:
        print(
            "Geometric means reproduced at eight decimal places only for",
            profile["name"],
            file=sys.stderr,
        )
    need(
        recorded
        == dict(
            name=profile["name"],
            assigned=profile["assigned"],
            coverage=audit["coverage"],
            rc=0,
            timing_evidence=audit["timing_evidence"],
            valid=True,
        ),
        "recorded profile",
    )
    return audit, attempts


def replay():
    from metrics import Tables

    tables = Tables()
    kits = verify_kit()
    measured = observations()
    control = None
    for key in FINAL:
        index, roster, seal = provenance(key, kits)
        if control is None:
            control = index["binaries"]
        need(index["binaries"] == control, "different builds")
        final = []
        counts = Counter()
        study = reference.panels(adversary=key == "02")
        for panel, recorded in zip(study, roster, strict=True):
            p, cases, _, _, _, _, jobs, _ = panel
            name = p["name"]
            need(jobs == protocol.schedule(cases, p["cycles"]), "schedule")
            packet = receipt(key, name)
            result = captures.evaluate(packet, panel, index["plans"][name])
            need(result["admission"] and not result["route_errors"], "answer or marker disagreement")
            final.append(result)
            counts.update(result["summary"])
            audit, attempts = reconstruct(packet, p, cases, jobs, recorded, measured.pop(name))
            tables.profile(p, cases, jobs, result, audit, attempts)
        need(digest(wire(final)) == seal, "independent report digest")
        outcomes = tuple(counts[k] for k in ("assigned", "attempted", "match", "refusal"))
        need(
            outcomes == ((8760, 8760, 8688, 72) if key == "01" else (60, 60, 22, 38)), "assignment totals"
        )
    need(not measured, "unbound measurements")
    return tables.texts()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, help="write verified TSVs to a fresh directory")
    args = cli.parse_args()
    data = replay()
    for name, content in data.items():
        need((HERE / (name + ".tsv")).read_bytes() == content.encode(), "stale table " + name)
    if args.output:
        args.output.mkdir()
        for name, content in data.items():
            (args.output / (name + ".tsv")).write_bytes(content.encode())
    print(
        "Verified 420 workers. Main 8,688 matches and 72 refusals. Challenge 22 matches and 38 refusals."
    )


if __name__ == "__main__":
    main()
