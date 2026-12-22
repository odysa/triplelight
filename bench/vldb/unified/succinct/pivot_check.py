"""Reconstruct clipped predicate payloads and audit all ordered prefixes."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile

from evidence import DUMPS, RESULTS, require
from joint_check import alphabet, width
from ordinal_check import FACTORS, OUT as A74, SHAPES as OLD, audit_factors, material
from root_check import GRANT, audit_case, emit, keys
from sparse_check import checksum, entries, full, launch, mask_and_saving, samples
from transport_panel import digest

PIN = "7f61a4e93785df01bee4b58162297cfac97006a6"
OUT = RESULTS / "pivot-a75"
PANEL = ("ontology", "citations", "wide", "gapped", "flat-three", "near", "bookends", "multiplicity")
ARMS = tuple((rank, pivot) for rank in ("off", "support")
             for pivot in ("off", "first", "last", "adaptive"))


def fixture(graph, data):
    if graph in OLD:
        return material(graph, data)
    if graph == "flat-three":
        return [(s, s % 3, (17*s+332) % 2053) for s in range(12289)]
    if graph == "near":
        return [(s, (s*421) % 1023, (s*379) % 4097) for s in range(6147)]
    if graph == "bookends":
        return [(s, p, (421*s+7*p) % 65537) for s in range(16384)
                for p in sorted({0, (s*631) % 8449, 8448})]
    if graph == "multiplicity":
        # One high-degree subject makes edge counts misleading.
        return sorted((s, p, o) for s in range(4100)
                      for p in sorted({0, 1, s % 5, 4})
                      for o in range(8192 if (s, p) == (2, 2) else 1))
    raise ValueError(graph)


def census(rows):
    labels = []
    previous = None
    for s, p, _ in rows:
        if (s, p) != previous:
            labels.append(p)
            previous = s, p
    histogram = Counter(labels)
    role = sorted(histogram)
    rank = {p: i for i, p in enumerate(role)}
    return [rank[p] for p in labels], [histogram[p] for p in role]


def vector(n, sparse=False):
    step = 2048 if sparse else 512
    return 8*((n+63)//64 + (n+step-1)//step)


def price(hist, rank, pivot):
    p, m = len(hist), sum(hist)
    mask, saving = mask_and_saving(m, p, rank)
    budget = vector(m)*(width(p)+1)-saving
    result = dict(half=p, start=0, active=0, pivot=None, mask=mask,
                  saving=0, delta=[0, 0, 0])
    if pivot == "off" or p < 3 or p & (p-1) == 0:
        return result
    k = 1 << (width(p)-1)
    window = 2*(p-k)
    sums = [0]
    for count in hist:
        sums.append(sums[-1] + count)
    windows = [(sums[t+window]-sums[t], t) for t in range(p-window+1)]
    active, t = {"first": windows[0], "last": windows[-1], "adaptive": min(windows)}[pivot]
    compact, _ = mask_and_saving(m, k, rank)
    price = (width(k)+1)*vector(m)+vector(active)+16
    price -= compact.bit_count()*(vector(m)-vector(m, True))
    if budget <= price:
        return result
    payload = 8*((active+63)//64 - (m+63)//64)
    header = 16-8*bool(mask)
    return dict(half=k, start=sums[t], active=active, pivot=t, mask=compact,
                saving=budget-price, delta=[payload, price-budget-payload-header, header])


def encode_plane(sequence, shift, sparse):
    bits = bytearray(8*((len(sequence)+63)//64))
    for i, code in enumerate(sequence):
        bits[i//8] |= ((code >> shift) & 1) << (i % 8)
    if sparse:
        return bits+b"".join(samples(bits))
    counts = bytearray()
    previous = 0
    for i in range(0, len(bits), 64):
        square = bits[i:i+64]
        sample = previous << 32
        for lane in range(3):
            sample |= int.from_bytes(square[:16*(lane+1)], "little").bit_count() << (10*lane)
        counts.extend(struct.pack("<Q", sample))
        previous += int.from_bytes(square, "little").bit_count()
    return bits+counts


def reassemble(plain, build, labels, spec):
    """Rebuild every predicate level using sorted low-digit suffixes as keys."""
    start = 8*build["projected"]
    magic, n, m = struct.unpack_from("<8sQQ", plain, start)
    require((magic, n, m) == (b"TLSUCC03", build["distinct"], len(labels)), magic)
    pos = start+24
    for domain in build["alphabet"]:
        cardinality, pos = alphabet(plain, pos)
        require(cardinality == domain, domain)
    mask, t = spec["mask"], spec["pivot"]
    out = bytearray(plain[:start])
    if t is not None:
        out += b"TLSUCC20"+struct.pack("<IIII", mask, t, spec["start"], spec["active"])
    elif mask:
        out += b"TLSUCC19"+struct.pack("<Q", mask)
    else:
        out += b"TLSUCC03"
    out += plain[start+8:pos]
    if mask & 1:
        payload = plain[pos:pos+8*((m+63)//64)]
        out += payload+b"".join(samples(payload))
    else:
        out += plain[pos:pos+vector(m)]
    k, p = spec["half"], build["alphabet"][1]
    if t is None:
        codes = labels
    else:
        codes = [x if x < t+p-k else x+2*k-p for x in labels]
    for d in range(width(p)):
        ordered = sorted(codes, key=lambda x: x % (1 << d))
        if t is not None and d == width(k):
            a, h = spec["start"], spec["active"]
            require(all(x < k for x in ordered[:a]), "exterior starts high")
            require(all(x >= k for x in ordered[a+h:]), "exterior ends low")
            ordered = ordered[a:a+h]
        out += encode_plane(ordered, d, bool(mask & (2 << d)))
    out += plain[pos+(1+width(p))*vector(m):-8]
    out += checksum(out)
    return out


def visits(args, image, n, cases, fp, env=None):
    fields = None
    for desc, tape in cases:
        emit(fp, desc)
        prefix = "*" if desc["prefix"] is None else str(desc["prefix"])
        limits = ",".join(str(r[0]) for r in desc["goals"])
        cmd = [args.driver, desc["order"], image, str(n), str(GRANT), prefix, limits, "full", "proof"]
        for line in launch(cmd, tape, env or {}, fp):
            row = json.loads(line)
            if row["type"] == "visit":
                if fields != sorted(row):
                    fields = sorted(row)
                    emit(fp, dict(columns=fields))
                row = [row[k] for k in fields]
            emit(fp, row)


def record(graph, args):
    rows = fixture(graph, args.data)
    labels, hist = census(rows)
    n, s = len(rows), len({row[0] for row in rows})
    with tempfile.TemporaryDirectory() as tmp, (args.output/f"{graph}.jsonl").open("x") as fp:
        spo, image = (Path(tmp)/name for name in ("rows", "image"))
        spo.write_bytes(keys(rows))
        pos = keys(sorted((p, o, s) for s, p, o in rows))
        emit(fp, dict(pin=PIN, graph=graph, builder=digest(args.builder), driver=digest(args.driver),
                      spo=digest(spo), pos=sha256(pos).hexdigest(), hist=hist))
        cases = list(full(rows))
        seen = {}
        for rank, mode in ARMS:
            cmd = [args.builder, "build", str(n), str(s), str(GRANT >> 20), "-", spo, image]
            env = dict(TL_SUCCINCT_PIVOT=mode, TL_SUCCINCT_RANK=rank)
            raw, = launch(cmd, pos, env, fp)
            body = image.read_bytes()
            if rank == mode == "off":
                plain = body
            build = json.loads(raw)
            image_sha = sha256(body).hexdigest()
            spec = price(hist, rank, mode)
            expected = reassemble(plain, build, labels, spec)
            duplicate = seen.get(image_sha)
            emit(fp, dict(rank=rank, mode=mode, build=build, length=len(body), spec=spec, image=image_sha,
                          reconstructed=sha256(expected).hexdigest(), reuse=duplicate))
            require(body == expected, (graph, rank, mode))
            if duplicate is None:
                visits(args, image, n, cases, fp)
                seen[image_sha] = [rank, mode]
            image.unlink()



def prior(graph, header):
    if graph not in OLD:
        return {}
    result = {}
    with (A74/f"{graph}.jsonl").open() as fp:
        records = entries(fp)
        old = next(records)
        require(all(header[k] == old[k] for k in ("graph", "spo", "pos")), graph)
        for row in records:
            if "build" in row:
                mode = row["mode"]
                result[mode] = row, [], {}
            elif "goals" in row:
                result[mode][1].append(row)
                key = row["order"], row["prefix"]
            elif row.get("type") == "visit":
                index = key + (row["limit"], row["source"], row["window"])
                result[mode][2][index] = {k: v for k, v in row.items() if k != "position"}
    return result


def audit(graph, folder, data):
    with (folder/f"{graph}.jsonl").open() as fp:
        records = entries(fp)
        header = next(records)
        require((header["graph"], header["pin"]) == (graph, PIN), graph)
        require(all(len(bytes.fromhex(header[k])) == 32 for k in ("spo","pos","builder","driver")), graph)
        old = prior(graph, header)
        hist = header["hist"]
        require(all(type(x) is int and x > 0 for x in hist), graph)
        expected = None
        if graph not in DUMPS or data:
            rows = fixture(graph, data)
            require(hist == census(rows)[1] and header["spo"] == sha256(keys(rows)).hexdigest(), graph)
            require(header["pos"] == sha256(keys(sorted((p,o,s) for s,p,o in rows))).hexdigest(), graph)
            expected = [desc for desc, _ in full(rows)]
        elif graph in DUMPS:
            require(header["spo"] == DUMPS[graph][1], graph)
        measured = 0
        seen = {}
        outputs = {}
        for rank, mode in ARMS:
            item = next(records)
            build = item["build"]
            require((item["rank"], item["mode"]) == (rank, mode), item)
            require(build["groups"] == sum(hist) and build["alphabet"][1] == len(hist), item)
            require(build["grant"] == GRANT and item["length"] == build["total"], item)
            require(build["total"] == sum(build[k] for k in ("payload","navigation","framing","replicas")), item)
            require(item["image"] == item["reconstructed"] and len(bytes.fromhex(item["image"])) == 32, item)
            spec = price(hist, rank, mode)
            require(item["spec"] == spec, item)
            if mode == "off":
                control = item
            else:
                other = dict(control["build"])
                for k, delta in zip(("payload","navigation","framing"), spec["delta"], strict=True):
                    other[k] += delta
                other["total"] -= spec["saving"]
                require(build == other, (item, other))
                if spec["pivot"] is None:
                    require(item["image"] == control["image"], item)
            duplicate = seen.get(item["image"])
            require(item["reuse"] == duplicate, item)
            if duplicate is None:
                table = {}
                descriptions = []
                count = 0
                for _ in range(3):
                    desc = next(records)
                    descriptions.append(desc)
                    count += audit_case(records, item, desc, table, FACTORS, None)
                if expected is None:
                    expected = descriptions
                require(descriptions == expected and count == len(table), graph)
                audit_factors(table, width(spec["half"]))
                seen[item["image"]] = [rank, mode]
                measured += count
            else:
                original, table = outputs[tuple(duplicate)]
                require(original["build"] == build, item)
            if old and mode == "off":
                historical, cases, traces = old[rank]
                require(all(item[k] == historical[k] for k in ("build","length","image")), item)
                require(expected == cases and table == traces, (graph, rank, "historical traces changed"))
            outputs[rank, mode] = item, table
        require(next(records, None) is None, graph)
        print(graph, "visits", measured, "images", len(seen), "groups", sum(hist), "predicates", len(hist))
        return measured, outputs


def summarize(dataset):
    print("total checked", sum(count for count, _ in dataset.values()))
    for graph, (_, outputs) in dataset.items():
        for rank in ("off", "support"):
            base, reference = outputs[rank, "off"]
            n = base["build"]["distinct"]
            scopes = [(order, None, limit, "seeded", "refund")
                      for order in ("spo","pso") for limit in (1, n)]
            lengths = [outputs[rank, mode][0]["length"] for mode in ("off","first","last","adaptive")]
            selected, actual = outputs[rank, "adaptive"]
            ratios = [(actual[k]["read_bytes"]/ref["read_bytes"], k)
                      for k, ref in reference.items() if k[-2:] == ("seeded","refund")]
            reads = [(reference[k]["read_bytes"], actual[k]["read_bytes"]) for k in scopes]
            delta = [sum((r > 1) - (r < 1) == d for r, _ in ratios) for d in (-1,0,1)]
            print(graph, rank, lengths, selected["spec"]["pivot"], selected["spec"]["active"],
                  reads, delta, "worst", max(ratios, key=lambda v: v[0]))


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
