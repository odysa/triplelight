"""Materialize or recheck one synthetic fixture in a user-selected directory."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from oracle import FAMILIES, QUESTIONS, check, identifier, predicate, question, require

GRAPH = "data.nt"
QUERIES = "queries.json"
SPEC = "spec.json"
SEAL = "SHA256SUMS"


def select(trillion):
    return [k for k in FAMILIES if (k == "large") == trillion]


def families_cases(families):
    result = []
    for key, q in QUESTIONS.items():
        if q.family in families:
            case = question(key)
            check(case, case["expected"])
            result.append(case)
    return result


def parts(family):
    spec = FAMILIES[family]
    for role, direction in enumerate(spec.directions):
        if role and spec.same_star:
            require(all(a == b for a, b in spec.degrees), "unequal repeated star sides")
            continue
        yield role, direction


def byte_count(family):
    """All identifiers in one family have fixed physical lengths."""
    word = len(f"urn:tl:{family}:")
    # angle brackets, spaces, dot and LF
    line = 3 * word + 8 + 1 + 8 + 11
    rows = sum(x[role] for role, _ in parts(family) for x in FAMILIES[family].degrees)
    return rows, line * rows


def rows(family):
    """Generate one role table at a time. Interleave center names by leaf rank."""
    spec = FAMILIES[family]
    n = len(spec.degrees)
    for role, direction in parts(family):
        pred = predicate(family, role)
        for j in range(max(d[role] for d in spec.degrees)):
            for c, d in enumerate(spec.degrees):
                if j >= d[role]:
                    continue
                center = identifier(family, "c", c)
                leaf = identifier(family, "ab"[role], j * n + c)
                s, o = (center, leaf) if direction == "o" else (leaf, center)
                yield (f"<{s}> <{pred}> <{o}> .\n").encode("ascii")


def independent_rows(family):
    """Check the row stream via ordinal inversion instead of nested generation."""
    spec = FAMILIES[family]
    n = len(spec.degrees)
    for axis in [0] if spec.same_star else [0, 1]:
        pred = "q" if axis and not spec.repeated else "p"
        prefix = f"<urn:tl:{family}:"
        for i in range(n * max(pair[axis] for pair in spec.degrees)):
            rank, c = divmod(i, n)
            if rank < spec.degrees[c][axis]:
                a = prefix + "c" + str(c).zfill(7) + ">"
                b = prefix + ("b" if axis else "a") + str(i).zfill(7) + ">"
                if spec.directions[axis] == "i":
                    a, b = b, a
                yield " ".join((a, prefix + pred + ">", b, ".\n")).encode("ascii")


def encoded(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode("ascii")


def metadata(families, trillion):
    cases = families_cases(families)
    census = {}
    for family in families:
        spec = FAMILIES[family]
        count, size = byte_count(family)
        census[family] = dict(orientation=spec.directions, repeated=spec.repeated,
                              triples=count, bytes=size, centers=len(spec.degrees),
                              degree_histogram=[[a, b, n] for (a, b), n in
                                                sorted(Counter(spec.degrees).items())])
    info = dict(format=1, trillion=trillion, families=census,
                triples=sum(part["triples"] for part in census.values()),
                bytes=sum(part["bytes"] for part in census.values()),
                scopes=dict(Counter(case["scope"] for case in cases)))
    return info, cases


def digest(data):
    return sha256(data).hexdigest()


def checksums(graph_hash, queries, spec):
    values = [(GRAPH, graph_hash), (QUERIES, digest(queries)), (SPEC, digest(spec))]
    return "".join(f"{h}  {name}\n" for name, h in values).encode("ascii")


def write(folder, families, info, cases):
    folder.mkdir(mode=0o700)
    h = sha256()
    with (folder / GRAPH).open("xb") as f:
        for family in families:
            for line in rows(family):
                f.write(line)
                h.update(line)
    require((folder / GRAPH).stat().st_size == info["bytes"], "graph length")
    spec, queries = encoded(info), encoded(cases)
    for name, data in [(SPEC, spec), (QUERIES, queries), (SEAL, checksums(h.hexdigest(), queries, spec))]:
        with (folder / name).open("xb") as f:
            f.write(data)


def verify(folder, families, info, cases):
    h = sha256()
    count = 0
    with (folder / GRAPH).open("rb") as f:
        for family in families:
            for line in independent_rows(family):
                count += 1
                require(f.read(len(line)) == line, f"wrong graph row {count}")
                h.update(line)
        require(f.read(1) == b"", "extra graph data")
    require(count == info["triples"] and (folder / GRAPH).stat().st_size == info["bytes"],
            "census mismatch")
    spec, queries = encoded(info), encoded(cases)
    expected = checksums(h.hexdigest(), queries, spec)
    for name, data in [(SPEC, spec), (QUERIES, queries), (SEAL, expected)]:
        require((folder / name).read_bytes() == data, f"mismatch in {name}")
    return digest(expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, help="new fixture directory")
    parser.add_argument("--trillion", action="store_true", help="standalone 2**21-edge repeated star")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--plan", action="store_true", help="only print size and case totals")
    group.add_argument("--verify", action="store_true", help="verify an existing fixture")
    args = parser.parse_args()
    if not args.plan and args.directory is None:
        parser.error("directory required except with --plan")
    families = select(args.trillion)
    info, cases = metadata(families, args.trillion)
    print(json.dumps(info, sort_keys=True), flush=True)
    if args.plan:
        return
    if not args.verify:
        write(args.directory, families, info, cases)
    print("fixture_sha=" + verify(args.directory, families, info, cases))


if __name__ == "__main__":
    main()
