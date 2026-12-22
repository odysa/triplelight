"""A91. Charge subject projection across unequal owner depths against scalar and cursor probes."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile

from credit_check import material
from evidence import DUMPS, RESULTS, require
from root_check import GRANT, emit, keys
from sparse_check import launch
from transport_panel import digest

PIN = "914f85c42092ab02fde31918dde2fa9b4dc9aa9f"
ARCHIVE = RESULTS / "pipe-a91"
SYNTHETIC = ("distributed", "first", "last", "rare", "dispersed", "six", "wide")
GRAPHS = (*DUMPS, *SYNTHETIC)
MODES = ("off", "carry", "pull", "paid", "quarter")
BUILDS = {
    "plain": dict(TL_SUCCINCT_RANK="off", TL_SUCCINCT_PIVOT="off"),
    "folded": dict(TL_SUCCINCT_RANK="support", TL_SUCCINCT_PIVOT="multi"),
}
HIGH = (1 << 64) - 1
LIMITS = (1, 2, 16, 64, 256, 512, 2048, 4096, 16384)


def rows_for(graph, root):
    if graph in DUMPS:
        return material(graph, root)
    require(graph in SYNTHETIC, graph)
    # Match only two marginal fractions of the 100M packet. These generated
    # rows are not WDBench, nor a subsample or estimated timing for it.
    n, selected, hits = 250000, 19097, 7438
    take = {"rare": 1, "dispersed": 171}.get(graph, hits)
    rows = []
    for i in range(n):
        s = i * 61189 % n
        if graph in ("first", "last", "rare"):
            s = i if graph == "first" else n - 1 - i
        elif graph == "six":
            s = i % 42001
        elif graph == "wide" and i >= selected:
            s = 0 if i % 2 == 0 else (s // 255) * 255
        p = HIGH if i < selected else ((i - selected) * 7919) % 8603
        o = 0 if i < take else i + 1
        rows.append((s * 239, p, o))
    rows.sort()
    require(all(a < b for a, b in zip(rows, rows[1:])), graph)
    return rows


def lookup(rows, graph):
    if graph in SYNTHETIC:
        pairs = [(0, HIGH)]
    else:
        pairs = Counter((o, p) for _, p, o in rows)
        # Four most frequent pairs, one smallest-support pair, and a
        # negative. Ties resolve by unsigned IDs, independent of order.
        hot = sorted(pairs, key=lambda key: (-pairs[key], key))
        pairs = [*hot[:4], hot[-1], (HIGH, HIGH)]
    for o, p in pairs:
        tape = bytearray()
        for x, k, y in rows:
            if (k, y) == (p, o):
                tape.extend(struct.pack("<Q", x))
        n = len(tape)//8
        limits = [k for k in LIMITS if k < n] + [n]
        yield dict(key=[o, p], length=n, stops=limits, tape=sha256(tape).hexdigest()), tape


def record(graph, config, *, pin=PIN, flat=False, run="proof", rows=None, requests=lookup):
    if rows is None:
        rows = rows_for(graph, config.data)
    n = len(rows)
    subjects = len({s for s, _, _ in rows})
    postings = list(requests(rows, graph))
    pos = keys(sorted((p, o, s) for s, p, o in rows))
    with tempfile.TemporaryDirectory() as folder, (config.output/f"{graph}.jsonl").open("x") as fp:
        path, image = Path(folder)/"spo", Path(folder)/"image"
        path.write_bytes(keys(rows))
        emit(fp, dict(pin=pin, graph=graph, n=n, subjects=subjects, spo=digest(path),
                      pos=sha256(pos).hexdigest(), driver=digest(config.driver),
                      builder=digest(config.builder)))
        for build, env in BUILDS.items():
            if flat:
                cmd = [config.builder, f"@{path}", str(n), "1", "build", image]
                launch(cmd, b"", env, fp)
                receipt = None
            else:
                cmd = [config.builder, "build", str(n), str(subjects), str(GRANT >> 20), "-", path, image]
                result, = launch(cmd, pos, env, fp)
                receipt = json.loads(result)
            emit(fp, dict(build=build, config=env, image=digest(image), size=image.stat().st_size,
                          receipt=receipt))
            for query, tape in postings:
                emit(fp, query)
                o, p = query["key"]
                cmd = [config.driver, image, str(n), str(GRANT), str(o), str(p), str(query["length"]),
                       ",".join(map(str, query["stops"])), run]
                for raw in launch(cmd, tape, {}, fp):
                    emit(fp, json.loads(raw))
            image.unlink()


def verify(row, base, *, eligible, n, stop):
    require(row["mode"] in MODES and row["pass"] == row["cpu_ns"] == row["wall_ns"] == 0, row)
    require(row["limit"] == row["decoded"] == stop and row["sorted"] == 0, row)
    bill = row["receipt"]
    require(len(bill) == 11 and all(type(v) is int and 0 <= v <= HIGH for v in bill), row)
    active, count, scalar, paid, opened, quote, bought, charged, skipped, served, state = bill
    require(count == n and active == int(eligible) and 0 < state <= 4096, row)
    require(all(type(row[k]) is int and row[k] >= 0 for k in ("reads", "buffered")), row)
    if not active:
        require(not any(bill[2:10]), row)
        require(all(row[k] == base[k] for k in ("reads","buffered","decoded","sorted")), row)
        return
    require(scalar + served == stop and skipped <= scalar, row)
    require(opened <= 16 << 10 and opened + charged <= quote, row)
    require(bought in (0, 1) and paid + opened + charged <= row["reads"], row)
    if bought:
        require(served and (stop < n or opened + charged == quote), row)
    else:
        require(not charged and not skipped and not served, row)
    if row["mode"] == "pull":
        require(bought and not scalar and not paid, row)
    elif row["mode"] == "carry":
        require(not bought and not opened and not quote, row)
    else:
        beta = {"paid": 1, "quarter": 4}[row["mode"]]
        require(paid <= base["reads"] and (not bought or beta * quote <= paid), row)
        require(beta * (opened + charged) <= paid, row)
        require(row["reads"] <= base["reads"] + opened + charged, row)
        require(beta * row["reads"] <= (beta + 1) * base["reads"], row)
        if not bought:
            require(row["reads"] == base["reads"] + opened, row)


def supported(layout, query, mode, subjects):
    hits = query["length"]
    return (layout == "flat" and hits > 0 and mode != "off" and
            (mode in ("carry", "pull") or
             (hits != subjects and (hits < 16 or 4 * hits < subjects))))


def validate(path, layout, graph, rows, *, pin=PIN, admits=supported, checker=verify,
             methods=MODES, requests=lookup):
    source = path / layout / f"{graph}.jsonl"
    with source.open() as fp:
        stream = map(json.loads, fp)
        header = next(stream)
        n, subjects = header["n"], header["subjects"]
        require((header["pin"], header["graph"]) == (pin, graph), header)
        if graph in DUMPS:
            require((n, header["spo"]) == DUMPS[graph], header)
        identities = ("builder","driver","pos","spo")
        require(all(len(bytes.fromhex(header[k])) == 32 for k in identities), header)
        descriptions = None
        if rows is not None:
            require(n == len(rows) and subjects == len({s for s, _, _ in rows}), header)
            require(sha256(keys(rows)).hexdigest() == header["spo"], header)
            pos = sorted((p, o, s) for s, p, o in rows)
            require(sha256(keys(pos)).hexdigest() == header["pos"], header)
            descriptions = [desc for desc, _ in requests(rows, graph)]
        fixtures = {}
        builds = {}
        queries = 6 if graph in DUMPS else 1
        frozen = []
        for name, env in BUILDS.items():
            body = next(stream)
            require(body["build"] == name and body["config"] == env, body)
            require(len(bytes.fromhex(body["image"])) == 32 and body["size"] > 0, body)
            receipt = body["receipt"]
            if layout == "flat":
                require(receipt is None, body)
            else:
                require(receipt["projected"] and receipt["action"] == "build", body)
                require(receipt["total"] == body["size"] and receipt["replicas"] == 0, body)
                require(receipt["distinct"] == receipt["spo_records"] == receipt["pos_records"] == n, body)
                require(receipt["alphabet"][0] == subjects, body)
            builds[name] = body
            for i in range(queries):
                desc = next(stream)
                length, pair = desc["length"], desc["key"]
                require(0 <= length <= subjects and len(bytes.fromhex(desc["tape"])) == 32, desc)
                require(len(pair) == 2 and all(type(x) is int and 0 <= x <= HIGH for x in pair), desc)
                require(desc["stops"] == [x for x in LIMITS if x < length] + [length], desc)
                if descriptions is not None:
                    require(desc == descriptions[i], desc)
                if name == "plain":
                    frozen.append(desc)
                else:
                    require(desc == frozen[i], desc)
                require(next(stream) == dict(image=body["size"], grant=GRANT, distinct=n, key=pair,
                                             expected=length, tape_bytes=8*length), desc)
                for stop in desc["stops"]:
                    trial = {}
                    for method in methods:
                        row = next(stream)
                        require(row["mode"] == method, row)
                        trial[method] = row
                        checker(row, trial["off"], eligible=admits(layout, desc, method, subjects),
                                n=length, stop=stop)
                    fixtures[name, i, stop] = trial
        require(next(stream, None) is None, "extra receipt")
        return header, builds, frozen, fixtures

def audit(graph, folder=ARCHIVE, data=None):
    rows = rows_for(graph, data) if data is not None or graph in SYNTHETIC else None
    flat = validate(folder, "flat", graph, rows)
    stream = validate(folder, "stream", graph, rows)
    require(flat[2] == stream[2] and flat[3].keys() == stream[3].keys(), graph)
    require({k: v for k, v in flat[0].items() if k != "builder"} ==
            {k: v for k, v in stream[0].items() if k != "builder"}, graph)
    return dict(flat=flat, stream=stream)


def summarize(graph, layouts):
    for name, (_, _, descs, visits) in layouts.items():
        print(graph, name, len(visits)*len(MODES), "visits")
        for goal in ("complete", "page"):
            relevant = [v for (_,i,k),v in visits.items() if (k == descs[i]["length"]) == (goal == "complete")]
            tallies = {}
            for mode in MODES[1:]:
                pairs = [(v["off"]["reads"], v[mode]["reads"]) for v in relevant]
                tallies[mode] = (sum(a>b for a,b in pairs), sum(a<b for a,b in pairs),
                                 sum(b for _,b in pairs))
            print(goal, sum(v["off"]["reads"] for v in relevant), tallies)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", choices=GRAPHS)
    for label in ("output", "data", "stream", "flat", "driver"):
        parser.add_argument("--"+label, type=Path)
    args = parser.parse_args()
    if args.output and not all((args.data, args.stream, args.flat, args.driver)):
        parser.error("replay needs the input directory and three workers")
    for graph in (args.graph,) if args.graph else GRAPHS:
        if args.output:
            for layout in ("stream", "flat"):
                out = args.output / layout
                out.mkdir(parents=True, exist_ok=True)
                job = argparse.Namespace(data=args.data, builder=getattr(args, layout),
                                         driver=args.driver, output=out)
                record(graph, job, flat=layout == "flat")
        summarize(graph, audit(graph, args.output or ARCHIVE, args.data))


if __name__ == "__main__":
    main()
