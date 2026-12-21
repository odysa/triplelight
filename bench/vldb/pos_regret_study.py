#!/usr/bin/env python3
"""Price physical POS menus under demand uncertainty and replay every witness."""
import argparse
from collections import defaultdict
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path

from pos_regret import Action, Scenarios, allocate
from verify_frames import BLOCK, windows


DATA = Path(__file__).resolve().parents[1] / "results" / "pos-regret-v1"
FILES = {
    "pos-options.csv.gz": "6af1575905a7faf316c45f52e956486b140c807dd17ac4f580a987321b8f09d3",
    "pos-options.json": "186d10007bbc69f2edfc60ce88400974298b16bc48ea166346ff7a593004231d",
}
KINDS = ("inline", "whole", "prefix", "suffix", "slice", "merged")
CAPS = (512, 1024, 2048)
HOT = (32, 128)
BURST = 8


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read_menus():
    for name, digest in FILES.items():
        require(sha256((DATA / name).read_bytes()).hexdigest() == digest, "menu digest mismatch")
    data = defaultdict(lambda: defaultdict(list))
    with gzip.open(DATA / "pos-options.csv.gz", "rt") as f:
        for row in csv.DictReader(f):
            menu = data[row["suite"], row["codec"]][int(row["block"])]
            s, b, c = (int(row[k]) for k in ("stored", "source", "calls"))
            require(row["rows"] == "256" and row["kind"] in KINDS[:-1] and 0 < s <= 6171
                    and 0 <= b <= 12342 and (b == 0) == (c == 0), "invalid action")
            menu.append(Action(row["kind"], s, s + b, c))
            if c == 2:
                joined = int(row["combined_source"])
                require(row["kind"] == "slice" and row["combined_calls"] == "1"
                        and b <= joined <= 12342, "invalid merge")
                menu.append(Action("merged", s, s + joined, 1))
    origins = Path(__file__).resolve().parents[2] / "docs" / "adaptive-frames-v1" / "sources.json"
    sources = json.loads(origins.read_bytes())
    seen = set()
    for suite in json.loads((DATA / "pos-options.json").read_bytes()):
        require(suite["status"] == "ok", "incomplete export")
        indexes = sources[suite["suite"]]["indexes"]
        require(all(suite[k + "_identity"] == indexes[k]["header_directory_sha256"] for k in ("pos", "osp")),
                "POS or OSP input drift")
        blocks = (indexes["pos"]["rows"] + BLOCK - 1) // BLOCK
        ranks = [i for part in windows(blocks, None, 1024, 1, 44) for i in part]
        require(len({r["pos_rows_sha256"] for r in suite["reports"]}) == 1, "unpaired codec inputs")
        for report in suite["reports"]:
            key = suite["suite"], report["codec"]
            require(key in data and key not in seen, "export inventory mismatch")
            seen.add(key)
            panels = data[key]
            require(sorted(panels) == ranks and report["pos_blocks"] == 1024, "incomplete panel")
            merged = 0
            for menu in panels.values():
                kinds = [KINDS.index(a.kind) for a in menu]
                require(kinds == sorted(set(kinds)) and kinds[0] == 0
                        and menu[0].calls == 0, "incomplete or reordered menu")
                merged += menu[-1].kind == "merged"
            count = sum(map(len, panels.values())) - merged
            require(merged == report["merged_options"] and count == report["representations"]
                    and count * 256 == report["verified_pos_rows"], "action count mismatch")
    require(set(data) == seen and len(seen) == 6, "missing menu panel")
    return data


def policies(game, toll):
    n = len(game.menus)
    local = [m[0] for m in game.menus]
    yield "inline", local, None
    yield "nominal", game.optimum(set())[1], None
    _, forecast = allocate(game.menus, game.cap,
                           lambda _, a: n * a.cost + game.burst * game.hot * a.requested)
    yield "uniform", forecast, None
    yield "absolute", *game.minimize((0,) * n)
    yield "excess", *game.minimize(tuple(2 * game.burst * a.requested for a in local))
    free = game.toll(0)
    yield "free", *game.minimize(free.increments_2)
    yield "priced", *game.minimize(toll.increments_2)


def one(game, ranks, tag, ledger):
    toll = game.toll()
    row = dict(panel=tag, cap=game.cap, hot=game.hot, burst=game.burst,
               price_2=toll.price_2, error_2=toll.error_2, price_probes=toll.probes, policies={})
    for name, plan, search in policies(game, toll):
        bounds = game.assess(plan, toll)
        shock = bounds.pop("shock")
        require(0 <= bounds["lower"] <= bounds["upper"]
                and 2 * bounds["lower"] >= bounds["upper_2"] - toll.error_2,
                "price certificate failed on its witness")
        record = dict(stored=sum(a.stored for a in plan), requested=sum(a.requested for a in plan),
                      calls=sum(a.calls for a in plan), **bounds)
        if search:
            record["search"] = search
        row["policies"][name] = record
        ledger.append(dict(panel=tag, cap=game.cap, hot=game.hot, policy=name,
                           choices="".join(str(KINDS.index(a.kind)) for a in plan),
                           shock=[ranks[i] for i in shock]))
    priced = row["policies"]["priced"]
    require(priced["upper_2"] == priced["search"]["score_2"] - toll.base_2
            and all(p["upper_2"] >= priced["upper_2"] for p in row["policies"].values()),
            "a control beats the claimed optimum")
    row["optimum_lower"] = max(0, (priced["upper_2"] - toll.error_2 + 1) // 2)
    row["optimum_upper"] = priced["upper"]
    row["certified_vs_nominal"] = priced["upper"] < row["policies"]["nominal"]["lower"]
    return row


def study():
    ledger, results = [], []
    for key, frames in sorted(read_menus().items()):
        ranks = sorted(frames)
        menus = [frames[i] for i in ranks]
        for k in CAPS:
            for g in HOT:
                model = Scenarios(menus, k, g, BURST)
                results.append(one(model, ranks, "-".join(key), ledger))
    data = b"".join((json.dumps(row, separators=(",", ":")) + "\n").encode() for row in ledger)
    return data, dict(witness_sha256=sha256(data).hexdigest(), cases=results)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--write-witnesses", type=Path, help="save a new gzip archive instead of checking the reference")
    args = p.parse_args()
    raw, report = study()
    if args.write_witnesses:
        with args.write_witnesses.open("xb") as f:
            f.write(gzip.compress(raw, mtime=0))
    else:
        require(gzip.decompress((DATA / "witnesses.jsonl.gz").read_bytes()) == raw, "witness drift")
    print(json.dumps(report, indent=2))
