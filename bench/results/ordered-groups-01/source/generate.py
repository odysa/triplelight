"""Rebuild ordered dependency-review inputs offline with Python 3.12."""

import csv
import hashlib
import os
import sys
import tomllib
from collections import Counter, defaultdict
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
LOCKS = "111754249976ad25a918bc72352260666fd09b4042f51f614c35566d372fa9ae"
CLASSPATH = "d8392663acb1ba97214f106ba62b3ac3cc3b4b26fc9e3d8d6e4cea27c307794b"
INPUTS = {
    "work.nt": "43d6bc928e136917a74c47ce17a670d1c0085786afa57a259a48562671f439d4",
    "requests.tsv": "f84633bb32a59461d749bca3b94025de07a606723efa872fecc998cc913ee0fa",
    "checks.tsv": "fd52ba5b6e0d6a04d7423c18ce90dcbc5245ea451e5fc479ce6092c98ba861d4",
}
CODES = ("uv", "deno", "rust", "rg")
FORMS = "tirs"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def verify(path, expected):
    with path.open("rb") as stream:
        observed = hashlib.file_digest(stream, "sha256").hexdigest()
    require(observed == expected, f"SHA-256 mismatch for {path} ({observed})")


def locks():
    path = HERE / "locks.tsv"
    verify(path, LOCKS)
    for j, row in enumerate(
        csv.DictReader(path.read_text("ascii").splitlines(), delimiter="\t")
    ):
        require(
            int(row["position"]) == j and row["code"] == CODES[j // 6], "lock order"
        )
        yield f"{j:02d}.lock", row


def decode(data, project):
    """Resolve a dependency only when its spelling is unique within this lock."""
    doc = tomllib.loads(data.decode("utf-8"))
    require(doc.get("version") in (3, 4), "lock version")
    records = {}
    for p in doc["package"]:
        key = (project, p["name"], p["version"], p.get("source", ""))
        require(
            all(isinstance(s, str) and s for s in key[1:3])
            and ("source" not in p or (isinstance(key[3], str) and key[3]))
            and key not in records,
            "package identity",
        )
        refs = p.get("dependencies", [])
        require(
            isinstance(refs, list) and all(isinstance(s, str) for s in refs), "labels"
        )
        records[key] = refs

    counts = Counter(k[1] for k in records)
    sources = defaultdict(set)
    for _, name, version, source in records:
        sources[name, version].add(source)
    used = {label for refs in records.values() for label in refs}
    labels = {}
    for key in records:
        _, name, version, source = key
        label = name if counts[name] == 1 else f"{name} {version}"
        candidates = sources[name, version]
        if len(candidates) > 1:
            if source:
                label += f" ({source.split('#', 1)[0]})"
            elif label in used:
                # A local may receive the bare versioned label only if every
                # competing source is also explicitly referenced in this file.
                explicit = {f"{label} ({s})" for s in candidates if s}
                require(explicit <= used, f"ambiguous omitted source for {label}")
        require(label not in labels, f"duplicate spelling {label}")
        labels[label] = key
    require(used <= labels.keys(), "noncanonical or unresolved dependency")
    edges = {(key, labels[label]) for key, refs in records.items() for label in refs}
    return set(records), edges


class Snapshot(NamedTuple):
    edges: set[tuple[int, int]]
    roots: tuple[int, ...]


def snapshots(folder):
    states = []
    for filename, row in locks():
        with (folder / filename).open("rb") as stream:
            data = stream.read(int(row["bytes"]) + 1)
        blob = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        require(
            len(data) == int(row["bytes"])
            and hashlib.sha256(data).hexdigest() == row["sha256"]
            and blob == row["blob"],
            f"wrong lock bytes in {filename}",
        )
        states.append(decode(data, len(states) // 6))
    keys = sorted({key for packages, _ in states for key in packages})
    require(len(keys) == 3084 and len(states) == 24, "roster size")
    ids = {key: i for i, key in enumerate(keys, 1)}
    return [
        Snapshot(
            {(ids[u], ids[v]) for u, v in edges},
            tuple(sorted(ids[key] for key in packages if not key[3])),
        )
        for packages, edges in states
    ]


def actions():
    for project, code in enumerate(CODES):
        for transition in range(1, 6):
            j = 6 * project + transition - 1
            yield f"review-{code}-{transition:02d}-drop", j, j + 1
            yield f"review-{code}-{transition:02d}-add", j + 1, j


def requests():
    for a, (label, j, _) in enumerate(actions()):
        p, q = f"<urn:tl:predicate:{3085 + j}>+", f"<urn:tl:predicate:{3109 + j}>+"
        paths = (f"?x {p} ?y", f"?y ^{p} ?x", f"?x ^{q} ?y", f"?y {q} ?x")
        for form, path in zip(FORMS, paths, strict=True):
            text = (
                f"SELECT ?action ?event ?x ?y WHERE {{ ?action <urn:tl:select:{a:04d}> ?g . "
                "?g <urn:tl:member> ?event . ?event <urn:tl:supplier> ?y . "
                "?g <urn:tl:locals> ?set . ?set <urn:tl:local> ?x . "
                f"{path} . }} ORDER BY ?action ?event ?x ?y\n"
            )
            yield f"{form}-{label}", text.encode("ascii")


def rectangles(lo, hi, roots):
    """Represent a nonempty half-open interval of event-major slots exactly once."""
    first, left = divmod(lo, len(roots))
    stop, right = divmod(hi, len(roots))
    if first == stop:
        yield range(first, first + 1), roots[left:right]
        return
    if left:
        yield range(first, first + 1), roots[left:]
        first += 1
    if first < stop:
        yield range(first, stop), roots
    if right:
        yield range(stop, stop + 1), roots[:right]


def selectors(a, base, count, roots, next_slice):
    """Keep the original graph's slice selectors alongside the unsplit selector."""
    yield a, range(base, base + count), roots
    slots = count * len(roots)
    blocks = (slots + 511) // 512
    size, extra = divmod(slots, blocks)
    start = base * len(roots)
    for b in range(blocks):
        end = start + size + (b < extra)
        for events, members in rectangles(start, end, roots):
            yield next_slice + b, events, members
        start = end


def positive(edges, roots):
    """Start one edge out so the diagonal requires a nonempty cycle."""
    outgoing = defaultdict(list)
    for u, v in edges:
        outgoing[u].append(v)
    for x in roots:
        seen = set()
        stack = list(outgoing[x])
        while stack:
            y = stack.pop()
            if y not in seen:
                seen.add(y)
                stack.extend(outgoing[y])
        yield x, seen


def answer(a, base, changes, state):
    reachable = list(positive(state.edges, state.roots))
    digest = hashlib.sha256()
    count = 0
    for event, (_, y) in enumerate(changes, base):
        for x, seen in reachable:
            if y in seen:
                row = (
                    f"urn:tl:action:{a:02d}\turn:tl:event:{event:05d}\t"
                    f"urn:tl:node:{x:04d}\turn:tl:node:{y:04d}\n"
                )
                digest.update(row.encode("ascii"))
                count += 1
    return count, digest.hexdigest()


def render(states, nt):
    def triple(subject, predicate, obj):
        line = f"<urn:tl:{subject}> <urn:tl:{predicate}> <urn:tl:{obj}> .\n"
        nt.write(line.encode("ascii"))

    for j, state in enumerate(states):
        for u, v in sorted(state.edges):
            src, dst = f"node:{u:04d}", f"node:{v:04d}"
            triple(src, f"predicate:{3085 + j}", dst)
            triple(dst, f"predicate:{3109 + j}", src)

    checks = ["name\trows\tsha256\n"]
    lists = {}
    group, base, next_slice = 0, 0, 40
    for a, (label, j, k) in enumerate(actions()):
        state = states[j]
        changes = sorted(state.edges - states[k].edges)
        require(changes and state.roots, f"empty action {label}")
        for event, (_, y) in enumerate(changes, base):
            triple(f"event:{event:05d}", "supplier", f"node:{y:04d}")
        for sid, events, members in selectors(
            a, base, len(changes), state.roots, next_slice
        ):
            g = f"g:{group:04d}"
            group += 1
            triple(f"action:{a:02d}", f"select:{sid:04d}", g)
            for event in events:
                triple(g, "member", f"event:{event:05d}")
            if members not in lists:
                lists[members] = f"set:{len(lists):04d}"
                for x in members:
                    triple(lists[members], "local", f"node:{x:04d}")
            triple(g, "locals", lists[members])
        next_slice = sid + 1
        n, digest = answer(a, base, changes, state)
        checks.extend(f"{form}-{label}\t{n}\t{digest}\n" for form in FORMS)
        base += len(changes)
    require((base, next_slice) == (18108, 2408), "event or slice count")
    return "".join(checks).encode("ascii")


def check(root, full=True):
    inputs = root / "inputs"
    for name, expected in INPUTS.items():
        if full or name == "requests.tsv":
            verify(inputs / name, expected)
    q = inputs / "q"
    files = set(q.iterdir())
    for pair in (inputs / "requests.tsv").read_bytes().splitlines(keepends=True):
        key, text = pair.split(b"\t")
        path = q / (key.decode("ascii") + ".rq")
        require(path in files and path.read_bytes() == text, f"wrong query {path}")
        files.remove(path)
    require(not files, "extra query files")
    print("Verified all 160 queries" + (", graph and answer checks" if full else ""))


def build(root, states=None):
    root.mkdir()
    inputs = root / "inputs"
    (inputs / "q").mkdir(parents=True)
    with (inputs / "requests.tsv").open("xb") as out:
        for key, text in requests():
            (inputs / "q" / (key + ".rq")).write_bytes(text)
            out.write(key.encode("ascii") + b"\t" + text)
    if states is not None:
        with (inputs / "work.nt").open("xb") as out:
            checks = render(states, out)
        (inputs / "checks.tsv").write_bytes(checks)
    check(root, full=states is not None)


def classpath(folder):
    path = HERE / "arq-classpath.sha256"
    verify(path, CLASSPATH)
    jars = []
    for line in path.read_text("ascii").splitlines():
        expected, filename = line.split("  ")
        jar = (folder / filename).resolve()
        verify(jar, expected)
        require(os.pathsep not in str(jar), "classpath separator in path")
        jars.append(str(jar))
    return os.pathsep.join(jars)


def main(args):
    match args:
        case ["urls"]:
            for name, row in locks():
                url = f"https://raw.githubusercontent.com/{row['repo']}/{row['tag']}/Cargo.lock"
                print(name, url, sep="\t")
        case ["queries", fresh]:
            build(Path(fresh))
        case ["build", folder, fresh]:
            build(Path(fresh), snapshots(Path(folder)))
        case ["check", root]:
            check(Path(root))
        case ["classpath", folder]:
            print(classpath(Path(folder)))
        case _:
            raise SystemExit(
                "generate.py urls | queries NEW_DIR | build LOCKS NEW_DIR | check DIR | classpath JARS"
            )


if __name__ == "__main__":
    main(sys.argv[1:])
