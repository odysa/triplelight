#!/usr/bin/env python3
"""Project worker timings and summarize only complete, matching WDBench answers."""
import argparse
from collections import defaultdict
from pathlib import Path
from uuid import UUID

import audit_pack as evidence
from audit_pack import encoded, parse, require, uint
from prepare import FILES, digest


def load_pack(path):
    raw = path.read_bytes()
    pack = parse(raw)
    evidence.validate(pack)
    require("jena" not in pack["modes"], "use only TripleLight workers")
    return pack, digest(raw)


def extract(path, root):
    pack, identity = load_pack(path)

    def read(name):
        raw = (root / name).read_bytes()
        require(digest(raw) == pack["inputs_sha256"][name], "private ledger changed")
        return raw

    meta = parse(read("receipt.json"))
    boot = str(UUID(meta["boot"]))
    require(meta["boot"] == boot and meta["stats"] is False, "invalid host or statistics setting")
    raw = read("samples.jsonl")
    require(raw.endswith(b"\n"), "incomplete sample")
    samples = [parse(line) for line in raw.splitlines()]
    keys = evidence.ordered(pack["suite"])
    require([s["mode"] for s in samples] == [m for m in pack["modes"] for _ in keys], "mode order")
    modes = {}
    for mode, entry in pack["modes"].items():
        rows = [s for s in samples if s["mode"] == mode]
        projected = evidence.project(rows, keys, mode)
        require(evidence.same(projected["outcomes"], entry["outcomes"]) and
                projected["starts"] == entry["starts"] and meta["binaries"][mode] == entry["worker_sha256"],
                "unexpected outcomes or program")
        # Do not mistake a refusal, partial response or interrupted read
        # for the latency of a successful answer.
        modes[mode] = {s["case"]: [s["wall_ns"], s[mode + "_ns"] if s["status"] == "ok" else None]
                       for s in rows}
    result = dict(format="wdbench-latency-v1", pack_sha256=identity,
                  boot_sha256=digest(boot.encode("ascii")), modes=modes)
    validate(pack, identity, result)
    return result


def validate(pack, identity, data):
    require(data.keys() == {"format", "pack_sha256", "boot_sha256", "modes"} and
            data["format"] == "wdbench-latency-v1" and data["pack_sha256"] == identity and
            evidence.sha(data["boot_sha256"]) and list(data["modes"]) == list(pack["modes"]), "timing header")
    for m, entry in pack["modes"].items():
        attempts = data["modes"][m]
        require(isinstance(attempts, dict) and list(attempts) == list(entry["outcomes"]), "different case order")
        for key, outcome in entry["outcomes"].items():
            pair = attempts[key]
            require(isinstance(pair, list) and len(pair) == 2, "clock pair")
            wall, clock = pair
            require(uint(wall, 1), "invalid worker duration")
            if isinstance(outcome, list):
                require(uint(clock, 1) and clock <= wall, "invalid complete duration")
            else:
                require(clock is None, "partial answer timed as complete")


def distribution(ns):
    """Nearest-rank percentiles over queries. Times in the receipt stay in ns."""
    samples = sorted(ns)
    if not samples:
        return "— | — | — | —"
    summary = [samples[(p * len(samples) - 1) // 100] for p in (50, 95, 99)]
    return " | ".join(f"{x / 1e6:.3f}" for x in summary + [sum(samples)])


def report(inputs):
    keys, workers = None, {}
    for path, sidecar in inputs:
        pack, identity = load_pack(path)
        data = parse(sidecar.read_bytes())
        validate(pack, identity, data)
        config = (data["boot_sha256"], pack["suite"], pack["budgets"])
        if keys is None:
            keys = config
        require(keys == config, "different boot, suite or resource controls")
        for mode, entry in pack["modes"].items():
            require(mode not in workers, "duplicate mode")
            workers[mode] = (entry["outcomes"], data["modes"][mode])
    agreed = None
    for mode, (outcomes, samples) in workers.items():
        typed = {k: v for k, v in outcomes.items() if isinstance(v, list)}
        if agreed is not None:
            require(all(agreed[k] == typed[k] for k in agreed.keys() & typed.keys()), "typed mismatch")
            agreed = {k: v for k, v in agreed.items() if k in typed}
        else:
            agreed = typed
        print(f"{mode} submitted {len(samples):,} and typed {len(typed):,}. "
              f"All attempt wall clocks sum to {sum(v[0] for v in samples.values()) / 1e9:.3f} s.")
    require(agreed, "empty intersection")
    families = defaultdict(list)
    for k in agreed:
        families[k.split("/")[0]].append(k)
    print("\n| Mode | Complete subset | Queries | Rows | p50 ms | p95 ms | p99 ms | Sum ms |")
    print("|---|---|---:|---:|---:|---:|---:|---:|")
    for mode, (_, samples) in workers.items():
        for label, group in [("All", agreed), *((family, families[family]) for family in FILES)]:
            summary = distribution(samples[k][1] for k in group)
            n = sum(agreed[k][0] for k in group)
            print(f"| {mode} | {label} | {len(group):,} | {n:,} | {summary} |")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    project = commands.add_parser("extract")
    project.add_argument("pack", type=Path)
    project.add_argument("campaign", type=Path)
    project.add_argument("output", type=Path)
    show = commands.add_parser("report")
    show.add_argument("--run", type=Path, nargs=2, action="append", required=True, metavar=("PACK", "CLOCKS"))
    args = parser.parse_args()
    try:
        if args.command == "extract":
            data = extract(args.pack, args.campaign)
            with args.output.open("xb") as out:
                out.write(encoded(data))
        else:
            report(args.run)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        parser.error("invalid evidence or unavailable output")


if __name__ == "__main__":
    main()
