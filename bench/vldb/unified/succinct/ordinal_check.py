"""Compare ordinal continuation, paid inverse probes and their combination."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from evidence import DUMPS, RESULTS, require
from root_check import ARMS, GRANT, audit_case, emit, keys
from sparse_check import ARCHIVE as CONTROL, PANEL, entries, fixture, full, launch
from transport_panel import digest

PIN = "0c5c02d82748157f15ff42c66483c5894fd77229"
BUILDER = "5deedcf86fe0dd092286578a078c66d7c22bd005"
OUT = RESULTS / "ordinal-a74"
EXTRA = ("ordinal", "probe", "combined", "seeded")
WINDOWS = ("off", "prepaid", "refund")
FACTORS = [*ARMS, *((source, window) for source in EXTRA for window in WINDOWS)]
MODES = ("off", "support")
INITIAL = (*PANEL, "short", "gapped")
SUPPLEMENT = ("late", "scatter")
SHAPES = (*INITIAL, *SUPPLEMENT)


def material(graph, data):
    if graph == "late":
        # Ten adjacent hits can pay for a fruitless search of the gap.
        return [(s,p,s) for s in range(4097) for p in (0,1) if p == 0 or s < 10 or s == 4096]
    if graph == "scatter":
        # Eight groups of eight scattered objects per predicate.
        return sorted((s, (997*s+k)%2048, (3571*s+23857*k+58237*j)%65521)
                      for s in range(2048) for k in range(8) for j in range(8))
    if graph == "short":
        # Every predicate has exactly 64 objects, preventing a single
        # independently reset PSO stream from funding a packet.
        return [(s, 31*s % 128, 317*s % 65537) for s in range(8192)]
    if graph == "gapped":
        # Alternating clusters of one-bit hits and empty payload words.
        rows = []
        for s in range(32_777):
            for p in sorted({0, 1 + (s % 127), 128 + (s//513) % 11}):
                rows.append((s, p, (s*193+931*p) % 32771))
        return rows
    return fixture(graph, data)


def record(graph, args):
    rows = material(graph, args.data)
    n, domain = len(rows), len({s for s, _, _ in rows})
    with tempfile.TemporaryDirectory() as tmp, (args.output/f"{graph}.jsonl").open("x") as fp:
        spo, image = (Path(tmp)/name for name in ("rows", "image"))
        spo.write_bytes(keys(rows))
        pos = keys(sorted((p, o, s) for s,p,o in rows))
        emit(fp, dict(graph=graph, pin=PIN, construction=BUILDER, driver=digest(args.driver),
                      builder=digest(args.builder), spo=digest(spo), pos=sha256(pos).hexdigest()))
        for mode in MODES:
            cmd = [args.builder, "build", str(n), str(domain), str(GRANT >> 20), "-", spo, image]
            raw, = launch(cmd, pos, dict(TL_SUCCINCT_RANK=mode), fp)
            emit(fp, dict(mode=mode, build=json.loads(raw), image=digest(image), length=image.stat().st_size))
            for desc, tape in full(rows):
                emit(fp, desc)
                prefix = "*" if desc["prefix"] is None else str(desc["prefix"])
                limits = ",".join(str(r[0]) for r in desc["goals"])
                cmd = [args.driver, desc["order"], image, str(n), str(GRANT), prefix, limits, "full", "proof"]
                columns = None
                for line in launch(cmd, tape, {}, fp):
                    row = json.loads(line)
                    if row["type"] == "visit":
                        fields = sorted(row)
                        if fields != columns:
                            emit(fp, dict(columns=fields))
                            columns = fields
                        row = [row[k] for k in fields]
                    emit(fp, row)
            image.unlink()


def controls(graph, header):
    with (CONTROL/f"{graph}.jsonl").open() as fp:
        records = entries(fp)
        previous = next(records)
        require(all(previous[k] == header[k] for k in ("graph","pos","spo")), graph)
        saved = {}
        for row in records:
            if "build" in row:
                mode = row["mode"]
                saved[mode] = (row, [], {})
            elif "goals" in row:
                saved[mode][1].append(row)
                key = row["order"], row["prefix"]
            elif row.get("type") == "visit":
                r = {k:v for k,v in row.items() if k != "position"}
                saved[mode][2][key + (r["limit"], r["source"], r["window"])] = r
    return saved


def audit_factors(table, bits):
    for key, row in table.items():
        order, fixed, limit, source, mode = key
        if source not in EXTRA:
            continue
        scalar = table[order, fixed, limit, "scalar", mode]
        plain = table[order, fixed, limit, "scalar", "off"]
        whole = order == "pso" and fixed is None and source != "probe"
        require(row["continuous"] == int(whole), row)
        require(row["shared_slots"] == int(whole and row["tracked_predicates"] > 0), row)
        seed = max(0,bits-1) if whole and source == "seeded" else 0
        require(row["initial_words"] == seed, row)
        hits, probes = row["probe_hits"], row["probe_words"]
        require(hits <= probes <= seed + 2*(row["word_hits"] + hits), row)
        if source == "ordinal":
            require(probes + row["word_hits"] == 0, row)
        require(row["source_bytes"] <= scalar["source_bytes"], row)
        require(4*row["read_bytes"] <= 5*plain["read_bytes"], row)
        # Source selection must not change the independently budgeted
        # object stream, except for explicit joining of adjacent spans.
        base = table[order, fixed, limit, "ordinal" if whole else "rank", mode]
        require(row["read_bytes"] - row["source_bytes"] == base["read_bytes"] - base["source_bytes"], row)
        for field in ("read_floor","recovered","loaded","consumed","load_reads","plan_reads","peak_bytes"):
            require(row[field] == base[field], (field, row))
        if not whole:
            paired = "rank" if source == "ordinal" else "probe"
            require(row["read_bytes"] == table[order,fixed,limit,paired,mode]["read_bytes"], row)


def audit(graph, folder, data):
    with (folder/f"{graph}.jsonl").open() as fp:
        records = entries(fp)
        header = next(records)
        require((header["graph"],header["pin"],header["construction"]) == (graph,PIN,BUILDER), header)
        require(all(len(bytes.fromhex(header[k])) == 32 for k in ("spo","pos","builder","driver")), header)
        prior = controls(graph, header) if graph in PANEL else {}
        expected = None
        if graph not in DUMPS or data:
            rows = material(graph, data)
            require(sha256(keys(rows)).hexdigest() == header["spo"], graph)
            require(sha256(keys(sorted((p,o,s) for s,p,o in rows))).hexdigest() == header["pos"], graph)
            expected = [desc for desc, _ in full(rows)]
        outputs = {}
        for mode in MODES:
            item = next(records)
            require(item["mode"] == mode and item["length"] == item["build"]["total"], item)
            require(item["build"]["grant"] == GRANT and len(bytes.fromhex(item["image"])) == 32, item)
            if prior:
                previous, cases, baseline = prior[mode]
                require(all(previous[k] == item[k] for k in ("build","length","image")), graph)
            table = {}
            count = 0
            for i in range(3):
                desc = next(records)
                if prior:
                    require(desc == cases[i], desc)
                if expected:
                    require(desc == expected[i], desc)
                count += audit_case(records, item, desc, table, FACTORS, None)
            if prior:
                require({k:v for k,v in table.items() if k[3] not in EXTRA} == baseline,
                        (graph, mode, "historical traces changed"))
            audit_factors(table, (item["build"]["alphabet"][1]-1).bit_length())
            require(count == len(table), count)
            outputs[mode] = table
            n = item["build"]["distinct"]
            totals = [table["pso",None,n,name,"refund"]["read_bytes"] for name in ("rank",*EXTRA)]
            print(graph, mode, count, item["length"], totals, flush=True)
        require(next(records,None) is None, graph)
        return outputs


def summaries(all_data):
    for before, after in [("off","off"), ("support","support"), ("off","support")]:
        for variant in EXTRA:
            changes = []
            for graph in PANEL:
                records = all_data[graph]
                for signature, row in records[after].items():
                    order, fixed, limit, source, window = signature
                    if source != variant or window != "refund":
                        continue
                    base = records[before][order,fixed,limit,"rank","refund"]["read_bytes"]
                    changes.append((row["read_bytes"]/base-1,graph,order,fixed,limit,base,row["read_bytes"]))
            less = sum(t[0]<0 for t in changes)
            equal = sum(t[0]==0 for t in changes)
            print(before, after, variant, "lower/equal/higher", less, equal, len(changes)-less-equal,
                  "worst", max(changes,key=lambda v: v[0]), "best", min(changes,key=lambda v: v[0]))
    for graph in SUPPLEMENT:
        for mode in MODES:
            rows = all_data[graph][mode]
            fixed, n = (1, 11) if graph == "late" else (None, 131072)
            for arm in ("rank", "seeded"):
                row = rows["pso",fixed,n,arm,"refund"]
                print(graph, mode, arm, {k:row.get(k,0) for k in
                       ("read_bytes","source_bytes","windows","probe_words","probe_hits")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("builder","driver","output","data"):
        parser.add_argument("--"+field, type=Path)
    args = parser.parse_args()
    if args.builder or args.driver:
        if not all(vars(args).values()):
            parser.error("recording requires --data --builder --driver --output")
        args.output.mkdir(exist_ok=True)
    tables = {}
    for graph in SHAPES:
        if args.builder:
            record(graph, args)
        tables[graph] = audit(graph, args.output or OUT, args.data)
    summaries(tables)


if __name__ == "__main__":
    main()
