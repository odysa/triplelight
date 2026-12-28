"""Build text fixtures, check durable store metadata and compare exact COUNT results."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

KIT = Path(__file__).resolve().parent
KINDS = ("upper", "lower", "zip", "tie", "pristine", "unrelated", "sparse", "skew")
CASES = {f"{k}-{n}": (k, n) for k in KINDS
         for n in ((64, 128, 256, 257, 512, 1024) if k in KINDS[:2] else (128, 257, 1024))}
QUERIES = ("ordered", "set", "bag", "full")
PARTS = ("dictionary.unified", "spo", "pso", "pos", "osp")
INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size < 2**21,
            f"invalid file {path.name}")
    return path.read_bytes()


def inventory(root, names):
    require(root.is_dir() and not root.is_symlink(), f"invalid directory {root.name}")
    actual = {p.name for p in root.iterdir()}
    require(actual == set(names), f"wrong inventory in {root.name}: {sorted(actual ^ set(names))[:3]}")


def term(role, i):
    return f"urn:bench:{role}:{i:08d}"


def triple(row):
    x, p, y = row
    return f"<{term('x', x)}> <{term(p, 0)}> <{term('y', y)}> .\n".encode("ascii")


def nt(rows):
    return b"".join(triple(row) for row in sorted(rows))


def history(kind, n):
    """Construct the visible relation first. Undo each replacement to get the base."""
    live = {(0, "q", j) for j in range(4*n)} | {(x, "q", 0) for x in range(1, 259)}
    edits = {}
    for i in range(n):
        y = n + 2*i
        p = (0, "p", y)
        r = (0, "r", y)
        live.update((p, r))
        if kind == "unrelated":
            edits[r] = (0, "r", 3*n+i)
        elif kind in ("upper", "lower"):
            edits[p] = (0, "p", i if kind == "lower" else 3*n+i)
        elif kind == "zip" or (kind == "sparse" and i % 32 == 7):
            edits[p] = (0, "p", y+1)
        elif kind == "tie" or (kind == "sparse" and i % 32 == 19):
            edits[p] = (1, "p", y)
        elif kind == "skew":
            if i % 64 in (0, 9):
                stop = 257 if i % 64 == 0 else 16
                live.update((x, "p", y) for x in range(1, stop))
                edits[p] = (258, "p", y)
            elif i % 64 in (15, 39):
                edits[p] = (0, "p", y+1)
    base = (live - edits.keys()) | set(edits.values())
    require(len(base) == len(live) and len(base ^ live) == 2*len(edits), "overlapping edits")
    return base, live


def wal(base, live):
    if base == live:
        return b""
    # The store serializes the net effect in triple order, independent of submission order.
    body = b"".join((b"- " if r in base else b"+ ") + triple(r) for r in sorted(base ^ live))
    body += b"C\n"
    return f"B {len(body)} {sha256(body).hexdigest()[:16]}\n".encode("ascii") + body


def groups(kind, n):
    """Closed forms for the two GROUP BY keys, independent of history and WAL."""
    ys = {n+2*i: 1 for i in range(n)}
    xs = {0: n}
    if kind == "skew":
        wide = range(0, n, 64)
        narrow = range(9, n, 64)
        ys.update((n+2*i, 257) for i in wide)
        ys.update((n+2*i, 16) for i in narrow)
        xs.update((x, len(wide) + (len(narrow) if x <= 15 else 0)) for x in range(1, 257))
    return xs, ys


def result(case, query):
    xs, ys = groups(*CASES[case])

    def count(c):
        return {"type": "literal", "value": str(c), "datatype": INTEGER}

    if query == "set":
        names, rows = ["n"], [{"n": count(len(ys))}]
    else:
        key, counts = ("x", xs) if query == "full" else ("y", ys)
        names = [key, "n"]
        rows = [{key: {"type": "uri", "value": term(key, rank)}, "n": count(c)}
                for rank, c in sorted(counts.items())]
    return {"head": {"vars": names}, "results": {"bindings": rows}}


def inputs(root, create):
    if create:
        root.mkdir()
    else:
        names = [case + ".nt" for case in CASES] + [q + ".rq" for q in QUERIES]
        inventory(root, [*names, "jobs.tsv"])

    def file(name, data):
        if create:
            with (root / name).open("xb") as f:
                f.write(data)
        else:
            require(read(root / name) == data, "input drift in " + name)

    jobs = []
    queries = {}
    for name in QUERIES:
        raw = read(KIT / (name + ".rq"))
        file(name + ".rq", raw)
        queries[name] = sha256(raw).hexdigest()
    for case, spec in CASES.items():
        _, live = history(*spec)
        xs, ys = groups(*spec)
        edges = [(x, y) for x, p, y in live if p == "p"]
        require(Counter(x for x, _ in edges) == xs and Counter(y for _, y in edges) == ys, case)
        graph = nt(live)
        file(case + ".nt", graph)
        digest = sha256(graph).hexdigest()
        jobs.extend(f"{case}\t{q}\t{digest}\t{queries[q]}\n" for q in QUERIES)
    data = "".join(jobs).encode("ascii")
    file("jobs.tsv", data)
    print(len(CASES), "graphs", len(jobs), "jobs", sha256(data).hexdigest())


def images(root):
    inventory(root, CASES)
    expected = read(KIT / "expected.tsv").decode("ascii").splitlines()[1:]
    require(len(expected) == len(CASES), "metadata length")
    for (case, spec), line in zip(CASES.items(), expected):
        base, live = history(*spec)
        xs, ys = groups(*spec)
        folder = root / case
        db = folder / "db"
        snap = db / "base-0"
        inventory(folder, ("base.nt", "db"))
        inventory(db, ("CURRENT", "LOCK", "wal.log", "base-0"))
        inventory(snap, (*PARTS, "MANIFEST"))
        log = wal(base, live)
        current = b"walcrc-1 base-0\n" if log else b"base-0\n"
        require(read(folder / "base.nt") == nt(base), case + " base graph")
        require(read(db / "CURRENT") == current and read(db / "LOCK") == b"", case + " generation")
        require(read(db / "wal.log") == log, case + " log")
        parts = [read(snap / name) for name in PARTS]
        manifest = b"RDFSNAP6\x1d\x00" + b"".join(part[-32:] for part in parts)
        require(len(manifest) == 170 and read(snap / "MANIFEST") == manifest, case + " manifest")
        sizes = [len(part) for part in parts]
        total = len(current) + len(manifest) + len(log) + sum(sizes)
        fields = [case, len(base), len(base ^ live), sum(ys.values()), len(ys), len(xs),
                  len(log), *sizes, total]
        require("\t".join(map(str, fields)) == line, case + " metadata")
    print(len(CASES), "store layouts, base graphs and WALs verified")


def unique(pairs):
    value = dict(pairs)
    require(len(value) == len(pairs), "duplicate JSON key")
    return value


def answers(root, emit=False, single=False):
    suffixes = ("",) if emit or single else (".0", ".1", ".2")
    files = {f"{c}.{q}{s}.json": (c, q) for c in CASES for q in QUERIES for s in suffixes}
    if emit:
        root.mkdir()
    else:
        inventory(root, files)
    for name, (case, query) in files.items():
        expected = result(case, query)
        if emit:
            text = json.dumps(expected, separators=(",", ":")) + "\n"
            (root / name).write_bytes(text.encode("ascii"))
        else:
            raw = read(root / name)
            actual = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
            require(actual == expected, name + " differs from exact bindings")
    print(len(files), "result files", "written" if emit else "verified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    for name in ("prepare", "inputs", "images", "expected", "check"):
        command = sub.add_parser(name)
        command.add_argument("directory", type=Path)
        if name == "check":
            command.add_argument("--single", action="store_true")
    args = parser.parse_args()
    if args.mode in ("prepare", "inputs"):
        inputs(args.directory, create=args.mode == "prepare")
    elif args.mode == "images":
        images(args.directory)
    elif args.mode == "expected":
        answers(args.directory, emit=True)
    else:
        answers(args.directory, single=args.single)


if __name__ == "__main__":
    main()
