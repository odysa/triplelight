#!/usr/bin/env python3
"""Deterministic Slim V5 POS probes, analytic truth and streamed cross-check."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

SCALES = {"small": (1, 1_024, 1_024), "full": (48, 65_536, 131_072)}
NS = "urn:slim:"
INTEGER = "http://www.w3.org/2001/XMLSchema#integer"
WIDTH = 256


def require(ok, message):
    if not ok:
        raise ValueError(message)


def data(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def postings(scale):
    """Increasing (predicate,object) keys, intervals of distinct subject IDs."""
    stripes, hot, rare = SCALES[scale]
    for i, (base, length) in enumerate([
        (0, 255), (100, 512), (500, 257), (77, 1), (1_000, 254),
        (900, 1), (300, 256), (2_000, 511), (321, 1), (100, 5_888),
        (900, 769), (17, 255), (800, 7_424),
    ]):
        yield "p0", f"o{10*i:03}", base, length
    for stripe in range(stripes):
        for i, length in enumerate((8_179, 4_109, 2_048, 1_023, 511, 257, 256, 1)):
            yield "p1", f"b{8*stripe+i:03}", 200 + 120*stripe + 31*i, length
    yield "p2", "hot", 0, hot
    for i in range(rare):
        obj = ("o015", "o025")[i] if i < 2 else f"u{i:06}"
        yield "p3", obj, i % 1_024, 1
    yield "p4", "a", 20, 767
    yield "p4", "b", 300, 526


def lines(scale):
    for p, o, base, length in postings(scale):
        suffix = f"> <{NS}{p}> <{NS}{o}> .\n".encode("ascii")
        for parity in (1, 0):
            for i in range(base + parity, base + length, 2):
                yield b"<urn:slim:s%06d" % i + suffix


def geometry(scale):
    """Analytic zero-based rank intervals. Full frames except the final one."""
    rows = {"small": 36_109, "full": 1_000_717}[scale]
    frames = (rows + WIDTH - 1) // WIDTH
    lo = repeats = runs = 0
    last = ("", "")
    strata = {f"p{i}": Counter() for i in range(5)}
    examples = {}
    for p, o, base, length in postings(scale):
        require((p, o) > last and length > 0 and 0 <= base < base + length <= 1_000_000,
                f"bad posting {p}/{o}")
        last = p, o
        hi = lo + length
        first = lo // WIDTH
        end = frames if hi == rows else hi // WIDTH
        fences = end - first
        cell = strata[p]
        cell["rows"] += length
        cell["keys"] += 1
        cell["fences"] += fences
        cell[("zero_fence_keys", "single_fence_keys", "multiple_fence_keys")[min(fences, 2)]] += 1
        if fences > 1:
            repeats += fences - 1
            runs += 1
        if p in ("p0", "p2", "p4") or o in ("b000", "u000255"):
            entry = {"rank": [lo, hi], "fence_span": [first, end]}
            if fences > 1:
                entry["suffix"] = WIDTH - lo % WIDTH
                entry["head"] = hi % WIDTH if hi != rows else 0
            examples[f"{p}/{o}"] = entry
        lo = hi
    require(lo == rows and sum(c["fences"] for c in strata.values()) == frames, "rank total")
    literal = 17 * frames + 2 * bool(rows % WIDTH)
    repeat = literal - 8 * repeats
    offsets = repeat + 2 * runs
    return {
        "scale": scale, "triples": rows, "frames": frames, "partial_rows": rows % WIDTH,
        "repeat_entries": repeats, "runs": runs, "strata": strata, "examples": examples,
        "pos_directory_bytes": {"stock": 36*frames, "literal": literal,
                                "repeat": repeat, "offsets": offsets},
        "four_directory_bytes": {"stock": 4*36*frames, "literal": 4*literal,
                                 "repeat": 3*literal + repeat, "offsets": 3*literal + offsets},
    }


def counted(n):
    return {"head": {"vars": ["n"]}, "results": {"bindings": [
        {"n": {"type": "literal", "value": str(n), "datatype": INTEGER}}
    ]}}


def terms(names, rows):
    return {"head": {"vars": names}, "results": {"bindings": [
        {name: {"type": "uri", "value": NS + term}
         for name, term in zip(names, row, strict=True)}
        for row in rows
    ]}}


def subjects(*ids):
    return terms(["s"], [(f"s{i:06}",) for i in ids])


def cases(scale):
    """Closed forms only. No inputs from generator, scans or engine."""
    def count(name, pattern, n):
        return name, "SELECT (COUNT(*) AS ?n) WHERE { " + pattern + " }", counted(n)

    def select(name, pattern, *ids, order="?s"):
        return name, "SELECT ?s WHERE { " + pattern + " } ORDER BY " + order, subjects(*ids)

    full = scale == "full"
    s0 = [("p0", "o000"), ("p2", "hot"), ("p3", "o015")]
    if full:
        s0 += [("p3", "u001024"), ("p3", "u002048"), ("p3", "u003072")]
    return [
        count("q01_suffix1_head255", "?s :p0 :o010", 512),
        count("q02_suffix1_head0", "?s :p0 :o020", 257),
        count("q03_missing_pair", "?s :p0 :o015", 0),
        select("q04_no_fence", "?s :p0 :o030", 77),
        select("q05_singleton_fence", "?s :p0 :o050", 900),
        count("q06_one_fence", "?s :p0 :o070", 511),
        count("q07_mark_boundary", "?s :p0 :o100", 769),
        count("q08_long_run", "?s :p2 :hot", 65_536 if full else 1_024),
        count("q09_before_tail", "?s :p4 :a", 767),
        select("q10_ordered_join", "?s :p0 :o010 . ?s :p0 :o020",
               611, 610, 609, 608, 607, order="DESC(?s) LIMIT 5"),
        count("q11_skew_join", "?s :p1 :b000 . ?s :p2 :hot", 8_179 if full else 824),
        select("q12_rare_fence", "?s :p3 :u000255", 255),
        select("q13_tail_slice", "?s :p4 :b", 819, 820, 821, 822, 823, 824, 825,
               order="?s LIMIT 7 OFFSET 519"),
        count("q14_tail_count", "?s :p4 :b", 526),
        ("q15_subject", "SELECT ?p ?o WHERE { :s000000 ?p ?o } ORDER BY ?p ?o LIMIT 6",
         terms(["p", "o"], s0)),
        count("q16_predicate", "?s :p1 ?o", 786_432 if full else 16_384),
    ]


def artifacts(scale):
    docs = {"geometry.json": data(geometry(scale))}
    for name, query, answer in cases(scale):
        docs[f"queries/{name}.rq"] = (f"PREFIX : <{NS}>\n{query}\n").encode("ascii")
        docs[f"expected/{name}.json"] = data(answer)
    require(len(docs) == 33, "case ids")
    return docs


def scan(scale, sink=None):
    """Independent scan of serialized N-Triples using bags and actual frame endpoints."""
    h = hashlib.sha256()
    size = n = p1 = 0
    s0 = []
    postings_needed = {
        b"p0": {b"o010", b"o020", b"o015", b"o030", b"o050", b"o070", b"o100"},
        b"p1": {b"b000"}, b"p2": {b"hot"}, b"p3": {b"u000255"}, b"p4": {b"a", b"b"},
    }
    projected = {o: [] for objs in postings_needed.values() for o in objs}
    fences = Counter()
    key = None
    for line in lines(scale):
        if sink is not None:
            sink.write(line)
        h.update(line)
        size += len(line)
        n += 1
        s, p, o, dot = line.split()
        require(dot == b".", "bad terminator")
        s, p, o = s[10:-1], p[10:-1], o[10:-1]
        if o in postings_needed[p]:
            projected[o].append(s)
        if s == b"s000000":
            s0.append((p.decode(), o.decode()))
        if p == b"p1":
            p1 += 1
        key = p, o
        if n % WIDTH == 0:
            fences[key] += 1
    if n % WIDTH:
        fences[key] += 1
    geo = geometry(scale)
    require(n == geo["triples"] and len(fences) == geo["frames"] - geo["repeat_entries"]
            and sum(k > 1 for k in fences.values()) == geo["runs"], "frame crosscheck")

    def ordered(seq):
        return terms(["s"], [(s.decode(),) for s in seq])

    def join(left, right):
        freq = Counter(projected[right])
        return [s for s in projected[left] for _ in range(freq[s])]

    def size_of(o):
        return counted(len(projected[o]))

    actual = [
        size_of(b"o010"), size_of(b"o020"), size_of(b"o015"),
        ordered(sorted(projected[b"o030"])), ordered(sorted(projected[b"o050"])),
        size_of(b"o070"), size_of(b"o100"), size_of(b"hot"), size_of(b"a"),
        ordered(sorted(join(b"o010", b"o020"), reverse=True)[:5]),
        counted(len(join(b"b000", b"hot"))), ordered(sorted(projected[b"u000255"])),
        ordered(sorted(projected[b"b"])[519:526]), size_of(b"b"),
        terms(["p", "o"], sorted(s0)[:6]), counted(p1),
    ]
    for (name, _, answer), observed in zip(cases(scale), actual, strict=True):
        require(observed == answer, f"cross-check failed for {name}")
    return h.hexdigest(), size


def manifest(graph_digest, docs):
    entries = {name: digest(content) for name, content in docs.items()}
    entries["graph.nt"] = graph_digest
    return "".join(f"{value}  {name}\n" for name, value in sorted(entries.items())).encode("ascii")


def build(scale, root=None):
    docs = artifacts(scale)
    if root is not None:
        root.mkdir()
        with (root / "graph.nt").open("xb") as sink:
            graph_hash, size = scan(scale, sink)
    else:
        graph_hash, size = scan(scale)
    checks = manifest(graph_hash, docs)
    pin = {"graph_nt_sha256": graph_hash, "graph_nt_bytes": size,
           "manifest_sha256": digest(checks)}
    if root is not None:
        require(pin == pins()[scale], "pin mismatch, output incomplete")
        (root / "queries").mkdir()
        (root / "expected").mkdir()
        for name, content in docs.items():
            (root / name).write_bytes(content)
        (root / "SHA256SUMS").write_bytes(checks)
    return pin


def pins():
    return json.loads(Path(__file__).with_name("pins.json").read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="stream both graphs without writing artifacts")
    generate = commands.add_parser("generate")
    generate.add_argument("scale", choices=SCALES)
    generate.add_argument("new_dir", type=Path)
    args = parser.parse_args()
    if args.command == "check":
        result = {scale: build(scale) for scale in SCALES}
        require(result == pins(), "regenerated pins differ")
    else:
        result = build(args.scale, args.new_dir)
    sys.stdout.buffer.write(data(result))


if __name__ == "__main__":
    main()
