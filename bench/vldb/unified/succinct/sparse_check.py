"""Reconstruct compact source directories from ordinary images and audit prefix costs."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import tempfile

from credit_check import SHAPES, material
from evidence import DUMPS, RESULTS, require
from joint_check import alphabet, width
from root_check import ARMS, GRANT, audit_case, control_visits, emit, keys, references
from support_check import TOP
from transport_panel import digest

PIN = "3341c408b67f340d9cfcafc45e6d45342b53b5be"
MODES = ("off", "subject", "front5", "predicate", "support")
PANEL = (*SHAPES, "wide")
ARCHIVE = RESULTS / "sparse-a72"
MASK64 = (1 << 64) - 1


def wide():
    """All 14 predicate layers. Low-prefix collisions start at layer six."""
    for s in range(8604):
        labels = {0, 1, TOP, s % 8603, *((37*s+571*j) % 8603 for j in range(1, 7))}
        for p in sorted(labels):
            yield (TOP if s == 8603 else 13*s, p, (13*s + 29*(p % 65521)) % 65521)


def fixture(graph, data):
    return list(wide()) if graph == "wide" else material(graph, data)


def samples(bits):
    """Generate the new directory from payload populations only."""
    ones = 0
    for i in range(0, len(bits), 256):
        region = bits[i:i + 256]
        word = ones << 32
        for k in range(4):
            population = int.from_bytes(region[k*64:(k+1)*64], "little").bit_count()
            if k < 3:
                word |= population << (10*k)
            ones += population
        yield struct.pack("<Q", word)


def mask_and_saving(groups, predicates, mode):
    b = width(predicates)
    mask = dict(off=0, subject=1, front5=(2 << min(b, 5))-2,
                predicate=(2 << b)-2, support=(2 << b)-1)[mode]
    net = 8*(((groups+511)//512 - (groups+2047)//2048)*mask.bit_count() - 1)
    if groups >= 1 << 32 or b > 32 or net <= 0:
        return 0, 0
    return mask, net


def checksum(data):
    value = 0xFEAD_BEEF_2734_1001
    for word, in struct.iter_unpack("<Q", data):
        value ^= word
        value = ((value << 13) | (value >> 51)) * 0x9E37_79B9_7F4A_7C15 & MASK64
    return struct.pack("<Q", value)


def convert(ordinary, build, mode):
    """Reconstruct all bytes, including the unchanged object suffix and final checksum."""
    start = 8 if ordinary[:8] == b"TLSUCC13" else 0
    magic, n, m = struct.unpack_from("<8sQQ", ordinary, start)
    require(magic == b"TLSUCC03" and bool(start) == build["projected"], (magic, start))
    require((n, m) == (build["distinct"], build["groups"]), build)
    pos = start + 24
    for expected in build["alphabet"]:
        count, pos = alphabet(ordinary, pos)
        require(count == expected, (count, expected))
    p = build["alphabet"][1]
    mask, saving = mask_and_saving(m, p, mode)
    if not mask:
        require(ordinary[-8:] == checksum(ordinary[:-8]), "invalid dense checksum")
        return ordinary
    out = bytearray(ordinary[:start] + b"TLSUCC19" + struct.pack("<Q", mask))
    out += ordinary[start+8:pos]
    for layer in range(1+width(p)):
        middle = pos + 8*((m+63)//64)
        end = middle + 8*((m+511)//512)
        bits = ordinary[pos:middle]
        out += bits
        if mask >> layer & 1:
            out += b"".join(samples(bits))
        else:
            out += ordinary[middle:end]
        pos = end
    out += ordinary[pos:-8]
    out += checksum(out)
    require(len(out)+saving == len(ordinary), mode)
    return out


def launch(args, tape, env, fp):
    try:
        proc = subprocess.run(args, input=tape, env=env, check=False, capture_output=True, timeout=240)
    except subprocess.TimeoutExpired as e:
        emit(fp, dict(timeout=e.timeout, args=list(map(str, args)),
                      stdout=(e.stdout or b"").decode(errors="replace"),
                      stderr=(e.stderr or b"").decode(errors="replace")))
        raise
    if proc.returncode or proc.stderr:
        emit(fp, dict(failure=proc.returncode, args=list(map(str, args)),
                      stdout=proc.stdout.decode(errors="replace"),
                      stderr=proc.stderr.decode(errors="replace")))
        raise RuntimeError(f"failed {args[0]}")
    return proc.stdout.splitlines()


def full(rows):
    for desc, tape in references(rows):
        if desc["feed"] == "full":
            yield desc, tape


def record(graph, data, output, builder, driver):
    rows = fixture(graph, data)
    n, subjects = len(rows), len({s for s, _, _ in rows})
    with tempfile.TemporaryDirectory() as tmp, (output/f"{graph}.jsonl").open("x") as fp:
        spo, image = (Path(tmp)/name for name in ("rows", "image"))
        spo.write_bytes(keys(rows))
        pos = keys(sorted((p, o, s) for s, p, o in rows))
        emit(fp, dict(graph=graph, pin=PIN, builder=digest(builder), driver=digest(driver),
                      spo=digest(spo), pos=sha256(pos).hexdigest()))
        dense = None
        for mode in MODES:
            args = [builder, "build", str(n), str(subjects), str(GRANT >> 20), "-", spo, image]
            env = dict(TL_SUCCINCT_RANK=mode)
            line, = launch(args, pos, env, fp)
            build = json.loads(line)
            raw = image.read_bytes()
            if mode == "off":
                dense = raw
            expected = convert(dense, build, mode)
            emit(fp, dict(mode=mode, build=build, length=len(raw), image=sha256(raw).hexdigest(),
                          reconstructed=sha256(expected).hexdigest()))
            require(raw == expected, (graph, mode))
            for desc, tape in full(rows):
                emit(fp, desc)
                prefix = "*" if desc["prefix"] is None else str(desc["prefix"])
                limits = ",".join(str(r[0]) for r in desc["goals"])
                cmd = [driver, desc["order"], image, str(n), str(GRANT), prefix, limits, "full", "proof"]
                columns = None
                for raw_line in launch(cmd, tape, {}, fp):
                    item = json.loads(raw_line)
                    if item["type"] == "visit":
                        if columns is None:
                            columns = sorted(item)
                            emit(fp, dict(columns=columns))
                        require(columns == sorted(item), item)
                        item = [item[key] for key in columns]
                    emit(fp, item)
            image.unlink()


def entries(fp):
    for line in fp:
        item = json.loads(line)
        if "columns" in item:
            columns = item["columns"]
            require(columns == sorted(set(columns)), columns)
        elif isinstance(item, list):
            yield dict(zip(columns, item, strict=True))
        else:
            yield item


def baseline(graph, header):
    if graph == "wide":
        return None, None, None
    with (RESULTS/"root-a71"/f"{graph}.jsonl").open() as prior:
        former = json.loads(next(prior))
        records = [json.loads(line) for line in prior]
        require(all(header[k] == former[k] for k in ("spo", "pos", "graph")), header)
        reads = {(order, key, n, source, policy): row
                 for (order, key, feed, n, source, policy), row in control_visits(records).items()
                 if feed == "full"}
        return former, reads, [row for row in records if "goals" in row and row["feed"] == "full"]


def build_audit(item, mode, dense):
    build = item["build"]
    mask, saving = mask_and_saving(build["groups"], build["alphabet"][1], mode)
    require(item["mode"] == mode and item["image"] == item["reconstructed"], item)
    require(len(bytes.fromhex(item["image"])) == 32, item)
    require(build["total"] == item["length"] and build["grant"] == GRANT, item)
    require(build["distinct"] == build["pos_records"] == build["spo_records"], item)
    require(sum(build[k] for k in ("navigation", "payload", "framing", "replicas")) == item["length"], item)
    expected = dense["build"].copy()
    expected["navigation"] -= saving + 8*bool(mask)
    expected["framing"] += 8*bool(mask)
    expected["total"] -= saving
    require(build == expected and (item["image"] == dense["image"]) == (mask == 0), item)
    return mask


def audit(graph, folder, data):
    with (folder/f"{graph}.jsonl").open() as fp:
        logs = entries(fp)
        header = next(logs)
        require(header["graph"] == graph and header["pin"] == PIN, header)
        require(all(len(bytes.fromhex(header[k])) == 32 for k in ("spo","pos","builder","driver")), header)
        former, control, expected = baseline(graph, header)
        if graph not in DUMPS or data:
            rows = fixture(graph, data)
            require(sha256(keys(rows)).hexdigest() == header["spo"], graph)
            require(sha256(keys(sorted((p,o,s) for s,p,o in rows))).hexdigest() == header["pos"], graph)
            reference = [desc for desc, tape in full(rows)]
            require(expected is None or expected == reference, graph)
            expected = reference
        total = 0
        work = {}
        images = {}
        results = {}
        for mode in MODES:
            item = next(logs)
            if mode == "off":
                dense = item
                if former:
                    require(all(item[k] == former[k] for k in ("length", "image", "build")), item)
            mask = build_audit(item, mode, dense)
            require(images.setdefault(mask, item["image"]) == item["image"], item)
            reads = {}
            for i in range(3):
                case = next(logs)
                require(case["feed"] == "full" and case["order"] == ("spo" if not i else "pso"), case)
                require((case["prefix"] is None) == (i != 2), case)
                if expected:
                    require(case == expected[i], case)
                total += audit_case(logs, item, case, reads, ARMS, None)
            if mode == "off":
                if former:
                    require(reads == control, ("prior work changed", graph))
            if mask in results:
                require(results[mask] == reads, (graph, mode))
            else:
                results[mask] = reads
            work[mode] = {key[:3]: row["read_bytes"] for key, row in reads.items()
                          if key[3:] == ("rank", "refund")}
            n = item["build"]["distinct"]
            totals = [reads[order, None, n, "rank", "refund"]["read_bytes"] for order in ("spo", "pso")]
            print(graph, mode, mask, item["length"], *totals, flush=True)
        require(next(logs, None) is None, graph)
        print(graph, total, "verified", flush=True)
        return work


def compare(work):
    for mode in MODES[1:]:
        changes = []
        for graph, alternatives in work.items():
            dense = alternatives["off"]
            other = alternatives[mode]
            require(other.keys() == dense.keys(), (graph, mode))
            for case, amount in dense.items():
                changes.append((other[case]/amount - 1, graph, case, amount, other[case]))
        lower = sum(delta < 0 for delta, *_ in changes)
        equal = sum(delta == 0 for delta, *_ in changes)
        print(mode, "lower/equal/higher", lower, equal, len(changes)-lower-equal,
              "worst", max(changes, key=lambda row: row[0]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("data", "builder", "driver", "output"):
        parser.add_argument(f"--{field}", type=Path)
    args = parser.parse_args()
    if args.builder or args.driver:
        if not all(vars(args).values()):
            parser.error("replay requires --data, --builder, --driver and --output")
        args.output.mkdir(exist_ok=True)
    work = {}
    for graph in PANEL:
        if args.builder:
            record(graph, args.data, args.output, args.builder, args.driver)
        work[graph] = audit(graph, args.output or ARCHIVE, args.data)
    compare(work)


if __name__ == "__main__":
    main()
