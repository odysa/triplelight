"""Charge retained packets across short and complete signed/unsigned streams."""

import argparse
import csv
from hashlib import sha256
import json
from operator import itemgetter
from pathlib import Path
import struct
import subprocess
import tempfile

from evidence import DUMPS, RESULTS, require
from fork_scan_panel import fingerprints
from moved_panel import known, policy
from support_check import BUILD, GRAPHS, TOP, fixture
from transport_panel import digest

OUT = RESULTS / "credit-a67"
CONTROL = RESULTS / "support-a66"
SHAPES = (*DUMPS, *GRAPHS, "burst")
PANELS = {
    "a67": ("off", "fixed", "credit"),
    "a68": ("off", "credit", "cached", "ranked"),
    "a69": ("off", "cached", "ranked", "prepaid", "refund"),
}
CASES = ((0, 1), (0, 31), (0, 128), (0, 1024), (0, 16384), (0, None),
         (2, 1), (2, 128), (2, 16384), (2, None), (2, "last"))


def burst():
    """One late retained group is larger than the entire packet ceiling."""
    for s in range(1025):
        for p in (0, TOP):
            if p == TOP and s % 3 == 1:
                continue
            objects = [8 + s + (2048 if p else 0)]
            if (s + p) % 3 == 0:
                objects.extend((*range(7), TOP))
            if s == 300 and p == 0:
                objects.extend(range(10_000, 90_000))
            for o in sorted(objects):
                yield TOP if s == 1024 else s, p, o


def material(graph, data):
    if graph in DUMPS:
        path = data / f"l4-pilot-{graph}" / "rows.bin"
        require(digest(path) == DUMPS[graph][1], graph)
        rows = list(struct.iter_unpack("<QQQ", path.read_bytes()))
        require(len(rows) == DUMPS[graph][0], graph)
    else:
        rows = list(burst() if graph == "burst" else fixture(graph))
    require(all(x < y for x, y in zip(rows, rows[1:])), graph)
    return rows


def make_case(rows):
    pso = sorted(rows, key=itemgetter(1, 0, 2))
    last = pso[-1][1]
    for slot, (order, limit) in enumerate(CASES):
        sample = rows if order == 0 else pso
        query = f"{slot}:{order}"
        if limit == "last":
            sample = [t for t in sample if t[1] == last]
            query += f":{last}"
        elif limit:
            sample = sample[:limit]
            query += f"/{limit}"
        yield [query, *fingerprints(sample), len({t[:2] for t in sample}), len({t[1] for t in sample})]


def build_env(graph):
    return policy(graph, "moved") if graph in DUMPS else BUILD


def record(graph, data, folder, builder, driver, panel):
    rows = material(graph, data)
    oracle = list(make_case(rows))
    with tempfile.TemporaryDirectory() as tmp:
        path, image = [Path(tmp) / f for f in ("rows", "image")]
        path.write_bytes(b"".join(struct.pack("<QQQ", *t) for t in rows))
        subprocess.run([builder, f"@{path}", str(len(rows)), "1", "build", image],
                       check=True, env=build_env(graph), stdout=subprocess.DEVNULL)
        with image.open("rb") as stream:
            require(stream.read(8) == b"TLSUCC14", graph)
        meta = dict(graph=graph, inputs=digest(path), edges=len(rows), build=build_env(graph),
                    bytes=image.stat().st_size, image=digest(image), oracle=oracle,
                    builder=digest(builder), driver=digest(driver))
        with (folder / f"{graph}.json").open("x") as stream:
            print(json.dumps(meta, sort_keys=True, indent=2), file=stream)
        with (folder / f"{graph}.csv").open("x") as stream:
            writer = None
            for mode in PANELS[panel]:
                env = dict(TL_SUCCINCT_CONTINUATION="frontier",
                           TL_SUCCINCT_FRONTIER_SOURCE="staged",
                           TL_SUCCINCT_FRONTIER_WINDOW=mode)
                run = subprocess.run([driver, image, "proof", *(case[0] for case in oracle)],
                                     text=True, capture_output=True, check=True, env=env)
                require(not run.stderr, run.stderr)
                for row in csv.DictReader(run.stdout.splitlines()):
                    row.pop("ns")
                    entry = dict(window=mode, **row)
                    if writer is None:
                        writer = csv.DictWriter(stream, entry, lineterminator="\n")
                        writer.writeheader()
                    writer.writerow(entry)
                stream.flush()


def validate(r, case, mode):
    _, n, fold, _, groups, predicates = case
    require(min(r.values()) >= 0 and r["decoded"] == r["rows"] == n, r)
    require((r["groups"], r["fold"], r["touched"]) == (groups, fold, predicates), r)
    require(r["scalar_groups"] == predicates and not r["declined"] and not r["denied"], r)
    require(0 < r["peak_bytes"] <= 64 << 20 and r["plan_reads"] <= r["read_bytes"], r)
    loaded, consumed, delivered = r["loaded"], r["consumed"], r["retained"]
    require(consumed <= min(loaded, delivered) and delivered <= n - r["direct"], r)
    require(r["windows"] <= r["window_plans"] and r["largest"] <= min(65536, loaded), r)
    if mode == "off":
        require(not (loaded or delivered or r["window_plans"]), r)
    if mode not in ("off", "fixed"):
        require(loaded - consumed <= delivered and r["largest"] <= delivered, r)
    if "/" not in case[0]:
        require(loaded == consumed, r)


def check_charge(mode, ordinary, r):
    spent = r["plan_reads"] + r["load_reads"]
    floor, redeemed = r["read_floor"], r["recovered"]
    require(r["load_reads"] <= r["load_bound"] and r["headroom"] > 0, r)
    require(redeemed <= floor <= ordinary, r)
    if mode == "prepaid":
        require(not redeemed, r)
    else:
        require(redeemed * r["retained"] == floor * r["consumed"], r)
    require(spent <= redeemed + floor // 4, r)
    require(r["read_bytes"] + redeemed <= ordinary + spent, r)
    require(4 * r["read_bytes"] <= 5 * ordinary, r)


def audit(graph, folder, data, panel):
    header = json.loads((folder / f"{graph}.json").read_text())
    require(header["graph"] == graph and header["build"] == build_env(graph), graph)
    require(header["bytes"] > 0 and len(header["oracle"]) == len(CASES), header)
    require(all(len(bytes.fromhex(header[key])) == 32 for key in ("builder", "driver", "image")), graph)
    if graph in DUMPS:
        require((header["edges"], header["inputs"]) == DUMPS[graph], graph)
        require(header["image"] == known(graph)["moved"]["sha256"], graph)
    elif graph in GRAPHS:
        prior = json.loads((CONTROL / f"{graph}.json").read_text())
        require(all(header[k] == prior[k] for k in ("inputs", "edges", "image", "bytes")), graph)
    if graph not in DUMPS or data:
        rows = material(graph, data)
        source = sha256(b"".join(struct.pack("<QQQ", *t) for t in rows)).hexdigest()
        require(header["edges"] == len(rows) and header["inputs"] == source, graph)
        require(header["oracle"] == list(make_case(rows)), graph)
    stable, baseline, original, claimed = {}, {}, {}, {}
    if panel != "a67":
        control = json.loads((OUT / f"{graph}.json").read_text())
        require(all(header[k] == control[k] for k in ("inputs", "edges", "oracle", "image", "bytes")), graph)
        with (OUT / f"{graph}.csv").open() as stream:
            for row in csv.DictReader(stream):
                original[row["window"], int(row["slot"])] = row
    with (folder / f"{graph}.csv").open() as stream:
        records = csv.DictReader(stream)
        for mode in PANELS[panel]:
            values = []
            for slot, case in enumerate(header["oracle"]):
                row = next(records)
                require(row.pop("window") == mode and row.pop("sha256") == case[3], row)
                require("ns" not in row, row)
                r = {k: int(v) for k, v in row.items()}
                require((r["slot"], r["order"]) == (slot, CASES[slot][0]), r)
                validate(r, case, mode)
                if mode == "off":
                    baseline[slot] = r["read_bytes"]
                if panel != "a67":
                    if mode in ("off", "credit"):
                        prior = original[mode, slot]
                        for key in ("read_bytes", "decoded", "sorted", "buffered", "loaded", "plan_reads"):
                            require(r[key] == int(prior[key]), (key, r))
                    if mode != "off":
                        floor = (r["retained"], r["read_floor"])
                        require(claimed.setdefault(slot, floor) == floor, r)
                        require(r["read_floor"] <= baseline[slot], r)
                    if mode == "ranked":
                        require(4 * r["plan_reads"] <= r["read_floor"], r)
                    if mode in ("prepaid", "refund"):
                        check_charge(mode, baseline[slot], r)
                common = tuple(r[k] for k in ("support_bytes", "started", "probed", "seeded", "direct"))
                require(stable.setdefault(slot, common) == common, r)
                if slot in (1, 4, 5):
                    values.append((r["read_bytes"], r["loaded"] - r["consumed"]))
            print(graph, mode, values)
        require(next(records, None) is None, "extra records")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("builder", "driver", "data", "output"):
        parser.add_argument(f"--{field}", type=Path)
    parser.add_argument("--panel", choices=PANELS, default="a67")
    args = parser.parse_args()
    if args.builder or args.driver or args.output:
        if not (args.builder and args.driver and args.data and args.output):
            parser.error("replay requires --builder --driver --data --output")
        args.output.mkdir(exist_ok=True)
    for graph in SHAPES:
        if args.output:
            record(graph, args.data, args.output, args.builder, args.driver, args.panel)
        folder = RESULTS / f"credit-{args.panel}"
        audit(graph, args.output or folder, args.data, args.panel)


if __name__ == "__main__":
    main()
