"""Verify bounded unsigned source scans against independent physical key orders."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import tempfile

from credit_check import SHAPES, material
from evidence import DUMPS, RESULTS, require
from transport_panel import digest

PINS = {
    "a70": "ad406b6952b7a02d88385ac955f0266ee8b5a662",
    "a71": "a6bd208a0108f093dfa2239cfe6295a40c83c890",
}
GRANT = 64 << 20
LIMITS = (1, 31, 64, 128, 1024, 16_384)
ARMS = [(s, m) for s in ("scalar", "stream", "rank") for m in ("off", "prepaid", "refund")]
PACK = struct.Struct("<QQQ")


def keys(rows):
    out = bytearray()
    for row in rows:
        out.extend(PACK.pack(*row))
    return out


def references(rows):
    pso = sorted((p, s, o) for s, p, o in rows)
    last = pso[-1][0]
    for order, source, fixed in (("spo", rows, None), ("pso", pso, None), ("pso", pso, last)):
        matches = source if fixed is None else [t for t in source if t[0] == fixed]
        for mode in ("full", "page"):
            maximum = len(matches) if mode == "full" else min(len(matches), 1024)
            tape = keys(source if mode == "full" else matches[:maximum])
            goals = []
            for limit in sorted({maximum, *(k for k in LIMITS if k < maximum)}):
                page = matches[:limit]
                groups = len({t[:2] for t in page})
                predicates = len({t[order.index("p")] for t in page})
                goals.append([limit, groups, predicates])
            description = dict(order=order, prefix=fixed, feed=mode, hits=maximum,
                               source_sha256=sha256(tape).hexdigest(), goals=goals)
            yield description, tape


def emit(fp, item):
    print(json.dumps(item, sort_keys=True, separators=(",", ":")), file=fp, flush=True)


def launch(fp, args, tape):
    proc = subprocess.run(args, input=tape, env={}, capture_output=True, check=False, timeout=180)
    if proc.returncode or proc.stderr:
        emit(fp, dict(failure=proc.returncode, stdout=proc.stdout.decode(errors="replace"),
                      stderr=proc.stderr.decode(errors="replace")))
        raise RuntimeError(f"failed {args[0]}")
    return proc.stdout


def record(graph, data, output, builder, driver, panel):
    rows = material(graph, data)
    n, subjects = len(rows), len({s for s, _, _ in rows})
    with tempfile.TemporaryDirectory() as tmp, (output/f"{graph}.jsonl").open("x") as fp:
        spo, image = (Path(tmp)/name for name in ("rows", "image"))
        spo.write_bytes(keys(rows))
        pos = keys(sorted((p, o, s) for s, p, o in rows))
        args = [builder, "build", str(n), str(subjects), str(GRANT >> 20), "-", spo, image]
        build = json.loads(launch(fp, args, pos))
        emit(fp, dict(graph=graph, pin=PINS[panel], build=build, builder=digest(builder), driver=digest(driver),
                      spo=digest(spo), pos=sha256(pos).hexdigest(),
                      image=digest(image), length=image.stat().st_size))
        for desc, tape in references(rows):
            emit(fp, desc)
            prefix = "*" if desc["prefix"] is None else str(desc["prefix"])
            limits = ",".join(str(r[0]) for r in desc["goals"])
            cmd = [driver, desc["order"], image, str(n), str(GRANT), prefix,
                   limits, desc["feed"], "proof"]
            for line in launch(fp, cmd, tape).splitlines():
                emit(fp, json.loads(line))


def visit(row, keys_expected, source, mode, ordinary, release, *, observed=False):
    n, groups, predicates = keys_expected
    require(row["type"] == "visit" and row["pass"] == row["elapsed_ns"] == row["cpu_ns"] == 0, row)
    require(all(v >= 0 for v in row.values() if isinstance(v, int)), row)
    require(row["rows"] == row["limit"] == n and row["groups"] == groups, row)
    require(row["predicates"] == predicates and row["tracked_predicates"] <= predicates, row)
    require(row["peak_bytes"] <= release and row["source_bytes"] == ordinary["source_bytes"], row)
    require(row["source"] == source and row["window"] == mode and row["sorted"] == 0, row)
    spent = row["plan_reads"] + row["load_reads"]
    floor, recovered = row["read_floor"], row["recovered"]
    reads = ordinary["read_bytes"]
    require(0 <= recovered <= floor <= reads and spent <= recovered + floor // 4, row)
    require(row["load_reads"] <= row["load_bound"] and 4*row["read_bytes"] <= 5*reads, row)
    require(row["read_bytes"] + recovered <= reads + spent, row)
    require(row["windows"] <= row["plans"] and row["largest"] <= min(65536, row["loaded"]), row)
    require(row["consumed"] <= row["loaded"] <= 2*row["retained"], row)
    require(row["consumed"] <= row["retained"] <= n, row)
    if mode == "refund" and observed:
        require(recovered * row["retained"] <= floor * row["consumed"], row)
        require(floor - recovered <= row["read_bytes"] - row["source_bytes"] - spent, row)
    elif mode == "refund":
        require(recovered * row["retained"] == floor * row["consumed"], row)
    else:
        require(recovered == 0, row)
    if n <= 64 or mode == "off":
        require(row["read_bytes"] == reads and row["peak_bytes"] == spent == 0, row)


def control_visits(entries):
    observations = {}
    for row in entries:
        if "goals" in row:
            key = row["order"], row["prefix"], row["feed"]
        elif row.get("type") == "visit":
            observations[key + (row["limit"], row["source"], row["window"])] = {
                k: v for k, v in row.items() if k != "position"
            }
    return observations


def audit_case(entries, header, desc, full_reads, arms, prior, *, observed=False):
    first = next(entries)
    n = header["build"]["distinct"]
    whole = desc["feed"] == "full"
    fixed = desc["prefix"]
    require(first["type"] == "input" and first["full_reference"] == whole, first)
    require((first["order"], first["prefix"]) == (desc["order"], fixed), first)
    require(not first["measured"] and first["passes"] == 1, first)
    require(first["distinct"] == n and first["matching_keys"] == desc["hits"], first)
    require(first["source_bytes"] == 24*(n if whole else desc["hits"]), first)
    require(first["image_bytes"] == header["length"] and first["grant"] == GRANT, first)
    reserve = 32*desc["hits"]
    require(first["reference_reserve"] == reserve, first)
    require(first["scratch"] == GRANT - reserve - (3 << 20) - header["length"], first)
    require(all(first[k] == header["build"][k] for k in ("payload","navigation","replicas","framing")), first)
    total = peak = 0
    for i, expected in enumerate(desc["goals"]):
        rows = {}
        for j in range(len(arms)):
            row = next(entries)
            arm = arms[(i+j) % len(arms)]
            require(row["position"] == j, row)
            rows[arm] = row
        for (source, mode), row in rows.items():
            visit(row, expected, source, mode, rows[source, "off"], first["scratch"], observed=observed)
            if whole and expected[0] == desc["hits"]:
                require(row["loaded"] == row["consumed"], row)
            signature = desc["order"], fixed, expected[0], source, mode
            comparable = {k: v for k, v in row.items() if k != "position"}
            if source == "rank":
                baseline = rows["scalar", mode]
                require(row["source_bytes"] <= baseline["source_bytes"], row)
                require(row["read_bytes"] - row["source_bytes"] ==
                        baseline["read_bytes"] - baseline["source_bytes"], row)
                require(4*row["read_bytes"] <= 5*rows["scalar", "off"]["read_bytes"], row)
            elif prior is not None:
                key = desc["order"], fixed, desc["feed"], expected[0], source, mode
                require(comparable == prior.pop(key), row)
            if whole:
                full_reads[signature] = comparable
            else:
                complete = full_reads[signature]
                end = max(k[2] for k in full_reads if k[:2] == signature[:2])
                # At the exact scope boundary a full visit must continue
                # to prove emptiness. A page refuses the last callback.
                if expected[0] == end:
                    require(comparable["read_bytes"] <= complete["read_bytes"], row)
                    require(all(comparable[k] == v for k, v in complete.items()
                                if k != "read_bytes"), row)
                else:
                    require(comparable == complete, row)
            total += row["read_bytes"]
            peak = max(peak, row["peak_bytes"])
    final = next(entries)
    require(final == dict(type="verified", checks=len(desc["goals"])*len(arms),
                          elapsed_ns=0, cpu_ns=0, peak_bytes=peak, total_read_bytes=total,
                          input_bytes=header["length"]+first["source_bytes"]), final)
    return final["checks"]


def audit(graph, folder, data, panel):
    with (folder/f"{graph}.jsonl").open() as fp:
        entries = iter(json.loads(line) for line in fp)
        header = next(entries)
        build = header["build"]
        require(header["graph"] == graph and header["pin"] == PINS[panel], header)
        require(build["total"] == header["length"] and build["grant"] == GRANT, build)
        require(build["distinct"] == build["pos_records"] == build["spo_records"], build)
        require(all(len(bytes.fromhex(header[k])) == 32 for k in
                    ("spo", "pos", "builder", "driver", "image")), header)
        if graph in DUMPS:
            require((build["distinct"], header["spo"]) == DUMPS[graph], header)
        expected = None
        if graph not in DUMPS or data:
            rows = material(graph, data)
            require(sha256(keys(rows)).hexdigest() == header["spo"], graph)
            require(sha256(keys(sorted((p,o,s) for s,p,o in rows))).hexdigest() == header["pos"], graph)
            expected = references(rows)
        full_reads = {}
        prior = None
        if panel != "a70":
            with (RESULTS/"root-a70"/f"{graph}.jsonl").open() as prev:
                records = map(json.loads, prev)
                former = next(records)
                fields = ("build", "spo", "pos", "length", "image")
                require(all(header[k] == former[k] for k in fields), graph)
                prior = control_visits(records)
        arms = ARMS[:6] if panel == "a70" else ARMS
        count = 0
        for i in range(6):
            case = next(entries)
            if expected:
                require(case == next(expected)[0], case)
            require(case["order"] == ("spo" if i < 2 else "pso"), case)
            require(case["feed"] == ("full" if i % 2 == 0 else "page"), case)
            require((case["prefix"] is None) == (i < 4), case)
            count += audit_case(entries, header, case, full_reads, arms, prior)
        require(not prior and next(entries, None) is None, "missing or trailing observations")
        n = build["distinct"]
        totals = [[full_reads[(order, None, n) + arm]["read_bytes"] for arm in arms]
                  for order in ("spo", "pso")]
        print(graph, count, header["length"], build["projected"], totals, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("data", "builder", "driver", "output"):
        parser.add_argument(f"--{field}", type=Path)
    parser.add_argument("--panel", choices=PINS, default="a70")
    args = parser.parse_args()
    if args.builder or args.driver or args.output:
        if not all(vars(args).values()):
            parser.error("replay requires --data, --builder, --driver and --output")
        args.output.mkdir(exist_ok=True)
    for graph in SHAPES:
        if args.output:
            record(graph, args.data, args.output, args.builder, args.driver, args.panel)
        audit(graph, args.output or RESULTS / f"root-{args.panel}", args.data, args.panel)


if __name__ == "__main__":
    main()
