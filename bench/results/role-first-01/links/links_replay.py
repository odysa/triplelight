"""Replay the paired-position ablation using the First package's packets, price oracle and counters."""

import argparse
import gzip
import json
import sys
from hashlib import sha256
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import first_stats as stats
import replay as first
from replay import canonical, digest, require

HERE = Path(__file__).resolve().parent
REVISION = "644761583e6046c62e56e7c1f57e4cecd9036056"
WORKER = "33072356c3575240829cbda722de3ab9fa5d3a30786d1ff8eb5d4f3e6bdd0501"
PLAN = "4be6f29dfdd2d5e924446e723c94eb037f84df9723ff19f5d72ee308341f892b"
CAPTURE = "9f854d8f05acbeb697cd8e80bc5a7ba083b1ce6e930a62903aa7d91acd2c1a30"
CALLS = "4f87bbd742dc4580ac3eff4057d869eea7dee73efc91de615e8c7891584b7705"
SUMMARY = "ae7b7625b35db417e471e7f2289a6d36b99dec98d9bee959fbe3bc52fe1285c5"
SOURCES = {
    "trial/reach.rs": "36388cacbbcc2eff306d3be5fd6a5007e30f65ab1c8ca7d3dc713d2af536b243",
    "trial/resources.py": "6577595c546cbdf92565be1b6d1c66997bd2c3eb83a2253f0a657955a6d94bc6",
    "hybrid/reach/mod.rs": "3b44b7ebefa8b9c256870399852bfd1de4b40386d58375589b1b07d8396d8cce",
    "hybrid/reach/search.rs": "8aa36d92850600728f1236bc53a4db92f8dc16d21ce415db9d9168840054bf2c",
    "hybrid/reach/links.rs": "b422fd3a05c044322111a336dba8c89ef9696e20524392fe29855882293310a7",
    "hybrid/reach/memo.rs": "cebd8a936837867d65251b0207f19415e70d9d861487430d8afbdf2b14929c76",
    "hybrid/reach/heads.rs": "7430f476ad3f21a8731a84c9eff4bf879736db22e9ebf864e636dd8574e52d14",
    "hybrid/reach/row/record.rs": "26c317f83c29cac617cac45c2b123ceebe277cdd038bc9c755832b8c15136aff",
    "hybrid/reach/factors.rs": "1b6673f08a96765713e87152cfed4b21d1c729f9a8fa679ed9b5acee2aaecf4d",
    "hybrid/reach/witness.rs": "d0356b80f4de9d9716ea526ed0bd5e5c4b12d722868e9f8f43ef352c8ba4b748",
    "hybrid/reach/tests/first.rs": "bec97a5317a75fc1c692f701cdaa805e40281729956a32a5d101f5b661a5ff2f",
    "hybrid/reach/row/pause.rs": "f6c0871c7ea3ecf5cd88d69b7dcda1529d235e4bbb1accd86692d904628f76ff",
    "succinct/scan.rs": "55fecde055c0dd73536903ae57c2a3a925602ba3030249f1e1dfd7d7bfa0fbdf",
    "succinct/bits.rs": "721691f5cc91e88fe92a77dc7bc134051f36683b5abef4320e78b5155b171be1",
}
FILES = {
    "registry.json.gz": "15046fb79530b269553249fc6d8024d05452012b3b746864d2ca3738b77ace6c",
    "pilot.jsonl.gz": "5f6b259776a0e3c003947d5f84f18495620f463e8fc05dea01b125e8ebc4c0ed",
    "calls.jsonl.gz": "c7a84811d837bb6fb54449be3fcfedbecf3828787df2c7050b40ab2a527abe03",
}
ARMS = ("FX", "local", "both", "empty", "delayed")
LINKS = (
    "lookups",
    "hits",
    "inverse_hits",
    "installed",
    "seeded",
    "replaced",
    "skipped",
    "refused",
    "payload_bytes",
    "capacity_bytes",
)
METRICS = (*stats.METRICS, *("link_" + k for k in LINKS))
PEAK = stats.PEAK | {"link_payload_bytes", "link_capacity_bytes"}
RATIOS = tuple(f"{left}/{right}" for left, right in combinations(ARMS, 2))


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
    value = first.request(packet, "FX")
    if arm != "FX":
        value["routes"] = [arm, first.LIMIT]
    return value


def registration(base, reg):
    plan, start = reg["plan"], reg["start"]
    require(digest(plan) == PLAN == start["plan"] and plan["source"] == REVISION, "plan")
    require(
        start["worker"] == plan["worker"] == WORKER and start["script"] == plan["algorithm"],
        "worker or launcher",
    )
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


def check_links(w, arm, where):
    """Check the observed link accounting, including declined writes and the delayed prefix."""
    search = w["search"]
    positions = search["positions"]
    require(type(positions) is int and positions >= 0, where + " positions")
    require(("links" in w) == (arm != "FX") and "cover" not in w, where + " policy")
    links = w.get("links", {})
    if arm != "FX":
        require(
            set(links) == set(LINKS) | {"requested"} and links["requested"] == [arm, first.LIMIT],
            where + " link fields",
        )
        require(all(type(links[k]) is int and links[k] >= 0 for k in LINKS), where + " counter")
        # Every eligible position had a live table in this capture.
        due = max(0, positions - (1024 if arm == "delayed" else 0))
        require(links["inverse_hits"] <= links["hits"] <= links["lookups"] == due, where + " lookups")
        require(
            links["payload_bytes"] <= links["capacity_bytes"] <= first.LIMIT
            and bool(links["payload_bytes"]) == bool(due),
            where + " link memory",
        )
        misses = due - links["hits"]
        installed, seeded = links["installed"], links["seeded"]
        skipped = links["skipped"]
        require(
            0 <= installed - seeded <= misses
            and links["replaced"] <= installed
            and seeded + skipped <= misses,
            where + " installs",
        )
        require(
            installed + skipped + links["refused"] == misses * (1 if arm == "local" else 2), where + " stores"
        )
        require(not skipped or arm == "empty", where + " policy skip")
        if arm == "local":
            require(not links["inverse_hits"] and not seeded, where + " local inverse")
    decoded = search["work"]["decoded"]
    require(
        type(decoded) is int and decoded >= 0 and decoded + links.get("hits", 0) == positions,
        where + " decoded positions",
    )


def shared_work(worker):
    """All arms traverse equal numbers of positions. Only a hit pays for an omitted decode."""
    search = worker["search"]
    work = dict(search["work"])
    del work["read_bytes"]
    work["decoded"] += worker.get("links", {}).get("hits", 0)
    # The number of witness probes can vary even at fixed logical event counts.
    table = {k: v for k, v in worker["tables"].items() if k != "meeting_probes"}
    return (
        dict(search, work=work),
        table,
        worker["selection"],
        worker["mass"],
        worker["gaps"],
        worker["first"],
        worker["learning"],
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
        price = base["prices"][n]["prices"]["First"]
        first.check_worker(w, panel, price, "FX", size, p["wall_ns"], where)
        check_links(w, a, where)
        state = shared_work(w)
        require(work.setdefault((b, n), state) == state, where + " matched search")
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
        for key in METRICS:
            op = max if key in PEAK else sum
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
        counters = row["worker"].get("links", {})
        item.update({"link_" + k: counters.get(k, 0) for k in LINKS})
        require(all(type(item[k]) is int and item[k] >= 0 for k in METRICS), "invalid metric")
        measured.append(item)
    require(digest(measured) == CALLS, "call digest")
    panels = base["control"]["plan"]
    groups = dict(stats.populations(panels))
    groups.update({n: [n] for n in panels})
    calls = {(r["panel"], r["arm"], r["block"]): r for r in measured if r["block"]}
    summary = {label: summarize(calls, names) for label, names in groups.items()}
    require(digest(summary) == SUMMARY, "summary digest")
    return measured, summary


def position_log(rows):
    """Separate from the registered call ledger, which omitted the raw position counter."""
    for row in rows:
        p, w = row["process"], row["worker"]
        search, links = w["search"], w.get("links", {})
        direct = links.get("hits", 0) - links.get("inverse_hits", 0)
        yield dict(
            phase=row["phase"],
            slot=p["slot"],
            panel=p["panel"],
            block=p["block"],
            arm=p["arm"],
            positions=search["positions"],
            seeks=search["seeks"],
            decoded=search["work"]["decoded"],
            same_side_hits=direct,
            links=links,
            tables=w["tables"],
        )


def diagnostics(rows, measured, summary):
    """Post hoc subsets never change the registered estimates."""
    calls = {(v["panel"], v["arm"], v["block"]): v for v in measured if v["block"]}
    residuals = []
    for item in rows:
        if item["phase"] == "scored":
            p = item["process"]
            residuals.append((p["wall_ns"] / 1e9 - p["user_s"] - p["system_s"], p["slot"]))
    residuals.sort(reverse=True)
    block = measured[residuals[0][1]]["block"]
    groups = {}
    for name, result in summary.items():
        if "/" not in name:
            continue
        family, part = name.split("/")
        omit = part + ("-citations" if family == "ordinary" else "-collision")
        labels = result["included"]
        wins = {pair: sum(summary[n]["count_ns"][pair]["median"] > 1 for n in labels) for pair in RATIOS}
        shares = {
            a: stats.describe(
                [
                    x / total
                    for x, total in zip(
                        summary[omit]["count_ns"][a]["blocks"], result["count_ns"][a]["blocks"], strict=True
                    )
                ]
            )
            for a in ARMS
        }
        positions = [
            sum(rows[calls[n, "FX", b]["slot"]]["worker"]["search"]["positions"] for n in labels)
            for b in stats.BLOCKS
        ]
        removed = {
            pair: stats.describe(
                [x for i, x in enumerate(result["count_ns"][pair]["blocks"], 1) if i != block]
            )
            for pair in RATIOS
        }
        variations = [
            [n, b]
            for n in labels
            for b in stats.BLOCKS
            if len({calls[n, a, b]["meeting_probes"] for a in ARMS}) > 1
        ]
        groups[name] = dict(
            omitted=omit,
            omitted_count_share=shares,
            panel_wins=wins,
            remaining=summarize(calls, set(labels) - {omit}),
            positions=positions,
            varying_meeting_probes=variations,
            without_block=removed,
        )
    return dict(groups=groups, largest_wall_minus_cpu_seconds=residuals[:5], omitted_block=block)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, help="optionally verify selected files at " + REVISION)
    flags = cli.add_mutually_exclusive_group()
    flags.add_argument("--json", action="store_true", help="original registered summary")
    flags.add_argument("--calls", action="store_true", help="original normalized call ledger")
    flags.add_argument("--diagnostics", action="store_true", help="post hoc exclusions and outliers")
    flags.add_argument(
        "--positions", action="store_true", help="position and table counters including the pilot"
    )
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
    if args.positions:
        sys.stdout.buffer.write(canonical(list(position_log(pilot + rows))))
        return
    if args.diagnostics:
        sys.stdout.buffer.write(canonical(diagnostics(rows, measured, summary)))
        return
    print("Verified 40 pilot calls, 275 calibrations and 2,750 scored calls.")
    print("Median count sums in milliseconds followed by paired ratios")
    print(f"{'population':23}", *[f"{a:>14}" for a in ARMS + RATIOS])
    for label, data in summary.items():
        if "/" in label or label.startswith(("role-alias-", "role-hub-")):
            counts = data["count_ns"]
            print(
                f"{label:23}",
                *[f"{counts[a]['median'] / 1e6:14.4f}" for a in ARMS],
                *[f"{counts[a]['median']:14.4f}" for a in RATIOS],
            )


if __name__ == "__main__":
    main()
