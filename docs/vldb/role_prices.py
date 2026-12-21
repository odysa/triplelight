"""Rebuild exact event prices or verify the published cuts without the graphs."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from bench.vldb.crj.oracle.cut import Certificate
from .role_costs import price, require, solve


HERE = Path(__file__).resolve().parent
BENCH = HERE.parents[1] / "bench"
REGISTRY = BENCH / "vldb/unified/radical/results/spans/registry"
DEFAULT = BENCH / "results/role-prefix-panels/proofs.json.gz"
YAGO = BENCH / "results/role-prefix-yago"
GRAPHS = ("10m-adaptive", "pilot-citations", "pilot-ontology",
          "pilot-compact", "pilot-expanded")
MODES = ("Raw", "Group", "Coalesced", "Cells", "Marks", "Predicate")
FORMAT = "ordered-role-prefixes-v1"


def cases(yago=False):
    if yago:
        return {f"{view}-{label}": f"pilot-{view}" for view in ("compact", "expanded")
                for label in ("label", "location", "neighbors", "subClassOf")}
    return {graph: graph for graph in GRAPHS}


def archive(yago=False, joint=False):
    root = YAGO if yago else DEFAULT.parent
    return root / ("joint-proofs.json.gz" if joint else "proofs.json.gz")


def digest(blob):
    return sha256(blob).hexdigest()


def _roots(lines, entries, raw):
    prefix, numbers = next(lines).split(" ", 1)
    roots = json.loads(numbers)
    require(prefix == "roots" and len(roots) == 17, "expected roots")
    seen, terms = set(), {}
    for (x, _), r in zip(entries, roots):
        require(type(r) is int and 0 <= r <= len(seen), "bad first-occurrence order")
        require(terms.setdefault(x, r) == r, "one ID split across roots")
        seen.add(r)
    if raw:
        require(len(terms) == len(seen), "raw roots merged")
    return roots


def _record(line, x, y):
    tag, i, j, distance, a, b, *witnesses = line.split()
    require(tag == "pair" and (int(i), int(j)) == (x, y), "bad schedule")
    a, b, distance = int(a), int(b), int(distance)
    require(min(a, b) >= max(1, distance) and distance >= 0, "invalid direct proof")
    require(distance or not witnesses, "meeting for a negative")
    positions = list(map(int, witnesses))
    corners = tuple(zip(positions[::2], positions[1::2], strict=True))
    return distance, Certificate(((0, b), *corners, (a, 0)))


def profiles(events, packet):
    """Unfold the physical roots to every original occurrence and check its distance."""
    require(packet["schema"] == "ordered-positive-17-v1" and packet["outer"] == "left",
            "wrong registry schema")
    lines = iter(events.splitlines())
    header = "input {rows} {predicate} {predicate_edges}".format(**packet)
    require(next(lines) == header, "snapshot differs from registry")
    left, right = packet["left"], packet["right"]
    for side in (left, right):
        require(len(side) == 17 and side == sorted(side), "wrong occurrence order")
        for x, w in side:
            require(type(x) is int and type(w) is int and 0 <= x < 2**64 and w > 0,
                    "bad weighted term")
            require(next(lines) == f"endpoint {x} {w}", "occurrence differs from registry")

    for mode in MODES:
        require(next(lines) == f"mode {mode}", "missing filter")
        xs = _roots(lines, left, mode == "Raw")
        ys = _roots(lines, right, mode == "Raw")
        distances, certs = {}, {}
        for t in range(1 + max(ys)):
            for s in range(1 + max(xs)):
                distances[s, t], certs[s, t] = _record(next(lines), s, t)
        matrix = [[distances[s, t] for t in ys] for s in xs]
        require(matrix == packet["distance"], "positive distances differ")
        positives = [(i, j) for i, row in enumerate(matrix) for j, d in enumerate(row) if d]
        weight = sum(left[i][1] * right[j][1] for i, j in positives)
        require((len(positives), weight) == (packet["pairs"], packet["positive"]),
                "wrong weighted answer")
        direct = {k: Certificate((c.points[0], c.points[-1])) for k, c in certs.items()}
        yield mode, {"direct": direct, "literal": certs}
    require(next(lines, None) is None, "unexpected trailing rows")


def packet(name, yago=False):
    registry = YAGO / "registry" if yago else REGISTRY
    raw = (registry / f"{name}.json").read_bytes()
    return json.loads(raw), digest(raw)


def build(binary, source, *, yago=False, joint=False):
    result = {}
    for graph, snapshot in cases(yago).items():
        reference, checksum = packet(graph, yago)
        path = source / f"l4-{snapshot}" / "rows.bin"
        rows = digest(path.read_bytes())
        expected = f"{rows}  {snapshot}"
        require(expected in (REGISTRY / "README.md").read_text().splitlines(),
                f"unregistered snapshot for {graph}")
        job = [binary.resolve(), path]
        if yago:
            job.append(str(reference["predicate"]))
        if joint:
            job.append("--joint")
        events = subprocess.check_output(job).decode("ascii")
        proofs = {mode: {kind: solve(certs) for kind, certs in rules.items()}
                  for mode, rules in profiles(events, reference)}
        result[graph] = dict(rows=rows, packet=checksum, events=events, proofs=proofs)
    return dict(format=FORMAT, joint=joint, source=digest((HERE / "role_events.rs").read_bytes()),
                graphs=result)


def verify(bundle, *, yago=False, joint=False):
    require(bundle["format"] == FORMAT and set(bundle["graphs"]) == set(cases(yago)),
            "incomplete panel")
    require(bundle.get("joint", False) is joint, "wrong role refinement")
    require(bundle["source"] == digest((HERE / "role_events.rs").read_bytes()),
            "source hash mismatch")
    result = {}
    for graph, snapshot in cases(yago).items():
        data = bundle["graphs"][graph]
        reference, checksum = packet(graph, yago)
        require(checksum == data["packet"], "changed registry")
        expected = f"{data['rows']}  {snapshot}"
        require(expected in (REGISTRY / "README.md").read_text().splitlines(),
                "unregistered snapshot")
        report = {k: reference[k] for k in ("rows", "predicate", "predicate_edges",
                                            "pairs", "positive")}
        report.update(rows_sha256=data["rows"], packet_sha256=checksum,
                      events_sha256=digest(data["events"].encode()))
        modes = {}
        for mode, rules in profiles(data["events"], reference):
            certs = rules["literal"]
            prices = {kind: price(values, data["proofs"][mode][kind])
                      for kind, values in rules.items()}
            require(prices["literal"]["optimum"] <= prices["direct"]["optimum"],
                    "lost a direct proof")
            if modes:
                for key, values in prices.items():
                    require(values["optimum"] <= modes["Raw"][key]["optimum"],
                            "prefix transport failed")
            prices.update(sources=len({s for s, _ in certs}), targets=len({t for _, t in certs}),
                          corners=sum(len(c.points) - 2 for c in certs.values()))
            modes[mode] = prices
        report["modes"] = modes
        result[graph] = report
    return dict(format=FORMAT, joint=joint, source=bundle["source"], graphs=result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proofs", type=Path)
    parser.add_argument("--joint", action="store_true")
    parser.add_argument("--yago", action="store_true")
    parser.add_argument("--rebuild", nargs=2, type=Path, metavar=("BINARY", "SOURCE"))
    args = parser.parse_args()
    path = args.proofs or archive(args.yago, args.joint)
    opts = dict(yago=args.yago, joint=args.joint)
    if args.rebuild:
        bundle = build(*args.rebuild, **opts)
        result = verify(bundle, **opts)
        encoded = json.dumps(bundle, sort_keys=True, separators=(",", ":")).encode()
        path.write_bytes(gzip.compress(encoded, mtime=0))
    else:
        result = verify(json.loads(gzip.decompress(path.read_bytes())), **opts)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
