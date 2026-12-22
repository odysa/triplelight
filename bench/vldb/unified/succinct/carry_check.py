"""Isolate the two clipped cursor directions and retain their complete work relations."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from evidence import RESULTS, require
from ordinal_check import FACTORS, audit_factors
from pivot_check import (OUT as BASE, PANEL, PIN as BUILDER, audit as controls, fixture, visits)
from root_check import GRANT, audit_case, emit, keys
from sparse_check import entries, full, launch
from transport_panel import digest

PIN = "c6ffc40ff88354d00832fce11c14e2f4f4e0f444"
OUT = RESULTS / "carry-a76"
MODES = ("off", "forward", "inverse", "both")


def record(graph, args):
    rows = fixture(graph, args.data)
    n, s = len(rows), len({row[0] for row in rows})
    with tempfile.TemporaryDirectory() as tmp, (args.output/f"{graph}.jsonl").open("x") as fp:
        spo, image = (Path(tmp)/name for name in ("rows", "image"))
        spo.write_bytes(keys(rows))
        pos = keys(sorted((p, o, s) for s, p, o in rows))
        emit(fp, dict(pin=PIN, graph=graph, source=BUILDER, builder=digest(args.builder),
                      driver=digest(args.driver), spo=digest(spo), pos=sha256(pos).hexdigest()))
        env = dict(TL_SUCCINCT_INVENTORY="mixed", TL_SUCCINCT_RANK="support",
                   TL_SUCCINCT_PIVOT="adaptive")
        cmd = [args.builder, "build", str(n), str(s), str(GRANT >> 20), "-", spo, image]
        raw, = launch(cmd, pos, env, fp)
        emit(fp, dict(build=json.loads(raw), length=image.stat().st_size, image=digest(image)))
        cases = list(full(rows))
        for mode in MODES:
            emit(fp, dict(carry=mode))
            visits(args, image, n, cases, fp, dict(TL_SUCCINCT_FOLD_CARRY=mode))


def independence(records):
    for key, row in records["off"].items():
        direction = "forward" if key[0] == "spo" else "inverse"
        other = "inverse" if direction == "forward" else "forward"
        new = records["both"][key]
        require(new == records[direction][key] and row == records[other][key], key)
        delta = row["read_bytes"] - new["read_bytes"]
        require(delta == row["source_bytes"] - new["source_bytes"] and delta >= 0, key)
        variable = {"read_bytes", "source_bytes", "probe_words", "probe_hits", "word_hits"}
        require(all(new[k] == v for k, v in row.items() if k not in variable), (key, row, new))
        if key[-2] in ("scalar", "stream"):
            require(row == new, key)


def audit(graph, folder, data):
    _, control = controls(graph, BASE, data)
    plain, reference = control["support", "off"]
    clipped, existing = control["support", "adaptive"]
    with (BASE/f"{graph}.jsonl").open() as fp:
        it = entries(fp)
        base = next(it)
        goals = [next_case for next_case in it if "goals" in next_case][:3]
    with (folder/f"{graph}.jsonl").open() as fp:
        stream = entries(fp)
        header = next(stream)
        require(header["pin"] == PIN and header["source"] == BUILDER, header)
        require(all(header[k] == base[k] for k in ("graph", "pos", "spo")), graph)
        require(all(len(bytes.fromhex(header[k])) == 32 for k in ("driver","builder")), graph)
        item = next(stream)
        require(item["image"] == clipped["image"] and item["length"] == clipped["length"], item)
        inventory = item["build"].pop("inventory")
        require(item["build"] == clipped["build"], item)
        require(inventory["peak_arrays"] <= item["build"]["array_bytes"][0], inventory)
        tables = {}
        total = 0
        for mode in MODES:
            require(next(stream) == {"carry": mode}, mode)
            table = {}
            for desc in goals:
                require(next(stream) == desc, desc)
                total += audit_case(stream, item, desc, table, FACTORS, None)
            audit_factors(table, (clipped["spec"]["half"]-1).bit_length())
            tables[mode] = table
        require(next(stream, None) is None and tables["off"] == existing, graph)
        require(total == len(tables["off"])*4, graph)
    independence(tables)
    n = plain["build"]["distinct"]
    print(graph, total, "plain/clipped/with carry")
    for order in ("spo", "pso"):
        key = order, None, n, "seeded", "refund"
        print(order, [t[key]["read_bytes"] for t in (reference, existing, tables["both"])])
    return reference, tables


def summarize(data):
    print("visits", sum(len(t["both"])*4 for _, t in data.values()))
    for policy in ("plain", "off"):
        counts = [0, 0, 0]
        worst = (0, None)
        for graph, (reference, tables) in data.items():
            previous = reference if policy == "plain" else tables["off"]
            for key, row in tables["both"].items():
                if key[-2:] != ("seeded", "refund"):
                    continue
                a, b = previous[key]["read_bytes"], row["read_bytes"]
                counts[1+(b>a)-(b<a)] += 1
                if b/a > worst[0]:
                    worst = b/a, (graph, key, a, b)
        print(policy, counts, worst)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", choices=PANEL)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--builder", type=Path)
    parser.add_argument("--driver", type=Path)
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args()
    if args.builder or args.driver:
        if not (args.builder and args.driver and args.graph):
            parser.error("recording needs one graph and both executables")
        args.output.mkdir(parents=True, exist_ok=True)
        record(args.graph, args)
    graphs = (args.graph,) if args.graph else PANEL
    summarize({g: audit(g, args.output, args.data) for g in graphs})


if __name__ == "__main__":
    main()
