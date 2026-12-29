"""Public replay of the Feature3 checks using the separately frozen reference model."""

from hashlib import sha256
from itertools import product
from pathlib import Path
import csv
import runpy

ROOT = Path(__file__).resolve().parent
HERE = runpy.run_path(str(ROOT / "forecast.py"))
SEAL = "11c1dd95a1befa7cb25b823fde758f7268cd2bbc938d572db6dd7888e85ea2e6"
REF = "05062f06ecda93133a4e00f101bd7f39d93844d777d044116e9ab15beb6af946"


def rank_check():
    rank = HERE["ordinal"]
    for n in (1, 10, 11, 20, 100, 153, 11000):
        ordered = sorted(range(n), key=lambda i: str(i) + ">")
        assert [rank(x, n) for x in ordered] == list(range(n))
    for x in (-1, 10):
        try:
            rank(x, 10)
        except ValueError:
            continue
        raise AssertionError("rank accepted invalid ID")
    assert HERE["residues"](3) == [0, 3, 24]
    assert HERE["residues"](7) == [7, 12]
    assert [HERE["slots"](c) for c in HERE["CAPS"]] == [216, 217, 218]
    path = HERE["path"]
    assert path(60500, 1) == "hash"
    assert path(60499, 1) == "cursor"
    assert path(66000, 0) == "merge"
    assert path(44000, 682) == "cursor"
    assert path(44000, 5382) == "sorted-cursor"
    assert path(66000, 7636) == "hash"
    start = HERE["PRODUCER"]
    assert HERE["bounds"](255, 256) == [0, 1]
    assert HERE["bounds"](254, 255) == [0]
    p = HERE["positioned"]
    assert p([start, start + 4094])[-1] == (start + 4095) // 256
    assert p([start, start + 4095])[-1] == (start + 8191) // 256
    assert p([HERE["PRODUCER_END"] - 2])[-1] == (HERE["PRODUCER_END"] - 1) // 256


def layout_check(programs, geo):
    assert set(programs) == {
        ("types4", "O"),
        ("types4", "F"),
        ("feature3", "O"),
        ("feature3", "cursor_control"),
    }
    q = geo["feature3"]
    assert (q["products"], q["unique_makers"], q["descents"]) == (66000, 825, 7636)
    assert [p["n"] for p in q["windows"]] == [8192] * 8 + [464]
    nations = ("US", "GB", "DE", "FR", "JP", "CA", "AU", "NL", "SE", "CH")
    by_country = {}
    for i in range(0, 880000, 40):
        for r in q["residues"]:
            maker = (7 * (i + r) + 1) % 11000
            by_country.setdefault(nations[maker % 10], []).append(maker)
    groups = [(k, len(v), len(set(v))) for k, v in sorted(by_country.items())]
    assert groups == [(k, 22000, 275) for k in ("CH", "DE", "GB")]
    prior = geo["types4"]
    assert q["country_path"] == "hash" and prior["country_path"] == "cursor"
    assert (prior["products"], prior["descents"]) == (44000, 682)
    assert sum(w["span"] for w in prior["windows"]) == 3443
    assert sum(w["selected"] for w in prior["windows"]) == 1091
    assert prior["F"]["producer"]["distinct"] == 1086
    assert (
        sum(
            (HERE["PRODUCER"] + HERE["ordinal"](i, 880000) + 1) % 256 == 0
            for i in range(880000)
            if (i // 1000) % 80 in (0, 20, 40, 60)
        )
        == 176
    )
    assert q["O"]["producer"]["distinct"] == 3438
    assert q["country"]["distinct"] == 474 and q["country"]["visits"] == 503
    assert q["O"]["whole"]["distinct"] == 3912 and q["O"]["whole"]["visits"] == 4232
    assert min(q["O"]["whole"]["shards"]) == 244 and max(q["O"]["whole"]["shards"]) == 245
    assert [x[0] for x in programs["feature3", "O"]] == [0, 0, 1, 0, 0]
    assert [x[0] for x in programs["types4", "F"]] == [0, 0, 1, 0, 1]
    assert programs["feature3", "O"][0][2] is None
    memo = [None] * 8
    for i in range(8):
        assert not HERE["local"](memo, i)
    assert HERE["local"](memo, 1) and memo == [1, 6, 5, 4, 3, 2, 7, 0]
    assert not HERE["local"](memo, 8) and memo == [8, 1, 6, 5, 4, 3, 2, 7]
    assert not HERE["local"](memo, 0)


def ledger_check(programs):
    raw = (ROOT / "predictions.tsv").read_bytes()
    assert sha256(raw).hexdigest() == SEAL
    lines = list(csv.reader(raw.decode("ascii").splitlines(), delimiter="\t"))
    assert tuple(lines[0]) == HERE["HEADER"]
    cells = {}
    for phase, cap, panel, role, metric, a, b, diff in lines[1:]:
        k = phase, int(cap), role, metric
        assert k not in cells and panel == "heldout" and int(b) - int(a) == int(diff)
        cells[k] = int(a), int(b)
    assert len(cells) == 120
    reference = {
        162: ((32, 3903, 22, 3912), (1152, 2783, 1816, 2118)),
        163: ((1345, 2590, 22, 3912), (1152, 2783, 1895, 2039)),
        164: ((3288, 647, 22, 3912), (1154, 2781, 2022, 1912)),
    }
    for mib in HERE["CAPS"]:
        for j, arm in enumerate(HERE["ARMS"]):
            counts = HERE["run"](programs, mib, arm)[0]
            for role, row in counts.items():
                for i, metric in enumerate(HERE["METRICS"]):
                    for phase in ("before", "after"):
                        assert cells[phase, mib, role, metric][j] == row[i]
            a, b = counts["target"], counts["repeat"]
            assert sum(a[:2]) == 3935 and sum(b[:2]) == 3934
            assert a[1] == a[2] == a[3] and b[1] == b[2] == b[3]
            assert a[:2] + b[:2] == reference[mib][j]
            alt = HERE["run"](programs, mib, arm, "cursor_control")[0]
            assert alt["target"][1] == a[1] - 429
            if arm == "OO" and mib == 164:
                assert alt["repeat"][1] == 4
            for variant in ("spo_estimates", "both_bounds"):
                assert HERE["run"](programs, mib, arm, variant)[0] == counts


def legacy_check(programs, legacy):
    assert sha256(legacy.read_bytes()).hexdigest() == REF
    f = runpy.run_path(str(legacy))
    # Validate the different replacement representations over all short schedules.
    for size in (1, 2, 3):
        for seq in product((0, 16, 32), repeat=6):
            ring = HERE["Ring"](size)
            old = f["Clock"](size)
            h = m = v = 0
            for b in seq:
                hit, evicted = ring.touch(b)
                h += hit
                m += not hit
                v += evicted
                old.visit(b)
                assert (h, m, m, v) == old.snapshot()
                assert {k: bool(ring.bits[i]) for k, i in ring.position.items()} == old.flags

    registered, _ = f["construct"]()
    for policy in ("O", "F"):
        assert [(t, seq) for t, _, seq in programs["types4", policy]] == registered["4", policy]
    # Rebuild the changed route with the original decimal prefix ranks, positioned
    # batch loop and queue CLOCK. Only the hash scan is new to this panel.
    ids = [p + r for p in range(0, 880000, 40) for r in (0, 3, 24)]
    keys = sorted(f["PRODUCER"] + f["rank"](p) for p in ids)
    prod, _, _ = f["merge"](keys, None)
    c = f["COUNTRY"]
    registered["q", "O"] = [
        (0, None),
        (0, list(f["bounds"](f["PRODUCER"], f["END"]))),
        (1, prod),
        (0, list(f["bounds"](c, c + 121000))),
        (0, list(f["batches"](c, c + 120999, c + 121000))),
    ]
    assert [(t, seq) for t, _, seq in programs["feature3", "O"]] == registered["q", "O"]
    for mib in HERE["CAPS"]:
        for arm in HERE["ARMS"]:
            ours = HERE["run"](programs, mib, arm)[0]
            theirs = f["run"](mib, "4qq", arm, registered, "primary", None)
            assert theirs == {k: v for k, v in ours.items() if k != "all"}


def check(legacy):
    plans, geometry = HERE["streams"]()
    rank_check()
    layout_check(plans, geometry)
    ledger_check(plans)
    legacy_check(plans, legacy)
