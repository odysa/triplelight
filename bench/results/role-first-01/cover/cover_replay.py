"""Replay the Cover follow-up using the First package's packets, price oracle and counters."""

import argparse
import gzip
import json
import sys
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import first_stats as stats
import replay as first
from replay import canonical, digest, require

HERE = Path(__file__).resolve().parent
REVISION = "d7a47454798bd8a4aebf3d5aac855395cb123769"
PLAN = "d13afce9ad444eb0e9258741afef40ba0e4b95f43e19da34ea6976b9ea767899"
CAPTURE = "d388826032583c11c33cf608a906e995bfe802aeb2e3679697cfc7c3998885b0"
CALLS = "e02afe16cb9ce020a966d46e4066418f6b35bfdfa58c37463349b0bd0c16f6d2"
SUMMARY = "4e8d0099763acc16c13eafb2baed4f86a072d061f95f4a578558c060770c2467"
SOURCES = {
    "trial/reach.rs": "b512e8c21fe60a7251e8a097ba67cd924527cca6a72f2564307773a28d6790ee",
    "hybrid/reach/search.rs": "8aa36d92850600728f1236bc53a4db92f8dc16d21ce415db9d9168840054bf2c",
    "hybrid/reach/mod.rs": "3d58ad5a4d932c6c6d0ab1443e5b5aa6e28ce55cf4511fa6311e52f1fa57b889",
    "hybrid/reach/factors.rs": "bfe88b38ba09053af13cad63f9e4dc50fc890bf5cfc4c04411bb962551ede15e",
    "hybrid/reach/tests/first.rs": "bec97a5317a75fc1c692f701cdaa805e40281729956a32a5d101f5b661a5ff2f",
    "trial/resources.py": "6577595c546cbdf92565be1b6d1c66997bd2c3eb83a2253f0a657955a6d94bc6",
    "hybrid/reach/memo.rs": "cebd8a936837867d65251b0207f19415e70d9d861487430d8afbdf2b14929c76",
    "hybrid/reach/witness.rs": "d0356b80f4de9d9716ea526ed0bd5e5c4b12d722868e9f8f43ef352c8ba4b748",
    "hybrid/reach/cover.rs": "077c7f3ec8695b66097a316fb225129afccc11ff358ed09751a8ec102236c53c",
    "hybrid/reach/heads.rs": "e03db694d9be3d97e146da01d91f6ef96e6174de652036bff849219efc601842",
    "hybrid/reach/row/record.rs": "e5eba6b30230364a3a63e32423dca361974ec24a0b139ff8edb7ced654a69515",
}
FILES = {
    "registry.json.gz": "298b8ca5d97d4676bf9e42a79b3205a1a98d6b5e47e973685774b354e181195b",
    "calls.jsonl.gz": "85f26ad8a9a6aeba451f32cd7fc66caf3ece1ad7febb864497e719d1d8cc9317",
    "pilot.jsonl.gz": "bf848c71bf602b43939c331572f7912efa094e484580758a78b7e5a8843217e1",
}
ARMS = ("raw", "IX", "FX", "C", "CX")
COVER = {"C": "F", "CX": "FX"}
SERIES = {"raw": "Raw", "IX": "Marks", "FX": "First", "C": "Cover", "CX": "Cover"}
PROOF = ("rows", "heads", "seeded", "promised", "improvements", "excluded", "redundant")
RATIOS = ("raw/IX", "raw/FX", "raw/C", "raw/CX", "IX/FX", "IX/CX", "FX/C", "FX/CX", "C/CX")


def load():
    def unpack(name):
        data = gzip.decompress((HERE / name).read_bytes())
        require(sha256(data).hexdigest() == FILES[name], name + " digest")
        return data

    # Read only the shared experiment inputs. No timings from First enter this comparison.
    require(sha256((first.HERE / "prices.rs").read_bytes()).hexdigest() == first.REFERENCE, "oracle source")
    base = json.loads(gzip.decompress((first.HERE / "registry.json.gz").read_bytes()))
    first.check_plan(base)
    reg = json.loads(unpack("registry.json.gz"))
    rows = [json.loads(line) for line in unpack("calls.jsonl.gz").splitlines()]
    pilot = [json.loads(line) for line in unpack("pilot.jsonl.gz").splitlines()]
    return base, reg, rows, pilot


def request(packet, arm):
    value = first.request(packet, COVER.get(arm, arm))
    if arm in COVER:
        value["projection"] = "Cover"
    return value


def registration(base, reg):
    plan, start = reg["plan"], reg["start"]
    require(digest(plan) == PLAN == start["plan"] and plan["source"] == REVISION, "plan")
    require(start["worker"] == plan["worker"] and start["script"] == plan["algorithm"], "worker or launcher")
    for key in ("control", "control_reader", "independent", "flags", "timeout_s"):
        require(plan[key] == base["plan"][key], "changed " + key)
    queries = {f"{n}.{a}.json": digest(request(q, a)) for n, q in base["packets"].items() for a in ARMS}
    require(queries == plan["queries"], "request inventory")
    slots = [
        [b, n, ARMS[int(i)]]
        for b, order in enumerate(first.ORDERS)
        for n in sorted(base["packets"], reverse=b % 2 == 0)
        for i in order
    ]
    require(slots == plan["slots"], "assignment matrix")


def check_cover(body, arm, panel, price, size, wall, where):
    require(body["projection"] == "Cover", where + " Cover projection")
    # Cover extends First's output schema. Only the projection tag differs in
    # the common fields. Validate those fields against Cover's own work price.
    common = dict(body, projection="First")
    first.check_worker(common, panel, price, COVER[arm], size, wall, where)
    counters = body["cover"]
    require(
        counters.keys() == set(PROOF)
        and all(type(v) is int and v >= 0 for v in counters.values())
        and counters["heads"] >= counters["improvements"] + counters["seeded"]
        and counters["improvements"] >= counters["promised"],
        where + " lookahead",
    )


def check_rows(base, reg, rows, pilot=False):
    slots = reg["plan"]["slots"]
    ids = (
        [i for i, (b, n, _) in enumerate(slots) if b == 0 and n in first.PILOT]
        if pilot
        else range(len(slots))
    )
    require(len(rows) == len(ids), "inventory")
    hashes = {"start.json": digest(reg["start"])}
    work = {}
    for row, i in zip(rows, ids, strict=True):
        b, n, a = slots[i]
        phase = "pilot" if pilot else "calibration" if b == 0 else "scored"
        p, w = row["process"], row["worker"]
        where = f"{phase}/{i:04d}"
        require(
            row["phase"] == phase and (p["slot"], p["block"], p["panel"], p["arm"]) == (i, b, n, a),
            where + " assignment",
        )
        require(p["status"] == "ok" and p["exit_code"] == 0, where + " process")
        panel, size = base["control"]["plan"][n], base["sizes"][n]
        price = base["prices"][n]["prices"][SERIES[a]]
        if a in COVER:
            check_cover(w, a, panel, price, size, p["wall_ns"], where)
            # The schedule and record budget are fixed even when the physical read cost changes.
            search = {k: v for k, v in w["search"].items() if k != "work"}
            state = (search, w["mass"], w["gaps"], w["first"], w["cover"])
            require(work.setdefault((b, n), state) == state, where + " learning changed search")
        else:
            require("cover" not in w, where + " unexpected lookahead")
            first.check_worker(w, panel, price, a, size, p["wall_ns"], where)
        if not pilot:
            hashes[f"{i:04d}/measurement.json"] = digest(p)
            hashes[f"{i:04d}/stdout"] = digest(w)
            hashes[f"{i:04d}/stderr"] = sha256(b"").hexdigest()
    if not pilot:
        require(digest(hashes) == CAPTURE, "capture seal")


def summarize(calls, labels):
    def good(key):
        row = calls.get(key)
        return row and row["status"] == "ok" and row["count_ns"] > 0

    included = sorted(n for n in labels if all(good((n, a, b)) for a in ARMS for b in stats.BLOCKS))
    group = dict(included=included, excluded=sorted(set(labels) - set(included)))
    if included:
        for key in (*stats.METRICS, *("cover_" + k for k in PROOF)):
            op = max if key in stats.PEAK else sum
            totals = {a: [op(calls[n, a, b][key] for n in included) for b in stats.BLOCKS] for a in ARMS}
            group[key] = {a: stats.describe(v) for a, v in totals.items()}
            group[key].update({pair: stats.paired(totals, pair) for pair in RATIOS})
    return group


def verify(base, reg, rows, pilot):
    registration(base, reg)
    check_rows(base, reg, pilot, pilot=True)
    check_rows(base, reg, rows)
    measured = []
    for row in rows:
        item = stats.normalize(row)
        counters = row["worker"].get("cover", {})
        item.update({"cover_" + k: counters.get(k, 0) for k in PROOF})
        measured.append(item)
    require(digest(measured) == CALLS, "call digest")
    panels = base["control"]["plan"]
    groups = dict(stats.populations(panels))
    groups.update({n: [n] for n in panels})
    calls = {(r["panel"], r["arm"], r["block"]): r for r in measured if r["block"]}
    summary = {label: summarize(calls, names) for label, names in groups.items()}
    require(digest(summary) == SUMMARY, "summary digest")
    return measured, summary


def diagnostics(rows, measured, summary):
    """Post hoc subsets never change the matched populations above."""
    calls = {(v["panel"], v["arm"], v["block"]): v for v in measured if v["block"]}
    groups = {}
    for name, result in summary.items():
        if "/" not in name:
            continue
        family, part = name.split("/")
        omit = part + ("-citations" if family == "ordinary" else "-collision")
        labels = result["included"]
        wins = {pair: sum(summary[n]["count_ns"][pair]["median"] > 1 for n in labels) for pair in RATIOS}
        groups[name] = dict(omitted=omit, panel_wins=wins, remaining=summarize(calls, set(labels) - {omit}))
    residuals = []
    for row in rows:
        if row["phase"] == "scored":
            p = row["process"]
            residuals.append((p["wall_ns"] / 1e9 - p["user_s"] - p["system_s"], p["slot"]))
    return dict(groups=groups, largest_wall_minus_cpu_seconds=sorted(residuals, reverse=True)[:5])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, help="optionally verify selected files at " + REVISION)
    flags = cli.add_mutually_exclusive_group()
    flags.add_argument("--json", action="store_true", help="original registered summary")
    flags.add_argument("--calls", action="store_true", help="original normalized call ledger")
    flags.add_argument("--diagnostics", action="store_true", help="post hoc exclusions and outliers")
    args = cli.parse_args()
    if args.source:
        for name, pin in SOURCES.items():
            source = args.source / "bench/vldb/unified" / name
            require(sha256(source.read_bytes()).hexdigest() == pin, name + " digest")
    base, reg, rows, pilot = load()
    measured, summary = verify(base, reg, rows, pilot)
    if args.json or args.calls:
        sys.stdout.buffer.write(canonical(summary if args.json else measured))
        return
    checks = diagnostics(rows, measured, summary)
    if args.diagnostics:
        sys.stdout.buffer.write(canonical(checks))
        return
    print("Verified 40 pilot calls, 275 calibrations and 2,750 scored calls.")
    print("Median count sums in milliseconds followed by paired ratios")
    print(f"{'population':23}", *[f"{a:>9}" for a in ARMS + RATIOS])
    for label, data in summary.items():
        if "/" in label or label.startswith(("role-alias-", "role-hub-")):
            counts = data["count_ns"]
            print(
                f"{label:23}",
                *[f"{counts[a]['median'] / 1e6:9.4f}" for a in ARMS],
                *[f"{counts[a]['median']:9.4f}" for a in RATIOS],
            )


if __name__ == "__main__":
    main()
