"""Offline source-bound acquisition for the independent diagonal oracle."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import resource
import stat
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hdt import Reader, need

HERE = Path(__file__).resolve().parent

PLAN = "ce4e6d200d69c75d9dcd641b8466a1bfb707ba7984890264dd5d721e62611d45"
LENGTH = 13455782866
DIMENSIONS = (33580954, 58917669, 8604, 272296662)
CAP = 100000
WIRE = 33554432


def sha(data):
    return hashlib.sha256(data).hexdigest()


def packed(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()


def put(path, data):
    with path.open("xb") as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())
    return sha(data)


def private_plan(path):
    data = path.read_bytes()
    need(sha(data) == PLAN, "private plan mismatch")
    plan = json.loads(data)
    graph = plan["graph"]
    substitutions = graph["iri"]["object_ids"] + [graph["language"]["object_id"]]
    need(
        graph["variant"] == "derived-55-v1" and len(set(substitutions)) == len(substitutions) == 55,
        "mapping",
    )
    need(
        all(DIMENSIONS[0] < x <= DIMENSIONS[0] + DIMENSIONS[3] for x in substitutions),
        "mapping must be object-only",
    )
    need(plan["row_cap"] == CAP and plan["byte_cap"] == WIRE, "answer contracts")
    return plan


def spec(fd, words, tapes, predicates, objects, prefix):
    shared, subjects, preds, objs = [w.count for w in words]
    fields = [fd, shared, shared + subjects, preds, shared + objs, len(objects), prefix]
    for w in words[:2]:
        fields.extend([w.start, w.length, w.count, w.block])
    fields.extend(sorted(objects))
    fields.extend(predicates)
    for t in tapes:
        fields.extend([t.start, t.n, t.bits])
    return (" ".join(map(str, fields)) + "\n").encode("ascii")


def layout(fd, plan):
    words, tapes = Reader(fd).layout()
    need(tuple(w.count for w in words) == DIMENSIONS, "dictionary dimensions")
    variant = plan["graph"]
    need(tapes[-1].n == variant["expected_triples"] == 1253567798, "number of triples")
    by_digest = {}
    for index, raw in enumerate(words[2].lookup(range(1, words[2].count + 1)), 1):
        key = sha(raw)
        need(key not in by_digest, "duplicate predicate")
        by_digest[key] = index
    predicates = [by_digest[k] for k in plan["relations"]]
    need(len(set(predicates)) == len(predicates) == 4, "predicate bindings")
    mapping = variant["iri"]["object_ids"] + [variant["language"]["object_id"]]
    encoded = [i - words[0].count for i in mapping]
    terms = list(words[3].lookup(encoded))
    need(terms[-1].startswith(b'"') and terms[-1].endswith(b'"@zh-classical'), "literal remapping")
    need(all(not t.startswith((b'"', b"_:")) for t in terms[:-1]), "object remapping")
    return words[0], spec(fd, words, tapes, predicates, mapping, variant["iri"]["prefix"])


def bind(variable, raw):
    name = raw.decode("utf-8")
    need(name and not name.startswith('"'), "literal as returning subject")
    if name.startswith("_:"):
        need(len(name) > 2, "empty blank")
        return {variable: dict(type="bnode", value=name[2:])}
    need(":" in name and not any(ord(c) <= 32 for c in name), "invalid raw URI")
    return {variable: dict(type="uri", value=name)}


def unique(pairs):
    result = dict(pairs)
    need(len(pairs) == len(result), "duplicate JSON member")
    return result


def normalized(body, var):
    # A unary positive closure diagonal is a set of fully bound nodes.
    # Distinct blank names are interchangeable here, and only here.
    data = json.loads(body.decode("utf-8"), object_pairs_hook=unique)
    need(set(data) == {"head", "results"} and data["head"] == {"vars": [var]}, "wrong header")
    need(set(data["results"]) == {"bindings"}, "wrong result envelope")
    rows = data["results"]["bindings"]
    need(type(rows) is list and len(rows) <= CAP, "over cap")
    cells = set()
    for row in rows:
        need(type(row) is dict and row.keys() == {var}, "column mismatch")
        cell = row[var]
        need(type(cell) is dict and cell.keys() == {"type", "value"}, "invalid term")
        t = cell["type"]
        value = cell["value"]
        need(t in ("uri", "bnode") and type(value) is str and value, "invalid node")
        value.encode("utf-8")
        need((t, value) not in cells, "duplicate diagonal binding")
        cells.add((t, value))
    blanks = sum(kind == "bnode" for kind, _ in cells)
    nodes = [("uri", v) for k, v in cells if k == "uri"] + [("bnode", f"b{i}") for i in range(blanks)]
    serialized = sorted(packed([dict(type=t, value=v)]).rstrip(b"\n") for t, v in nodes)
    h = hashlib.sha256(json.dumps([var]).encode())
    for line in serialized:
        h.update(b"\n" + line)
    return serialized, dict(typed=[len(serialized), h.hexdigest()], blank_nodes=blanks)


def integers(line, prefix, n):
    fields = line.split()
    need(line.endswith(b"\n") and len(fields) == n + 1 and fields[0] == prefix, "invalid report line")
    need(all(v.isdigit() and len(v) <= 12 for v in fields[1:]), "invalid counter")
    return list(map(int, fields[1:]))


def interpret(raw, section, plan, save):
    need(len(raw) < 8 << 20, "reader output limit")
    lines = iter(raw.splitlines(keepends=True))
    n, arcs, *counts = integers(next(lines), b"H", 6)
    need(n <= section.count and counts[:2] == plan["registered_edges"] and all(counts), "edge counts")
    need(arcs <= sum(counts) <= plan["graph"]["expected_triples"], "arc totals")
    evidence = []
    projected = 0
    first = set()
    for i, mask in enumerate((2, 4, 8, 3)):
        tag, edges, blocks, loops, count = integers(next(lines), b"A", 5)
        need(
            mask == tag and edges <= arcs and (int(n > 0) <= blocks <= n) and loops <= count <= n,
            "component evidence",
        )
        need(edges <= sum(v for b, v in enumerate(counts) if (1 << b) & mask), "predicate coverage")
        need(
            count <= edges and n - count + int(count > 0) <= blocks <= n - count + (count + loops) // 2,
            "component cardinalities",
        )
        if i == 3:
            control = evidence[0]
            need(
                edges >= control["arcs"] and count >= control["rows"] and loops >= control["self_loops"],
                "union inclusion",
            )
        if i > 0:
            projected += edges
        ids = []
        result = dict(rows=count, components=blocks, self_loops=loops, arcs=edges)
        if count <= CAP:
            for _ in range(count):
                line = next(lines)
                need(line.endswith(b"\n") and len(line) < 16 and line[:-1].isdigit(), "invalid term code")
                value = int(line)
                need(
                    (not ids or value > ids[-1]) and 1 <= value <= section.count,
                    "unordered or non-shared ID",
                )
                ids.append(value)
            if i == 0:
                first = set(ids)
            if i == 3:
                need(first <= set(ids), "union misses a singleton-control cycle")
            var = plan["variable"]
            rows = []
            total = 0
            for term in section.lookup(ids):
                total += len(term)
                need(total <= 64 << 20, "reference material budget")
                rows.append(bind(var, term))
            body = packed(dict(head=dict(vars=[var]), results=dict(bindings=rows)))
            need(len(body) <= 80 << 20, "reference encoding budget")
            _, metadata = normalized(body, var)
            result.update(metadata)
            if i != 3:
                need(metadata["typed"] == plan["controls"][i], "control bag disagreement")
            result["body"] = save(i, body)
        else:
            need(i == 3, "control over cap")
        evidence.append(result)
    need(projected == arcs and next(lines) == b"END\n" and next(lines, None) is None, "partial report")
    return dict(
        projected_domain=n,
        projected_arcs=arcs,
        predicate_rows=counts,
        controls=evidence[:3],
        target=evidence[-1],
    )


def nofollow(path):
    return os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)


def attributes(st):
    need(stat.S_ISREG(st.st_mode), "not regular")
    return st.st_dev, st.st_ino, st.st_size, st.st_ctime_ns, st.st_mtime_ns


def read_digest(fd):
    h = hashlib.sha256()
    pos = 0
    while data := os.pread(fd, 4 << 20, pos):
        h.update(data)
        pos += len(data)
    return h.hexdigest()


def restrict(kind, n):
    soft, hard = resource.getrlimit(kind)
    limit = min([n] + [v for v in (soft, hard) if v != resource.RLIM_INFINITY])
    resource.setrlimit(kind, (limit, limit))


def collect(args):
    need(
        sys.platform == "darwin" and sys.byteorder == "little" and sys.maxsize > 2**32,
        "64-bit little-endian macOS required",
    )
    restrict(resource.RLIMIT_CORE, 0)
    restrict(resource.RLIMIT_FSIZE, 96 << 20)
    plan = private_plan(args.plan)
    need(
        args.binary.is_file()
        and not args.binary.is_symlink()
        and sha(args.binary.read_bytes()) == args.binary_sha256,
        "binary pin",
    )
    acquire(args, plan, LENGTH, layout)


def acquire(args, plan, length, decode):
    graph = plan["graph"]
    out = args.output
    need(0 < args.timeout <= 3600, "reader timeout")
    fd = nofollow(args.hdt)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        original = attributes(os.fstat(fd))
        need(original[2] == length and read_digest(fd) == graph["hdt_sha256"], "input size or digest")
        section, stdin = decode(fd, plan)
        put(out / "reader.input", stdin)
        with (out / "reader.stdout").open("xb") as results, (out / "reader.stderr").open("xb") as logs:
            cp = subprocess.run(
                [str(args.binary.resolve())],
                pass_fds=(fd,),
                input=stdin,
                stdout=results,
                stderr=logs,
                env={"LC_ALL": "C"},
                timeout=args.timeout,
                check=False,
            )
        put(
            out / "reader.exit",
            packed(
                dict(
                    returncode=cp.returncode,
                    peak_rss_kib=(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss + 1023) // 1024,
                )
            ),
        )
        need(cp.returncode == 0, "reader failed")
        need(0 < resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss <= (2048 << 20),
             "peak RSS outside Mac check range")
        raw = (out / "reader.stdout").read_bytes()
        report = interpret(raw, section, plan, lambda i, body: put(out / f"{i}.srj", body))
        need(
            attributes(os.fstat(fd)) == original == attributes(args.hdt.lstat())
            and read_digest(fd) == graph["hdt_sha256"]
            and attributes(os.fstat(fd)) == original == attributes(args.hdt.lstat()),
            "source changed",
        )
    finally:
        os.close(fd)
    need(sha(args.binary.read_bytes()) == args.binary_sha256, "binary changed")
    report.update(
        plan=sha(packed(plan)),
        binary=args.binary_sha256,
        graph=graph["hdt_sha256"],
        variant=graph["variant"],
        sources={
            k: sha((HERE / k).read_bytes())
            for k in ("collect.py", "hdt.py", "oracle.cpp", "projection.hpp")
        },
        transcript=sha(raw),
        input=sha(stdin),
    )
    receipt = put(out / "receipt.json", packed(report))
    target = report["target"]
    verdict = "over_rows" if target["rows"] > CAP else "within_rows"
    summary = dict(
        schema="mixed-diagonal-v1",
        variant=graph["variant"],
        controls_passed=3,
        rows=target["rows"],
        row_status=verdict,
        byte_status="unmeasured",
        delivery="unmeasured",
        claim="independent_oracle_only",
    )
    # Completion marker is always last. Everything else can be a partial record.
    put(out / "complete.json", packed(dict(receipt=receipt, summary=summary)))
    print(packed(summary).decode().strip())
    print("Private receipt SHA-256", receipt)


def compare(args):
    plan = private_plan(args.plan)
    compare_payload(args, plan)


def compare_payload(args, plan):
    expected = (args.output / "receipt.json").read_bytes()
    require_digest = sha(expected)
    need(
        require_digest == args.receipt
        and json.loads((args.output / "complete.json").read_bytes())["receipt"] == require_digest,
        "receipt mismatch",
    )
    record = json.loads(expected)
    need(
        record["plan"] == sha(packed(plan)) and record["target"]["rows"] <= CAP,
        "target outside registration",
    )
    srj = (args.output / "3.srj").read_bytes()
    need(sha(srj) == record["target"]["body"], "target reference mismatch")
    var = plan["variable"]
    wanted, proof = normalized(srj, var)
    need(
        proof["typed"] == record["target"]["typed"]
        and proof["blank_nodes"] == record["target"]["blank_nodes"],
        "inconsistent reference",
    )
    with args.actual.open("rb") as f:
        body = f.read(WIRE + 1)
    need(len(body) <= WIRE, "wire limit")
    obtained, _ = normalized(body, var)
    need(wanted == obtained, "different full answer")
    print("Full unary bag agrees modulo blank renaming")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    get = sub.add_parser("collect")
    get.add_argument("--hdt", type=Path, required=True)
    get.add_argument("--binary", type=Path, required=True)
    get.add_argument("--binary-sha256", required=True)
    get.add_argument("--timeout", type=int, default=2400)
    check = sub.add_parser("compare")
    check.add_argument("--receipt", required=True)
    check.add_argument("--actual", type=Path, required=True)
    for cmd in (get, check):
        cmd.add_argument("--plan", type=Path, required=True)
        cmd.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    os.umask(0o077)
    if args.command == "collect":
        args.output.mkdir(mode=0o700)
        put(
            args.output / "start.json",
            packed(dict(plan=PLAN, binary=args.binary_sha256, deadline=args.timeout)),
        )
        try:
            collect(args)
        except Exception as error:
            reason = str(error) if type(error) is ValueError else type(error).__name__
            put(args.output / "failed.json", packed(dict(reason=reason)))
            print("Oracle rejected. Preserve this directory.", file=sys.stderr)
            raise SystemExit(1) from None
    else:
        compare(args)


if __name__ == "__main__":
    main()
