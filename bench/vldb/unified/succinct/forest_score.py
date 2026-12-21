"""Replay charged support programs and audit the stored images against flat X."""

import argparse
from array import array
import csv
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import tempfile

from band_score import ceiling, words
from build_panel import process, timing
from evidence import DUMPS, RESULTS, SYNTHETIC, require
from joint_check import alphabet, width
from transport_panel import DUMP, IMAGE

MODES = ("off", "direct", "positive", "strip", "cover", "auto")
FIXTURES = (*DUMPS, *SYNTHETIC, "split")
COSTS = ("image", "payload", "navigation", "framing", "replicas")
TIMES = ("build_ns", "write_ns", "open_ns")
FIELDS = ("fixture", "mode", "n", "subjects", "predicates", "groups", "magic", "atoms",
          "incidences", "positive", "negative", "pure", "support_bytes", *COSTS, "sha256",
          "fixed_sha256", *TIMES, "real_s", "user_s", "sys_s", "rss_bytes")


def symbols(blob, start, n, sigma, *, lsd=True):
    """Recover input labels by stable inverse scatter, independently of Rust."""
    item = "H" if sigma <= 65536 else "I"
    labels = array(item, [0]) * n
    for level in reversed(range(width(sigma))):
        pos = start + 8 * level * words(n)
        bits = blob[pos:pos + ceiling(n, 8)]
        one = n - int.from_bytes(bits, "little").bit_count()
        out = array(item, [0]) * n
        bit = 1 << (level if lsd else width(sigma) - level - 1)
        zero = 0
        for i in range(n):
            if bits[i // 8] >> (i % 8) & 1:
                out[i] = labels[one] | bit
                one += 1
            else:
                out[i] = labels[zero]
                zero += 1
        require(one == n, "inverse labels")
        labels = out
    return labels


def supports(blob, start, n, sigma, subjects, marked):
    """Materialize the reference relation only in this offline verifier."""
    length = n + (subjects if marked else 0)
    mask = blob[start:start + ceiling(length, 8)]
    labels = iter(symbols(blob, start + 8 * words(length), n, sigma))
    rows = [array("I") for _ in range(sigma)]
    s = -1
    for i in range(length):
        if mask[i // 8] >> (i % 8) & 1:
            s += 1
            if marked:
                continue
        rows[next(labels)].append(s)
    require(s + 1 == subjects and next(labels, None) is None, "subject markers")
    return rows


def verify_programs(reference, atoms, programs):
    """Compare every logical PS row, including negative programs and tail extras."""
    total = 0
    for expected, (a, b, c) in zip(reference, programs, strict=True):
        base, before = a >> 32, a & 0xffffffff
        first, count = b >> 32, b & 0xffffffff
        step, subtract, code = c >> 32, (c >> 31) & 1, c & 0x7fffffff
        members = atoms[code - 1] if code else ()
        require(base == total and step > 0 and before <= len(members), "invalid program")
        total += len(expected)
        progression = range(first, first + step * count, step)
        if subtract:
            holes = set(members)
            seq = array("I", (v for v in progression if v not in holes))
            require(before == 0 and len(seq) + len(members) == count, "inexact subtraction")
        else:
            seq = array("I", members[:before])
            seq.extend(progression)
            seq.extend(members[before:])
        require(seq == expected, ("mismatched predicate", base))


def support_bytes(marked, subjects, predicates, groups, k, r):
    if not marked:
        return 8 * (1 + width(predicates)) * words(groups)
    variable = 0 if not k else words(subjects + r) + width(k) * words(r)
    return 8 * (2 + k + 3 * predicates + variable)


def inspect(blob, reference, decode):
    magic, n, m = struct.unpack_from("<8sQQ", blob)
    s, pos = alphabet(blob, 24)
    p, pos = alphabet(blob, pos)
    o, pos = alphabet(blob, pos)
    marked = magic == b"TLSUCC10"
    require(marked or magic == b"TLSUCC03", magic)
    cursor, k, r = pos, 0, 0
    programs = []
    if marked:
        r, k = struct.unpack_from("<QQ", blob, cursor)
        cursor += 8 * (2 + k)
        for _ in range(p):
            programs.append(struct.unpack_from("<QQQ", blob, cursor))
            cursor += 24
        if decode:
            atoms = supports(blob, cursor, r, k, s, True) if k else []
            verify_programs(reference, atoms, programs)
    elif reference is None and decode:
        reference = supports(blob, cursor, m, p, s, False)
    charge = support_bytes(marked, s, p, m, k, r)
    tail = pos + charge
    require(tail + 8 * (1 + width(o)) * words(n) + 8 == len(blob), "unexpected image suffix")
    fixed = sha256(blob[8:pos])
    fixed.update(blob[tail:-8])
    positive = sum(bool(b & 0xffffffff) and not ((c >> 31) & 1) for _, b, c in programs)
    negative = sum((c >> 31) & 1 for _, _, c in programs)
    pure = sum(c & 0x7fffffff == 0 for _, _, c in programs)
    return reference, fixed.hexdigest(), (n, s, p, m, magic.decode(), k, r, positive, negative, pure, charge)


def record(driver, source, output, modes=MODES):
    with tempfile.TemporaryDirectory() as temp, output.open("x") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(FIELDS)
        dest = Path(temp) / "index"
        for graph in FIXTURES:
            name, n = graph, 1_000_000
            if graph in DUMPS or graph == "split":
                folder = "l4-10m-adaptive" if graph == "split" else f"l4-pilot-{graph}"
                path = source / folder / "rows.bin"
                n, digest = DUMPS.get(graph, (10_000_000, DUMP))
                with path.open("rb") as data:
                    h = sha256()
                    for chunk in iter(lambda: data.read(1024 * 1024), b""):
                        h.update(chunk)
                require(h.hexdigest() == digest, path)
                name = f"@{path}"
            ref = None
            for mode in modes:
                env = {"LC_ALL": "C", "TL_SUCCINCT_FOREST": mode, "TL_SUCCINCT_BUILD": "fused"}
                cmd = ["/usr/bin/time", *timing(), "/usr/bin/nice", "-n", "16", driver,
                       name, str(n), "1", "build", dest]
                result = subprocess.run(cmd, env=env, text=True, capture_output=True)
                require(result.returncode == 0, (result.stdout, result.stderr))
                meta = dict(t.split("=") for t in result.stdout.splitlines()[1].split()[1:])
                blob = dest.read_bytes()
                dest.unlink()
                require(len(blob) == int(meta["image"]), graph)
                ref, fixed, shape = inspect(blob, ref, True)
                require(shape[0] == n, graph)
                writer.writerow([graph, mode, *shape, *[meta[key] for key in COSTS],
                                 sha256(blob).hexdigest(), fixed,
                                 *[meta[key] for key in TIMES], *process(result.stderr)])
                fp.flush()


def audit(path, modes=MODES):
    with path.open() as fp:
        rows = csv.DictReader(fp)
        require(tuple(rows.fieldnames) == FIELDS, path)
        for graph in FIXTURES:
            arms = {}
            for mode in modes:
                row = next(rows)
                require((row["fixture"], row["mode"]) == (graph, mode), row)
                require(len(bytes.fromhex(row["sha256"])) == 32, row)
                require(all(float(row[key]) > 0 for key in (*TIMES, "rss_bytes")), row)
                cost = lambda key: int(row[key])
                require(cost("image") == sum(cost(k) for k in COSTS[1:]) and cost("replicas") == 0, row)
                marked = row["magic"] == "TLSUCC10"
                k, r = cost("atoms"), cost("incidences")
                s, p, m = cost("subjects"), cost("predicates"), cost("groups")
                require(0 <= k <= p and k <= r <= m and (k == 0) == (r == 0), row)
                require(cost("support_bytes") == support_bytes(marked, s, p, m, k, r), row)
                require(marked == (mode != "off") or mode == "auto", row)
                require(row["magic"] in ("TLSUCC03", "TLSUCC10"), row)
                require(cost("pure") <= cost("positive") and cost("positive") + cost("negative") <= p, row)
                require(mode not in ("direct", "positive") or not cost("negative"), row)
                arms[mode] = row
            require(len({r["fixed_sha256"] for r in arms.values()}) == 1, graph)
            require(len({int(r["image"]) - int(r["support_bytes"]) for r in arms.values()}) == 1, graph)
            optimum = min((arms[a] for a in ("off", "cover")), key=lambda x: int(x["image"]))
            require(arms["auto"]["sha256"] == optimum["sha256"], graph)
            require(int(arms["cover"]["image"]) <= min(int(arms[a]["image"]) for a in ("direct", "strip")), graph)
            if graph == "split":
                require(arms["off"]["sha256"] == IMAGE, graph)
        require(next(rows, None) is None, "unexpected extra row")
        print(f"Checked {len(FIXTURES) * len(modes)} support image receipts.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--driver", type=Path)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if any((args.driver, args.data, args.output)) and not all((args.driver, args.data, args.output)):
        parser.error("replay requires --driver, --data, --output")
    if args.driver:
        record(args.driver, args.data, args.output)
    audit(args.output or RESULTS / "forest-a37.csv")
