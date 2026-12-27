"""Explore the first six calls in the released serial capture. No new measurements."""
import argparse
import csv
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import design as d
from design import TL, OX, require as check
import metrics
from replay import fingerprint
from startup import replay as startup

# Reuse the release fingerprints, assignment grammar, strict pairing and process reconciliation.
PINS = {
    "owned": "7612e2d829ff49714cb041281451ee78e7aa81530548c85675c6f6e2a8576fa0",
    "http": "7035fd1b0ec6fc52f92f0bf02cf897978714a215c4efbea88aaacce9af619d52",
}
OPENINGS = "8b5ecd3b5ee73df077be93875eab1174a54fe9d52059bb62778022e536b3d338"
NAMES = tuple(d.EXPLORE_KEYS)
OMIT = ("q010", "q013")


def inputs():
    data = {}
    for api, pin in PINS.items():
        check(fingerprint(ROOT / api) == pin, "changed " + api + " numerical observations")
        data[api] = d.read_inputs(ROOT / api)
    data["startup"] = startup.check(ROOT / "startup", ROOT / "owned", OPENINGS)
    return data


def captures(data):
    """Qualify each whole label before separating engine orders. Preserve the failed panel."""
    openings = {(int(r["pair"]), r["engine"]): r for r in data["startup"] if r["worker"] == "owned"}
    result = {}
    for api, interface in (("owned", "Owned"), ("http", "HTTP")):
        header, rows = data[api]
        check(header["interface"] == interface, "interface")
        pairs, _, starts = metrics.tables(header, rows)
        for name, table in (("pairs.csv", pairs), ("lifecycle.csv", starts)):
            check(d.csv_bytes(table) == d.read_bytes(ROOT / api / name), "changed " + api + " " + name)
        check(all(r["server_or_owner_ok"] and r["gate_matches"] == r["gate_calls"] for r in starts),
              "failed start or count gate")
        check(all(bool(r["strict_label"]) == (r["label"] != "Q3") for r in pairs), "strict label roster")
        explore = [r for r in rows if r["suite"] == d.EXPLORE]
        check(len(explore) == 480 and all(r["status"] == "completed" and r["elapsed_ns"] > 0 for r in explore),
              "Explore assignments")
        if api == "http":
            shapes = [r for r in rows if r["suite"] == d.SHAPE]
            check(len(shapes) == 72 and sum(r["status"] == "completed" for r in shapes) == 60, "Shapes census")
        for pair in (1, 2):
            calls = [[r for r in explore if r["engine"] == engine and r["pair"] == pair] for engine in (TL, OX)]
            clocks = [openings[pair, engine] for engine in (TL, OX)] if api == "owned" else None
            result[api, pair] = (*calls, clocks)
    return result


def charge(tl, ox, clocks, drops, complete):
    """Charge one open and only the corresponding drops. Never spread the worker residual."""
    result = dict(tl_ns=tl, ox_ns=ox, delta_ns=ox - tl, opening_delta_ns=None, destruction_delta_ns=None,
                  charged_delta_ns=None, process_delta_ns=None)
    if clocks:
        a, b = clocks
        opening = int(b["open_ns"]) - int(a["open_ns"])
        charged = ox - tl + opening + drops
        result.update(opening_delta_ns=opening, destruction_delta_ns=drops, charged_delta_ns=charged)
        if complete:
            process = int(b["process_ns"]) - int(a["process_ns"])
            check(process == charged + int(b["residual_ns"]) - int(a["residual_ns"]), "worker reconciliation")
            result["process_delta_ns"] = process
    return result


def analyze(api, pair, tl_calls, ox_calls, clocks):
    """Track per-label and scheduled prefixes independently. They meet at sweep boundaries."""
    group = dict(api=api, pair=pair)
    order, labels, prefixes = [], [], []
    tl = ox = drops = 0
    running = dict.fromkeys(NAMES, (0, 0, 0))
    for j, (a, b) in enumerate(zip(tl_calls, ox_calls, strict=True), 1):
        label, k = a["label"], a["ordinal"] + 1
        x, y = a["elapsed_ns"], b["elapsed_ns"]
        drop = (b["drop_ns"] or 0) - (a["drop_ns"] or 0)
        tl, ox, drops = tl + x, ox + y, drops + drop
        order.append(dict(**group, slot=j, label=label, k=k, **charge(tl, ox, clocks, drops, j == 120)))
        prev_tl, prev_ox, prev_drop = running[label]
        tl_q, ox_q, drop_q = prev_tl + x, prev_ox + y, prev_drop + drop
        running[label] = tl_q, ox_q, drop_q
        labels.append(dict(**group, label=label, k=k, tl_ns=tl_q, ox_ns=ox_q, delta_ns=ox_q - tl_q,
                           call_delta_ns=y - x, destruction_delta_ns=drop_q if clocks else None))

    for k in range(1, 7):
        selected = [r for r in labels if r["k"] == k]
        check(tuple(r["label"] for r in selected) == NAMES, "incomplete prefix")
        diffs = {r["label"]: r["delta_ns"] for r in selected}
        a = sum(r["tl_ns"] for r in selected)
        b = sum(r["ox_ns"] for r in selected)
        drops = sum(r["destruction_delta_ns"] or 0 for r in selected)
        costs = charge(a, b, clocks, drops, k == 6)
        check(b - a == sum(diffs.values()), "prefix accounting")
        if k in (3, 6):
            checkpoint = order[20 * k - 1]
            check(all(checkpoint[key] == val for key, val in costs.items()), "sweep totals")
        for row in selected:
            row["without_label_ns"] = b - a - row["delta_ns"]
        prefixes.append(dict(
            **group, k=k, calls_each=20 * k, **costs,
            tl_lower=sum(d > 0 for d in diffs.values()), ox_lower=sum(d < 0 for d in diffs.values()),
            tl_lower_at_k=sum(r["call_delta_ns"] > 0 for r in selected),
            without_q010_ns=b - a - diffs["q010"], without_q013_ns=b - a - diffs["q013"],
            without_both_ns=sum(d for label, d in diffs.items() if label not in OMIT)))
    return dict(prefixes=prefixes, labels=labels, order=order)


def study(data):
    return {key: analyze(*key, *values) for key, values in captures(data).items()}


def write_table(results, table):
    rows = [r for pair in results.values() for r in pair[table]]
    writer = csv.DictWriter(sys.stdout, rows[0].keys(), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


def report(results):
    def ms(x):
        return "-" if x is None else f"{x / 1e6:.3f}"

    print("Explore 480/480 per interface. Count probes passed 8/8 for Rust and 4/4 for HTTP.")
    print("HTTP Shapes 60/72 with 4/4 probes. Oxigraph Q3 failed 12 lexical checks.")
    print("All differences in ms are Oxigraph minus TripleLight (TL). Positive favors TL.")
    print("k counts calls per label. Only 3 and 6 end complete passes. First calls follow probes.")
    print("Omissions use query clocks only. Charged adds one Rust opening and selected result drops.")
    print("Worker covers the actual 120-call Rust process. No comparable endpoint closing clock.")
    for (api, pair), tables in results.items():
        rows, labels, order = (tables[k] for k in ("prefixes", "labels", "order"))
        print(f"\n{api} pair {pair}, {(TL if pair == 1 else OX)} first")
        print("k TL lower       Query     -q010     -q013     -both   Charged    Worker")
        keys = ("delta_ns", "without_q010_ns", "without_q013_ns", "without_both_ns",
                "charged_delta_ns", "process_delta_ns")
        for r in rows:
            print(f"{r['k']} {r['tl_lower']:>5}/20    " + "".join(f"{ms(r[key]):>10}" for key in keys))
        repeats = [r["call_delta_ns"] for r in labels if r["k"] > 1]
        print(f"TL lower on {sum(d > 0 for d in repeats)}/{len(repeats)} repeat calls.")
        minima = sum(min(r["delta_ns"] for r in labels if r["label"] == name) for name in NAMES)
        print(f"Minimum over one nonempty prefix per label {ms(minima)} ms.")
        lows = [r for r in labels if r["k"] == 6 and r["delta_ns"] < 0]
        check(lows, "expected observed six-call losses")
        worst = min(lows, key=lambda r: r["delta_ns"])
        print(f"Six-call losses {len(lows)}/20. Largest {worst['label']} by {ms(-worst['delta_ns'])} ms.")
        order_keys = ("delta_ns", "charged_delta_ns") if api == "owned" else ("delta_ns",)
        for key in order_keys:
            last = max((r["slot"] for r in order if r[key] <= 0), default=0)
            clock = "Query" if key == "delta_ns" else "Charged"
            check(last < 120, "expected positive final delta")
            print(f"{clock} totals in schedule order favor TL from slot {last + 1} through 120.")
    print("\nPrefixes retain the recorded cache history. These are descriptive sums of serial calls.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--table", choices=("prefixes", "labels", "order"), help="exact TSV in nanoseconds")
    args = cli.parse_args()
    results = study(inputs())
    if args.table:
        write_table(results, args.table)
    else:
        report(results)
