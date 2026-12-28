"""Recreate the recorded WDBench score using only the disclosed measurement ledger."""

from collections import Counter
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from disclosure import validate
from scoring import Paired, agreements, fraction, pairs, ranked, transitions

BLOB = "78e89bf46a3542b12a06d66fec64399a6609d44eecd14a8bab099044e060307e"
CENSUS = "72cb865c27b52a646dda4f16385ed91d530fa44f34b080c2a939d9b92bd4684c"
SCORE = "8eb9f7153b78e9e6ef25943dc7edb7bf792fa5fd77ebc3556b97f2ff4e6765dd"
APIS = ("ids", "http")
RUNS = ("M-ids", "S-ids", "N-ids", "N-http", "S-http", "M-http")
PHASES = ("gate", "diagnostic", "full")


def require(test, message):
    if not test:
        raise ValueError(message)


def wire(d):
    return (json.dumps(d, sort_keys=True, separators=(",", ":")) + "\n").encode()


def read():
    archive = (HERE / "sweeps.json.gz").read_bytes()
    require(sha256(archive).hexdigest() == BLOB, "measurement archive")
    data = gzip.decompress(archive)
    packet = json.loads(data)
    require(wire(packet) == data, "noncanonical encoding")
    require(packet["schema"] == "wd-crj-1", "schema")
    census = (HERE / "cases.tsv").read_bytes()
    require(sha256(census).hexdigest() == CENSUS == packet["census"], "census")
    records = list(csv.DictReader(census.decode().splitlines(), delimiter="\t"))
    validate(packet, records)
    return packet, records


def panels(records, basis):
    order = [r["case"] for r in records]
    universe = set(order)
    require(len(order) == len(universe) == 2658, "roster")
    assigned = {r["case"]: set(r["panels"].split(",")) - {"-"} for r in records}
    prior = {q for q, membership in assigned.items() if membership}

    def tagged(name):
        return {q for q, membership in assigned.items() if name in membership}

    eligible = {r["case"] for r in records if r["compiled"] == "1"}
    screen = {r["case"] for r in records if r["screened"] == "1"}
    gate = tagged("gate")
    primary = {r["case"] for r in records if r["primary_v3"] == "1"}
    require(primary == set(basis), "V3 coverage")
    limits = tagged("reference-limits")
    targets = limits & screen
    costs = {q: size for q, size in basis.items() if size > 100000}
    require(sorted(costs.values()) == [709993, 1193507], "reference ceilings")
    require(eligible <= screen and eligible & limits == targets, "compiler decisions")
    crj, tail = tagged("crj"), tagged("ids-tail")
    sets = dict(
        all=universe,
        primary=primary,
        unreferenced=universe - primary,
        over_cap=set(costs),
        without_targets=universe - targets,
        L=limits,
        outside_L=universe - limits,
        S=screen,
        S_and_L=targets,
        S_minus_L=screen - limits,
        L_minus_S=limits - screen,
        neither=universe - screen - limits,
        prior=prior,
        S_outside_prior=screen - prior,
        compiled=eligible,
        compiled_outside_prior=eligible - prior,
        compiled_outside_L=eligible - targets,
        compile_declines=screen - eligible,
        gates=gate,
        crj=crj,
        tail=tail,
        largest_four=crj & tail,
    )
    require(
        [len(g) for g in sets.values()]
        == [
            2658,
            1249,
            1409,
            2,
            2656,
            11,
            2647,
            63,
            2,
            61,
            9,
            2586,
            237,
            57,
            37,
            31,
            35,
            26,
            30,
            10,
            13,
            4,
        ],
        "panel sizes",
    )
    diag = screen | limits | crj
    require(len(diag) == 82 and len(diag & primary) == 49, "D82")
    sets.update(
        diagnostic=diag,
        outside_diagnostic=universe - diag,
        without_crj=universe - crj,
        without_four=universe - sets["largest_four"],
        without_tail=universe - tail,
        outside_prior=universe - prior,
        without_gate=universe - gate,
    )
    for family in sorted({k.split("/")[0] for k in order}):
        sets["family_" + family] = {k for k in order if k.startswith(family + "/")}
    return sets


def decode(row, roster, api, phase, arm, basis, seen):
    diagnostic = phase == "diagnostic"
    require(len(row) == (6 if diagnostic else 9), "record width")
    ordinal, status, verdict, count, blanks = row[:5]
    require(type(ordinal) is int and 1 <= ordinal <= len(roster), "manifest position")
    case = roster[ordinal - 1]
    require(
        status
        in {
            "ok",
            "timeout",
            "oversized_bytes",
            "oversized_rows",
            "memory_limit",
            "unsupported_bnode",
        },
        "outcome",
    )
    rec = dict(case=case, mode=api, status=status, reference=verdict)
    if status == "ok":
        require(type(count) is int and 0 <= count <= 100000, "result size")
        require(type(blanks) is int and 0 <= blanks, "blank count")
        # One class per case was established before redaction by comparing full
        # typed commitments. Counts alone cannot establish this equivalence.
        require(
            seen.setdefault(case, (count, blanks)) == (count, blanks),
            "inconsistent delivery",
        )
        if case in basis:
            require(verdict == "match" and count == basis[case], "reference grade")
        else:
            require(verdict == "unverified", "unreferenced delivery")
        rec.update(typed=[count, ordinal], blank_nodes=blanks)
    else:
        require(
            verdict == "incomplete" and count is None and blanks == 0,
            "incomplete grade",
        )
    if diagnostic:
        batches = row[5]
        require(
            type(batches) is list and (not batches or arm == "S"), "unexpected batch"
        )
        for kind, events in batches:
            require(
                kind in ("eligible", "fixed", "unbound")
                and type(events) is int
                and events >= 0,
                "dispatch summary",
            )
        rec["batches"] = batches
    else:
        ns, wall, size, observed = row[5:]
        require(type(wall) is int and wall > 0, "wall clock")
        if api == "http" and status == "oversized_bytes":
            require(ns is None, "aborted HTTP clock")
        else:
            require(type(ns) is int and ns >= 0, "native clock")
            rec[api + "_ns"] = ns
        require(
            all(v is None or (type(v) is int and v >= 0) for v in (size, observed)),
            "size",
        )
        if count is not None and api == "ids":
            require(count == observed, "ID export")
        rec["wall_ns"] = wall
    return rec


def window(job, rows):
    driver, outer, region, segments, peak = job["window"]
    require(
        outer >= driver >= region > 0 and 0 < peak <= (12 << 30) and segments > 0,
        "window",
    )
    matches = [r for r in rows if r["reference"] == "match"]
    return dict(
        attempted=len(rows),
        driver_ns=driver,
        outer_ns=outer,
        region_ns=region,
        segments=segments,
        leaf_peak=peak,
        verified=len(matches),
        verified_rows=sum(r["typed"][0] for r in matches),
        statuses=Counter(r["status"] for r in rows),
        grades=Counter(r["reference"] for r in rows),
        stderr_bytes=0,
    )


def exposure(rows):
    batches = [b for r in rows for b in r["batches"]]
    return dict(
        assigned=len(rows),
        batch_outcomes=Counter(b[0] for b in batches),
        dispatch_cases=[r["case"] for r in rows if r["batches"]],
        dispatched_work=[
            r["case"]
            for r in rows
            if any(kind == "eligible" and n > 0 for kind, n in r["batches"])
        ],
        without_attempt_by_status=Counter(r["status"] for r in rows),
        # The paid chain operator was never requested in this study.
        paid_verified=0,
        activations={},
        outcomes={},
        with_event=0,
    )


def service(rows, totals, summary):
    window = summary["driver_ns"]
    require(window > 0, "empty driver window")
    n = len(rows)
    field = rows[0]["mode"] + "_ns"
    return dict(
        attempts=n,
        restarts=summary["segments"] - 1,
        reasons=totals["reasons"],
        attempted_per_s=fraction(n * 10**9, window),
        verified_per_s=fraction(summary["verified"] * 10**9, window),
        bracket_verified_per_s=fraction(
            summary["verified"] * 10**9, summary["outer_ns"]
        ),
        native_zero=sum(r.get(field) == 0 for r in rows),
        all_wall_ns=ranked(r["wall_ns"] for r in rows),
        available_native_ns=ranked(r[field] for r in rows if field in r),
        refused_native_missing=sum(field not in r for r in rows),
        peak_by_segment=totals["peak_by_segment"],
        by_status={
            s: ranked(r["wall_ns"] for r in rows if r["status"] == s)
            for s in sorted({r["status"] for r in rows})
        },
        worker_events=totals["worker_events"],
    )


def delta(left, right, group):
    a, b = pairs(left, right, group), transitions(left, right, group)
    require(len(a) == b["verified"]["both"], "common match")
    return dict(
        assigned=len(group),
        common=Paired(a).score(),
        transitions=b,
        regressions=[p.ordinal for p in a if 2 * p.b > 3 * p.a],
        improvements=[p.ordinal for p in a if 2 * p.a > 3 * p.b],
    )


def score(packet, records):
    order = [r["case"] for r in records]
    basis = {order[int(k) - 1]: v for k, v in packet["reference_rows"].items()}
    groups = panels(records, basis)
    slots = {q: i for i, q in enumerate(order, 1)}
    phase_sets = dict(gate="gates", diagnostic="diagnostic", full="all")
    expected = [phase + "-" + name for phase in PHASES for name in RUNS]
    require([job["name"] for job in packet["series"]] == expected, "session order")
    windows, sessions, seen = {}, {}, {}
    study = {p: {} for p in PHASES}
    info = packet
    for job in packet["series"]:
        name = job["name"]
        part, arm, mode = name.split("-")
        rows = [decode(r, order, mode, part, arm, basis, seen) for r in job["samples"]]
        require(
            [r["case"] for r in rows]
            == [q for q in order if q in groups[phase_sets[part]]],
            "assignment order",
        )
        study[part][arm + "-" + mode] = rows
        session = sessions[name] = window(job, rows)
        if part == "full":
            totals = job["service"]
            require(
                totals["peak_by_segment"]["max"] == session["leaf_peak"]
                and sum(totals["reasons"].values()) == session["segments"],
                "service counters",
            )
            windows[name] = service(rows, totals, session)
    pin, index = packet["registration"], packet["index"]
    report = dict(
        assigned={p: sum(map(len, study[p].values())) for p in PHASES},
        disclosure=packet["disclosure"],
        sessions=sessions,
        format="current140-report-v2",
        pin=pin,
        index=index,
        cross_phase={},
        disputes={},
        nonzero_sessions=[],
        status="complete",
    )
    panel = study["full"]
    verified = {
        label: {r["case"] for r in rows if r["reference"] == "match"}
        for label, rows in panel.items()
    }
    groups["six"] = set.intersection(*verified.values())
    cases = {name: sorted(slots[q] for q in group) for name, group in groups.items()}
    comparisons = {}
    for mode in APIS:
        matching = [keys for k, keys in verified.items() if k.endswith("-" + mode)]
        require(len(matching) == 3, "three arms")
        strata = dict(groups, within_api=set.intersection(*matching))
        comparisons[mode] = {}
        for tag in ("primary", "source_drift", "same_trial"):
            first, second = info["disclosure"][tag]
            a, b = panel[first + "-" + mode], panel[second + "-" + mode]
            tabs = {label: delta(a, b, group) for label, group in strata.items()}
            sensitivities = {
                label: Paired(pairs(a, b, strata[label])).detail(len(a))
                for label in ("all", "six")
            }
            comparisons[mode][tag] = dict(
                A=first, B=second, panels=tabs, sensitivity=sensitivities
            )
    return dict(
        protocol=pin,
        census=CENSUS,
        index=index,
        replay=report,
        agreements={
            key: agreements(panel, groups["primary"]) for key, panel in study.items()
        },
        exposures={k: exposure(rows) for k, rows in study["diagnostic"].items()},
        service=windows,
        cases=cases,
        modes=comparisons,
    )


def check():
    scorecard = score(*read())
    blob = wire(scorecard)
    require(sha256(blob).hexdigest() == SCORE, "recorded score changed")
    return blob


if __name__ == "__main__":
    sys.stdout.buffer.write(check())
