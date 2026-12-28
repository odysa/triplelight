"""Create or verify a prospective schedule. There is no worker or network code."""

from collections import Counter
from itertools import pairwise, permutations, product
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from panel import B, MODES, P, PIN, R, SOURCE, X, packet, sha

HERE = Path(__file__).resolve().parent

SEED = "coldpath204-v1"
ARMS = ("unset", "power", "all")
HISTORIES = (P, R)
LABELS = tuple(product(ARMS, HISTORIES))
DIAGNOSTIC = (P, R, X, B)
PROBES = (X, B)
BASE_ROW = (0, 1, 5, 2, 4, 3)


def encode(x):
    return (
        json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode("ascii")


def priority(x):
    return sha(encode([SEED, x]))


def treatment_square():
    """Filter only on prospective order balance, without consulting a trial outcome."""
    shifts = sorted(range(6), key=priority)
    for labels in sorted(permutations(LABELS), key=priority):
        rows = [[labels[(i + k) % 6] for i in BASE_ROW] for k in shifts]
        if all(len(order_cells(rows, a)) == 4 for a in ("power", "all")):
            return rows
    raise AssertionError("no balanced treatment square")


def order_cells(rows, arm):
    return Counter(
        tuple(row.index(("unset", h)) < row.index((arm, h)) for h in HISTORIES) for row in rows
    )


def schedule():
    sessions = []
    for i, (m, a) in enumerate(product(MODES, ARMS), 1):
        sessions.append(
            dict(
                phase="diagnostic",
                slot=i,
                mode=m,
                arm=a,
                block=-1,
                cases=list(DIAGNOSTIC),
                repeat_cases=[],
            )
        )
    i = 0
    for block, row in enumerate(treatment_square()):
        for m in MODES[::-1] if block % 2 else MODES:
            for a, primer in row if m == "ids" else row[::-1]:
                i += 1
                sessions.append(
                    dict(
                        phase="timing",
                        slot=i,
                        mode=m,
                        arm=a,
                        block=block,
                        cases=[primer, *PROBES],
                        repeat_cases=list(PROBES),
                    )
                )
    check_schedule(sessions)
    return sessions


def assignments(session):
    first = "diagnostic" if session["phase"] == "diagnostic" else "cold"
    for cache, subset in ((first, session["cases"]), ("repeat", session["repeat_cases"])):
        for i, q in enumerate(subset, 1):
            yield cache, i, q


def check_schedule(program):
    assert len(program) == 78
    assert [(p["mode"], p["arm"]) for p in program[:6]] == list(product(MODES, ARMS))
    for i, p in enumerate(program[:6], 1):
        assert (p["phase"], p["block"], p["slot"]) == ("diagnostic", -1, i)
        assert p["cases"] == list(DIAGNOSTIC) and p["repeat_cases"] == []
    roll = program[6:]
    occupancy = Counter()
    for i, p in enumerate(roll):
        b = i // 12
        assert (p["phase"], p["block"], p["slot"]) == ("timing", b, i + 1)
        assert p["mode"] == MODES[(b + i % 12 // 6) % 2]
        assert (p["arm"], p["cases"][0]) in LABELS
        assert p["cases"][1:] == p["repeat_cases"] == list(PROBES)
        occupancy[p["mode"], p["arm"], p["cases"][0], i % 12 // 6] += 1
    assert len(occupancy) == 24 and set(occupancy.values()) == {3}
    for m in MODES:
        rows = [
            [(p["arm"], p["cases"][0]) for p in roll if p["mode"] == m and p["block"] == b]
            for b in range(6)
        ]
        assert all(set(r) == set(LABELS) for r in rows)
        assert all(set(c) == set(LABELS) for c in zip(*rows, strict=True))
        assert set(t for r in rows for t in pairwise(r)) == set(permutations(LABELS, 2))
        for x, y in permutations(LABELS, 2):
            assert sum(r.index(x) < r.index(y) for r in rows) == 3
        for a in ("power", "all"):
            assert sorted(order_cells(rows, a).values()) == [1, 1, 2, 2]
        if m == "ids":
            ids = rows
        else:
            assert rows == [r[::-1] for r in ids]
    assert [sum(len(list(assignments(r))) for r in part) for part in (program[:6], roll)] == [
        24,
        360,
    ]


def planned_calls(program):
    fields = [
        "phase",
        "slot",
        "mode",
        "arm",
        "block",
        "cache",
        "ordinal",
        "case",
        "primer",
        "process_ordinal",
    ]
    rows = ["\t".join(fields)]
    for s in program:
        primer = s["cases"][0] if s["phase"] == "timing" else "NA"
        for i, (cache, ordinal, q) in enumerate(assignments(s), 1):
            record = dict(
                s, cache=cache, ordinal=ordinal, case=q, primer=primer, process_ordinal=i
            )
            rows.append("\t".join(str(record[k]) for k in fields))
    assert len(rows) == 385
    return ("\n".join(rows) + "\n").encode("ascii")


def config(source):
    reference = packet(source)["experiment.json"]
    program = schedule()
    calls = planned_calls(program)
    hashes = {
        name: sha((HERE / name).read_bytes())
        for name in ("freeze.py", "panel.py", "score.py", "CROSSOVER.md")
    }
    spec = dict(
        study=SEED,
        status="prospective_diagnostic_unrun",
        parent_public_manifest=PIN,
        source_hashes=hashes,
        schedule_sha256=sha(encode(program)),
        assignments_sha256=sha(calls),
        registration_context="Exploratory follow-up selected after observing the parent. New schedule and estimands.",
        build=reference["revisions"]["trial"],
        flags={a: reference["flags"][a] for a in ARMS},
        environment={
            k: reference[k]
            for k in (
                "limits",
                "plans",
                "logical_cpus_visible",
                "rayon_threads",
                "worker_controls",
                "store",
                "same_boot",
                "references",
            )
        },
        required_environment=[
            "one unchanged trial binary per API throughout the run",
            "same mapped files and original reference pin",
            "no query tracing during timing",
            "zero resident pages of all six store files checked before each worker",
            "one fresh worker per session and no eviction between calls in that session",
        ],
        eligibility="All 24 gate calls matched including four power admissions. All 360 timing calls matched in 72 healthy single-worker sessions.",
        diagnostics=dict(sessions=6, calls=24, admissions=4, cases=list(DIAGNOSTIC)),
        timing=dict(
            blocks=6,
            sessions=72,
            calls=360,
            arms=list(ARMS),
            histories=list(HISTORIES),
            first_pass=["assigned primer", X, B],
            second_pass=list(PROBES),
            primary_ordinal=2,
        ),
        primary=dict(
            modes=list(MODES),
            case=X,
            cache="cold",
            clock="native_ns",
            baseline="unset",
            candidate="all",
            quantity="geometric mean across six blocks of (all_P / unset_P) / (all_R / unset_R)",
            companion="geometric mean across the same blocks of unset_P / all_P",
            interpretation="Above one for interaction and below one for companion indicates a relative penalty after P. Descriptive only.",
        ),
        secondary=[
            "power against unset",
            "repeat and multiple_bgps/677",
            "raw primer budget",
            "within-primer order splits",
            "leave-one-block-out ranges",
            "signed native differences",
            "CPU and wall clocks",
        ],
        failure="Retain every assignment and failed gate. Withhold all ratios on any unhealthy, unverified, missing, interrupted or invalid result. No replacement or adaptive stopping.",
    )
    return {
        "schedule.json": encode(program),
        "registration.json": encode(spec),
        "assignments.tsv": calls,
    }


def run(out, source=SOURCE, verify=False):
    data = config(source)
    if not verify:
        out.mkdir(mode=0o700)
    for name, raw in data.items():
        if not verify:
            with (out / name).open("xb") as f:
                f.write(raw)
        assert (out / name).read_bytes() == raw
    print(
        "Verified 6 diagnostic sessions, 72 timed session assignments and 24 + 360 scheduled calls."
    )
    print("Registration digest", sha(data["registration.json"]))


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4) or sys.argv[1] not in ("create", "check"):
        raise SystemExit("freeze.py create|check DIRECTORY [MERGED_PACKET]")
    run(
        Path(sys.argv[2]),
        Path(sys.argv[3]) if len(sys.argv) == 4 else SOURCE,
        sys.argv[1] == "check",
    )
