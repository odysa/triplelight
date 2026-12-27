"""Offline replay of the ten-arm predecessor-gap experiment."""

import argparse
import gzip
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "links"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import links_replay as links
import page_models
from page_models import ARMS
from replay import canonical, digest, require
import page_sensitivity

HERE = Path(__file__).resolve().parent
REVISION = "e24c24d40fd675d78c278349b3e1c80dd48bbc5e"
WORKER = "0edf5360af891f571900ab434c88154354fc3f89bf61f1aff40ec3eda34282fa"
PLAN = "97d7096b3657373a3c92149138257f77f0f2fcda063f382c06de521c8f5c8d69"
PILOT = "5b6901726bebd4cc914acfb29373d15af8e778ddc24e85ea3719fad175314840"
PILOT_CALLS = "cc74e1c1fd553497250b620196fce16b5d35d6a86c6ea61610a3b88d6cd680f1"
CAPTURE = "930e24a122d76d2afb26d139b6f50020d5d6664937054ac5a92306b7bba9275c"
CALLS = "21a8a83eb151d786033d4ba37bec89bb923359e5d610d907835b0d5e186f502b"
SUMMARY = "1b65a75fe662fd46636d931072884760af5353e06e4b931fc7f631fb303a1127"
PRIOR_CALLS = "4f87bbd742dc4580ac3eff4057d869eea7dee73efc91de615e8c7891584b7705"
SOURCES = {
    "trial/reach.rs": "e038f860d929dc31ade86dea65fed64fbbcfe253759b5b4b48e55332baa311e3",
    "trial/resources.py": "6577595c546cbdf92565be1b6d1c66997bd2c3eb83a2253f0a657955a6d94bc6",
    "hybrid/reach/mod.rs": "3b44b7ebefa8b9c256870399852bfd1de4b40386d58375589b1b07d8396d8cce",
    "hybrid/reach/search.rs": "8aa36d92850600728f1236bc53a4db92f8dc16d21ce415db9d9168840054bf2c",
    "hybrid/reach/links.rs": "9f1007e8c5a06b826be2e239ecd49a1e1897f80ec31141f85a8f7799271e9942",
    "hybrid/reach/memo.rs": "cebd8a936837867d65251b0207f19415e70d9d861487430d8afbdf2b14929c76",
    "hybrid/reach/heads.rs": "d9319275a59eceb9a1d67dd597fe18834adb9513aec7855ebbb6f485110dc5e4",
    "hybrid/reach/row/record.rs": "26c317f83c29cac617cac45c2b123ceebe277cdd038bc9c755832b8c15136aff",
    "hybrid/reach/factors.rs": "1b6673f08a96765713e87152cfed4b21d1c729f9a8fa679ed9b5acee2aaecf4d",
    "hybrid/reach/witness.rs": "d0356b80f4de9d9716ea526ed0bd5e5c4b12d722868e9f8f43ef352c8ba4b748",
    "hybrid/reach/tests/first.rs": "bec97a5317a75fc1c692f701cdaa805e40281729956a32a5d101f5b661a5ff2f",
    "hybrid/reach/row/pause.rs": "f6c0871c7ea3ecf5cd88d69b7dcda1529d235e4bbb1accd86692d904628f76ff",
    "succinct/scan.rs": "55fecde055c0dd73536903ae57c2a3a925602ba3030249f1e1dfd7d7bfa0fbdf",
    "succinct/bits.rs": "721691f5cc91e88fe92a77dc7bc134051f36683b5abef4320e78b5155b171be1",
    "hybrid/reach/links/pages.rs": "a4c18c0617fc9714cb1bcf359b8cba6ee568dc036ea7f4f539e04ee2b50c921f"
}
FILES = {
    "registry.json.gz": "9350e8ebd1af2c3d6be85926bcb230bbc3fcd124c66ffc768d87bbffffde9d44",
    "link-model.json.gz": "e9e4f57bfd30eda1ffec182d5e9b4c29d4043dee9561fa1ffe4e835c214ac5f9",
    "single-model.json.gz": "183ca969580d44d826d49afa8643b7e207f0d13c673882eca670c10dae96e315",
    "page-model.json.gz": "920bef6474b70ee275d253d2cc9dbab6dadb19016071791e61c7e1034ef7e4fd",
    "pilot.jsonl.gz": "7f69c3dd96a46492f8feda07e5f1221fa3b0e5d49270cebadae9d9b5c59ecdd7",
    "calls.jsonl.gz": "99e3e24b50017100955370c0236145d909ce440831b8fe48f099005863776fb5"
}
RATIOS = tuple(f"{a}/{b}" for a, b in combinations(ARMS, 2))
stats = links.stats


def unpack(name):
    data = gzip.decompress((HERE / name).read_bytes())
    require(sha256(data).hexdigest() == FILES[name], name + " digest")
    return data


def load():
    # Only historical local calibration counters enter the new predictions.
    base, old_reg, old_rows, old_pilot = links.load()
    prior, _ = links.verify(base, old_reg, old_rows, old_pilot)
    require(digest(prior) == PRIOR_CALLS, "historical call ledger")
    models = [json.loads(unpack(name + "-model.json.gz")) for name in ("link", "single", "page")]
    expected = page_models.predictions(prior, base["control"]["plan"], *models)
    reg = json.loads(unpack("registry.json.gz"))
    rows = [json.loads(line) for line in unpack("calls.jsonl.gz").splitlines()]
    pilot = [json.loads(line) for line in unpack("pilot.jsonl.gz").splitlines()]
    return base, reg, rows, pilot, expected


def schedule(labels):
    # Ten balanced orders follow one fixed calibration order.
    offsets = (0, 1, -1, 2, -2, 3, -3, 4, -4, 5)
    for b in range(11):
        order = ARMS if b == 0 else tuple(ARMS[(b - 1 + i) % len(ARMS)] for i in offsets)
        for name in sorted(labels, reverse=b % 2 == 0):
            for arm in order:
                yield [b, name, arm]


def registration(base, reg):
    plan, start = reg["plan"], reg["start"]
    require(digest(plan) == PLAN == start["plan"] and plan["source"] == REVISION, "plan")
    require(start["worker"] == plan["worker"] == WORKER and start["script"] == plan["algorithm"],
            "worker or collector")
    for key in ("control", "control_reader", "independent", "flags", "timeout_s"):
        require(plan[key] == base["plan"][key], "changed " + key)
    queries = {
        f"{name}.{arm}.json": digest(links.request(packet, arm))
        for name, packet in base["packets"].items() for arm in ARMS
    }
    require(queries == plan["queries"], "request inventory")
    require(list(schedule(base["packets"])) == plan["slots"], "assignment matrix")


def normalize(row):
    item = stats.normalize(row)
    counters = row["worker"].get("links", {})
    item.update({"link_" + k: counters.get(k, 0) for k in links.LINKS})
    require(all(type(item[k]) is int and item[k] >= 0 for k in links.METRICS), "invalid metric")
    return item


def check_rows(base, reg, rows, expected, pilot=False):
    slots = reg["plan"]["slots"]
    ids = range(len(slots))
    if pilot:
        ids = [i for i, (b, n, _) in enumerate(slots) if b == 0 and n in links.first.PILOT]
    require(len(rows) == len(ids), "inventory")
    hashes = {}
    matched = {}
    ledger = []
    for row, i in zip(rows, ids, strict=True):
        b, n, arm = slots[i]
        phase = "pilot" if pilot else "calibration" if b == 0 else "scored"
        p, w = row["process"], row["worker"]
        where = f"{phase}/{i:04d}"
        require(row["phase"] == phase and (p["slot"], p["block"], p["panel"], p["arm"]) == (i, b, n, arm),
                where + " assignment")
        require(p["status"] == "ok" and p["exit_code"] == 0, where + " process")
        panel = base["control"]["plan"][n]
        price = base["prices"][n]["prices"]["First"]
        links.first.check_worker(w, panel, price, "FX", base["sizes"][n], p["wall_ns"], where)
        page_models.check(w, arm, expected[n][arm], links.LINKS, where)
        state = links.shared_work(w)
        require(matched.setdefault((b, n), state) == state, where + " matched search")
        ledger.append(normalize(row))
        hashes[f"{i:04d}/measurement.json"] = digest(p)
        hashes[f"{i:04d}/stdout"] = digest(w)
        hashes[f"{i:04d}/stderr"] = sha256(b"").hexdigest()

    # The pilot seals its normalized calls. The registered capture seals its start record.
    if pilot:
        hashes["calls.json"] = digest(ledger)
        require(hashes["calls.json"] == PILOT_CALLS and digest(hashes) == PILOT, "pilot seal")
    else:
        hashes["start.json"] = digest(reg["start"])
        require(digest(hashes) == CAPTURE and digest(ledger) == CALLS, "registered seal")
    return ledger


def summarize(calls, labels):
    def good(key):
        row = calls.get(key)
        return row and row["status"] == "ok" and row["count_ns"] > 0

    included = sorted(n for n in labels if all(good((n, a, b)) for a in ARMS for b in stats.BLOCKS))
    group = dict(included=included, excluded=sorted(set(labels) - set(included)))
    if included:
        for key in links.METRICS:
            op = max if key in links.PEAK else sum
            totals = {a: [op(calls[n, a, b][key] for n in included) for b in stats.BLOCKS] for a in ARMS}
            group[key] = {a: stats.describe(v) for a, v in totals.items()}
            group[key].update({pair: stats.paired(totals, pair) for pair in RATIOS})
    return group


def verify(base, reg, rows, pilot, expected):
    registration(base, reg)
    preliminary = check_rows(base, reg, pilot, expected, pilot=True)
    measured = check_rows(base, reg, rows, expected)
    panels = base["control"]["plan"]
    groups = dict(stats.populations(panels))
    groups.update({name: [name] for name in panels})
    calls = {(r["panel"], r["arm"], r["block"]): r for r in measured if r["block"]}
    report = {label: summarize(calls, names) for label, names in groups.items()}
    require(digest(report) == SUMMARY, "summary digest")
    return preliminary, measured, report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, help="verify selected worker sources at " + REVISION)
    flags = cli.add_mutually_exclusive_group()
    flags.add_argument("--pilot", action="store_true", help="original normalized pilot ledger")
    flags.add_argument("--calls", action="store_true", help="original normalized registered ledger")
    flags.add_argument("--json", action="store_true", help="original summary over ten scored blocks")
    flags.add_argument("--predictions", action="store_true", help="aggregate predictions by product and arm")
    flags.add_argument("--diagnostics", action="store_true", help="sensitivity, outliers and product medians")
    flags.add_argument("--losses", action="store_true", help="individual scored count losses for fill")
    args = cli.parse_args()
    if args.source:
        for name, pin in SOURCES.items():
            path = args.source / "bench/vldb/unified" / name
            require(sha256(path.read_bytes()).hexdigest() == pin, name + " digest")

    base, reg, rows, pilot, expected = load()
    preliminary, measured, report = verify(base, reg, rows, pilot, expected)
    if args.pilot:
        data = preliminary
    elif args.calls:
        data = measured
    elif args.json:
        data = report
    elif args.predictions:
        data = expected
    elif args.losses:
        data = page_sensitivity.losses(measured)
    elif args.diagnostics:
        data = page_sensitivity.diagnostics(rows, measured, report)
    else:
        print("Verified the separate 80-call pilot and all 550 calibrations and 5,500 scored calls.")
        page_sensitivity.show(report)
        return
    sys.stdout.buffer.write(canonical(data))


if __name__ == "__main__":
    main()
