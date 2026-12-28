"""Offline reader for the public merged packet. No packet code is imported."""

from collections import Counter
from csv import DictReader
from gzip import decompress
from hashlib import sha256
from io import StringIO
from itertools import pairwise, product
from json import loads
from pathlib import Path

PIN = "a88c63201df729e9ef3bf7250e761466501f445c5918a6ee7edf6fee21f73e6d"
SOURCE = Path(__file__).resolve().parents[1] / "records"
MODES = ("ids", "http")
PASSES = ("cold", "repeat")
ARMS = ("main", "unset", "chain", "group", "power", "all")
C, P, G, B, X, R = (
    "paths/216",
    "c2rpqs/222",
    "paths/213",
    "multiple_bgps/677",
    "paths/10",
    "c2rpqs/117",
)
CASES = (C, P, G, B, X, R)
CONTROLS = (B, X, R)
OPS = {C: "chain", P: "power", G: "group"}
ABBREV = dict(zip(CASES, "CPGBXR", strict=True))
PRIMARY = (("main", "all"), ("main", "unset"), ("unset", "all"))
PAIRS = (
    PRIMARY
    + tuple((x, y) for y in OPS.values() for x in ("unset", "main"))
    + tuple((x, "all") for x in OPS.values())
)


def sha(blob):
    return sha256(blob).hexdigest()


def packet(source=SOURCE):
    if not __debug__:
        raise RuntimeError("Run with Python assertions enabled")
    ledger = (source / "SHA256SUMS").read_bytes()
    assert sha(ledger) == PIN
    data = {}
    for row in ledger.decode("ascii").splitlines():
        h, name = row.split("  ")
        path = source / name
        assert name not in data and path.is_file() and not path.is_symlink()
        raw = path.read_bytes()
        assert sha(raw) == h
        if name.endswith(".json.gz"):
            data[name] = loads(decompress(raw))
        elif name.endswith(".json"):
            data[name] = loads(raw)
        elif name.endswith(".tsv"):
            data[name] = list(DictReader(StringIO(raw.decode("ascii")), delimiter="\t"))
        else:
            data[name] = h
    assert len(data) == 18
    return data


def check_packet(data):
    meta = data["experiment.json"]
    assert [meta["revisions"][k]["merged"] for k in ("main", "trial")] == [765, 766]
    assert meta["flags"] == {a: (None if a in ("main", "unset") else a) for a in ARMS}
    assert meta["same_boot"] and meta["plans"] == dict(disk=True, stats=False, wide=False)
    assert len(data["schedule.json"]) == 84
    for phase, n, passes in (("diagnostic", 12, ("diagnostic",)), ("timing", 72, PASSES)):
        recorded = data[f"{phase}.json.gz"]
        plan = [x for x in data["schedule.json"] if x["phase"] == phase]
        assert (
            recorded["status"] == "complete"
            and recorded["stage"] == "closed"
            and recorded["accepted"] is True
        )
        sessions, calls = recorded["sessions"], recorded["calls"]
        assert len(sessions) == len(plan) == n and len(calls) == n * 6 * len(passes)
        hits = cursor = 0
        for i, (session, d) in enumerate(zip(sessions, plan, strict=True), 1):
            assert session["slot"] == d["slot"] == i and set(d["cases"]) == set(CASES)
            assert all(session[k] == d[k] for k in ("phase", "mode", "block", "arm"))
            assert (
                session["status"] == "complete"
                and session["healthy"]
                and session["workers"] == 1
            )
            assert session["resident_before"] == 0 and session["assigned"] == 6 * len(passes)
            wall = high = 0
            for cache in passes:
                for ordinal, case in enumerate(d["cases"], 1):
                    r = calls[cursor]
                    assert all(r[k] == d[k] for k in ("phase", "mode", "block", "arm", "slot"))
                    assert (r["cache"], r["case"], r["ordinal"]) == (cache, case, ordinal)
                    assert (
                        r["worker"] == 1
                        and r["reference"] == "match"
                        and r["historical"] == "agree"
                    )
                    assert (
                        r["status"] == "ok"
                        and r["session_healthy"]
                        and r["verified"]
                        and r["present"]
                        and r["attempted"]
                    )
                    assert high <= r["peak_bytes"] <= session["peak_bytes"] and r["cpu_us"] >= 0
                    high = r["peak_bytes"]
                    if phase == "timing":
                        assert 0 < r["native_ns"] <= r["wall_ns"]
                        wall += r["wall_ns"]
                    else:
                        t = recorded["activation"][cursor]
                        assert all(t[k] == r[k] for k in ("slot", "arm", "mode", "case"))
                        op = OPS.get(case)
                        expected = [op] if op and r["arm"] in ("all", op) else []
                        assert (
                            t["valid"]
                            and t["expected"] == t["admitted"] == expected
                            and not t["declines"]
                        )
                        assert [e["op"] for e in t["events"]] == expected
                        assert r["native_ns"] is r["wall_ns"] is None
                        hits += len(expected)
                    cursor += 1
            assert (
                0 < session["startup_ns"] + wall <= session["elapsed_ns"] <= session["outer_ns"]
            )
        assert cursor == len(calls)
        assert (len(recorded["activation"]), hits) == (
            (72, 12) if phase == "diagnostic" else (0, 0)
        )
    for mode in MODES:
        design = [r for r in plan if r["mode"] == mode]
        arms, seqs = [], []
        for b in range(6):
            wave = [r for r in design if r["block"] == b]
            assert len(wave) == 6
            assert [r["slot"] for r in wave] == list(
                range(
                    12 * b + 1 + 6 * (mode != MODES[b % 2]),
                    12 * b + 7 + 6 * (mode != MODES[b % 2]),
                )
            )
            assert all(r["cases"] == wave[0]["cases"] for r in wave)
            arms.append([r["arm"] for r in wave])
            seqs.append(wave[0]["cases"])
        for square, labels in ((arms, ARMS), (seqs, CASES)):
            assert all(set(row) == set(labels) for row in square)
            assert all(set(col) == set(labels) for col in zip(*square, strict=True))
            assert len(set(p for row in square for p in pairwise(row))) == 30
    for b in range(6):
        a, z = plan[12 * b : 12 * b + 6], plan[12 * b + 6 : 12 * b + 12]
        assert [r["arm"] for r in a] == [r["arm"] for r in reversed(z)]
        assert a[0]["cases"] == z[0]["cases"][::-1]


def controls(data):
    """Enrich each observed control with real chronology. Prefix counters exclude this call."""
    recording = data["timing.json.gz"]
    observations = {}
    last = "diagnostic_gate"
    for session in recording["sessions"]:
        slot = session["slot"]
        history = []
        native = wall = cpu = 0
        peak = None
        subset = recording["calls"][12 * (slot - 1) : 12 * slot]
        letters = "".join(ABBREV[r["case"]] for r in subset[:6])
        for i, r in enumerate(subset, 1):
            mode, cache, b, q, arm = (r[k] for k in ("mode", "cache", "block", "case", "arm"))
            if q in CONTROLS:
                key = mode, cache, b, q, arm
                assert key not in observations
                observations[key] = dict(
                    mode=mode,
                    cache=cache,
                    block=b,
                    case=q,
                    arm=arm,
                    slot=slot,
                    block_slot=(slot - 1) % 12 + 1,
                    arm_position=(slot - 1) % 6 + 1,
                    prior_session=last,
                    ordinal=r["ordinal"],
                    in_process=i,
                    order=letters,
                    prefix="".join(history) or "-",
                    targets="".join(x for x in history if x in "CPG") or "-",
                    prior_native_ns=native,
                    prior_wall_ns=wall,
                    prior_cpu_us=cpu,
                    prior_peak_bytes=peak if peak is not None else "NA",
                    startup_ns=session["startup_ns"],
                    native_ns=r["native_ns"],
                    wall_ns=r["wall_ns"],
                    cpu_us=r["cpu_us"],
                    peak_bytes=r["peak_bytes"],
                )
            history.append(ABBREV[q])
            native += r["native_ns"]
            wall += r["wall_ns"]
            cpu += r["cpu_us"]
            peak = r["peak_bytes"]
        last = f"{session['mode']}/{session['arm']}"
    assert len(observations) == 432
    assert set(observations) == set(product(MODES, PASSES, range(6), CONTROLS, ARMS))
    assert Counter(r["ordinal"] for r in observations.values()) == {i: 72 for i in range(1, 7)}
    return observations
