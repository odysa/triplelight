"""Rebuild every terminal offset independently of the matrix digit schedule."""
import argparse
import csv
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import tempfile

from band_score import ceiling, words
from evidence import DUMPS, RESULTS, assemble, choices, quotient_env, read, require

FIELDS = ("graph", "shift", "residual", "subjects", "po_rows", "drops", "last",
          "bits", "upper", "copied", "header", "sequence_sha256", "image_sha256")
SHIFTS = (1, 3, 5, 8)


def terminal(rows, selected):
    frequencies = Counter(o for _, _, o in rows)
    predicates = defaultdict(set)
    for _, p, o in rows:
        predicates[o].add(p)
    blocked = set()
    remaining = selected
    for o in sorted(frequencies, key=lambda x: (-frequencies[x], x)):
        if not remaining:
            break
        blocked.add(o)
        remaining -= len(predicates[o])
        require(remaining >= 0, "incomplete label")
    width = (len(frequencies) - 1).bit_length()
    order = {o: int(format(i, f"0{width}b")[::-1], 2) for i, o in enumerate(sorted(frequencies))}
    subjects = {s: i for i, s in enumerate(sorted({s for s, _, o in rows if o not in blocked}))}
    pairs = sum(len(values) for o, values in predicates.items() if o not in blocked)
    ranked = sorted((order[o], p, subjects[s]) for s, p, o in rows if o not in blocked)
    return [s for _, _, s in ranked], len(subjects), pairs


def price(n, universe, drops, last):
    bits = (universe - 1).bit_length()
    raw = 8 * ceiling(n * bits, 64)
    maximum = drops * universe + last
    best = min((16 + 8 * (ceiling(n * b, 64) + words(n + (maximum >> b))), b)
               for b in range(bits))
    if raw <= best[0]:
        return bits, 0, raw, 16
    cost, low = best
    return low, n + (maximum >> low), cost - 16, 32


def positions(raw):
    for i, (word,) in enumerate(struct.iter_unpack("<Q", raw)):
        while word:
            yield i * 64 + (word & -word).bit_length() - 1
            word &= word - 1


def verify(data, values, universe, shift, shape):
    bits, upper, copied, header = shape
    magic, config = struct.unpack_from("<8sQ", data)
    require(magic == b"TLSUCC09" and config == shift + (256 if upper else 0), "configuration")
    start = len(data) - 8 - copied
    if upper:
        require(struct.unpack_from("<QQ", data, start - 16) == (bits, upper), "split")
        high = positions(data[start:start + 8 * ceiling(upper, 64)])
        start += 8 * words(upper)
    raw = data[start:-8]
    require(len(raw) == 8 * ceiling(bits * len(values), 64), "low size")
    mask = (1 << bits) - 1
    for i, expected in enumerate(values):
        offset, shift_in_word = divmod(i * bits, 8)
        low = (int.from_bytes(raw[offset:offset + 8], "little") >> shift_in_word) & mask
        lifted = ((next(high) - i) << bits) | low if upper else low
        require(lifted % universe == expected, ("quotient", i))
    if upper:
        require(next(high, None) is None, "extra upper bits")
    require(header == (32 if upper else 16), "header")


def record(data, output):
    with tempfile.TemporaryDirectory() as temp, output.open("x") as out:
        builder = assemble(Path(temp), "a24-1", "citations")
        image = Path(temp) / "image"
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(FIELDS)
        for graph, (n, digest) in DUMPS.items():
            source = data / f"l4-pilot-{graph}/rows.bin"
            payload = source.read_bytes()
            require(sha256(payload).hexdigest() == digest, graph)
            rows = list(struct.iter_unpack("<QQQ", payload))
            require(len(rows) == n and all(x < y for x, y in zip(rows, rows[1:])), graph)
            plan = next(r for r in choices(RESULTS / "a20-0" / f"{graph}.csv") if r["selected"])
            owners, subjects, pairs = terminal(rows, plan["rows"])
            require(len(owners) == plan["residual"], graph)
            for shift in SHIFTS:
                universe = ceiling(subjects, 1 << shift)
                q = [s >> shift for s in owners]
                drops = sum(x > y for x, y in zip(q, q[1:]))
                shape = price(len(owners), universe, drops, q[-1])
                env = quotient_env(str(shift)) | {"TL_SUCCINCT_PHASE": "ef"}
                subprocess.run([builder, f"@{source}", str(n), "1", "build", image], check=True,
                               env=env, stdout=subprocess.DEVNULL)
                raw = image.read_bytes()
                image.unlink()
                verify(raw, q, universe, shift, shape)
                sequence = sha256(struct.pack(f"<{len(q)}I", *q)).hexdigest()
                writer.writerow((graph, shift, len(q), subjects, pairs, drops, q[-1],
                                 *shape, sequence, sha256(raw).hexdigest()))


def audit(path):
    expected = {(graph, shift) for graph in DUMPS for shift in SHIFTS}
    total = 0
    with path.open() as fp:
        rows = csv.DictReader(fp)
        require(tuple(rows.fieldnames) == FIELDS, path)
        for row in rows:
            graph, shift = row["graph"], int(row["shift"])
            expected.remove((graph, shift))
            for key in ("sequence_sha256", "image_sha256"):
                require(len(bytes.fromhex(row[key])) == 32, row)
            n, subjects, pairs, drops, last = [int(row[k]) for k in FIELDS[2:7]]
            plan = next(r for r in choices(RESULTS / "a20-0" / f"{graph}.csv") if r["selected"])
            require(n == plan["residual"] and 0 <= drops < pairs <= n, row)
            universe = ceiling(subjects, 1 << shift)
            require(0 <= last < universe, row)
            cost = price(n, universe, drops, last)
            require(cost == tuple(int(row[k]) for k in FIELDS[7:11]), row)
            meta, _ = read(RESULTS / f"a24-{shift}" / f"{graph}.csv")
            require(int(meta["replicas"]) == cost[2], row)
            require(int(meta["image"]) == plan["bytes"] + cost[2] + cost[3], row)
            total += n
    require(not expected, expected)
    print(f"Audited {total} quotient positions across {len(DUMPS)*len(SHIFTS)} physical image profiles.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if bool(args.data) != bool(args.output):
        parser.error("regeneration requires --data and --output")
    if args.data:
        record(args.data, args.output)
    audit(args.output or RESULTS / "bands/phase.csv")
