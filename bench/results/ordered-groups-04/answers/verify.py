"""Offline replay of the captured query, ordered result and ARQ response commitments."""

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate
import truth
from fixtures import ROOT, need, requests, sha


def closure(graph, q):
    """Warshall over the normalized x-to-y relation. Positive paths start with actual edges."""
    edges = graph.inverse if (q.start == "?y") ^ q.reverse else graph.forward
    reachable = {src: set(dst) for src, dst in edges[q.prop].items()}
    for middle, after in reachable.items():
        for target_set in reachable.values():
            if middle in target_set:
                target_set.update(after)
    return reachable


def ranked(graph, q, expected):
    """Independent cell expansion for these six ordinary atoms and one positive path."""
    select, left, family, origin, witness, right = q.atoms
    (seed,) = graph.inverse[select[1]][select[2]]
    sources = graph.forward[left[1]][seed]
    targets = graph.forward[right[1]][seed]
    evidence = (graph.inverse if witness[2] == "?x" else graph.forward)[witness[1]]
    target_rank = {iri: i for i, iri in enumerate(sorted(targets, reverse=True))}
    adjacency = closure(graph, q)
    prefixes = defaultdict(list)
    outer_keys = defaultdict(set)
    cells = []
    all_y = set()
    copies = 0
    for x in sources:
        (name,) = graph.forward[family[1]][x]
        (suffix,) = graph.forward[origin[1]][x]
        weight = len(evidence[x])
        selected = targets & adjacency[x]
        need(weight and selected, "unexpected inactive source")
        copies += weight
        all_y.update(selected)
        prefix = (name, x) if expected["ordering"] == "resolved" else (name,)
        hidden = (x,) if expected["ordering"] == "blocked" else ()
        outer_keys[prefix].add((*hidden, suffix))
        prefixes[prefix].append(frozenset(selected))
        for y in selected:
            key = (*prefix, target_rank[y], *hidden, suffix)
            cells.append((key, (y, name, suffix), weight))
    counts = dict(
        candidates=copies * len(targets),
        matches=len(cells),
        encoded=copies + len(all_y),
        inner=len(all_y),
        prefixes=len(prefixes),
        runs=sum(len(frozenset.union(*ms)) for ms in prefixes.values()),
        mixed=sum(len(set(ms)) > 1 for ms in prefixes.values()),
        incompatible=sum(len(keys) > 1 for keys in outer_keys.values()),
    )
    for key, value in counts.items():
        need(value == int(expected[key]), f"{expected['name']} changed {key}")
    return [row for _, row, weight in sorted(cells) for _ in range(weight)]


def arq_status(name, rows):
    """Recreate the recorded ARQ 5.4.0 JSON layout for this fixed ASCII-IRI projection."""
    header = (
        b'{ "head": {\n    "vars": [ "y" , "name" , "suffix" ]\n  } ,\n  "results": {\n    "bindings": [\n'
    )
    trailer = b"\n    ]\n  }\n}\n"
    digest = hashlib.sha256(header)
    size = len(header) + len(trailer)
    chunks = {}
    for index, row in enumerate(rows):
        if row not in chunks:
            fields = [
                f'        "{var}": {{ "type": "uri" , "value": {json.dumps(term)} }}'
                for var, term in zip(truth.COLUMNS, row, strict=True)
            ]
            chunks[row] = ("      { \n" + " ,\n".join(fields) + "\n      }").encode("ascii")
        if index:
            digest.update(b" ,\n")
            size += 3
        digest.update(chunks[row])
        size += len(chunks[row])
    digest.update(trailer)
    return f"{name}\tok\t{size}\t{digest.hexdigest()}\n"


def table(raw):
    return list(csv.DictReader(raw.decode("ascii").splitlines(), delimiter="\t"))


def receipts(base, summary, status):
    raw = status.encode("ascii")
    marker = (
        f"ARQ 5.4.0\t{summary['graph_sha256']}\t{summary['requests_sha256']}\t"
        f"{summary['cases']}\t{sha(raw)}\n"
    ).encode("ascii")
    need((base / "jena.tsv").read_bytes() == raw, "ARQ status or response mismatch")
    need((base / "jena.complete").read_bytes() == marker, "ARQ completion mismatch")


def verify(scale, lock=None):
    data = generate.payload(scale, lock)
    summary = json.loads(data["manifest.json"])
    graph = truth.Graph(data["graph.nt"])
    need(graph.count == summary["triples"], "RDF cardinality")
    expected, metrics = table(data["expected.tsv"]), table(data["diagnostics.tsv"])
    status = "name\tstatus\tbytes\tsha256\n"
    totals = Counter()
    for job, exp, stat in zip(requests(), expected, metrics, strict=True):
        need(job.name == exp["name"] == stat["name"], "case order")
        for field in ("category", "profile", "mask", "ordering"):
            need(exp[field] == stat[field] == getattr(job, field), "case metadata")
        query = truth.parse(job.text)
        rows, count = truth.answer(graph, query)
        alternate = ranked(graph, query, stat)
        need(count == int(stat["candidates"]) and rows == alternate, f"{job.name} independent order")
        size, digest = truth.commitment(rows)
        need(len(rows) == int(exp["rows"]) == int(stat["rows"]), f"{job.name} rows")
        need(size == int(exp["body_bytes"]) == int(stat["body_bytes"]), f"{job.name} size")
        need(digest == exp["sha256"] == exp["body_sha256"], f"{job.name} ordered digest")
        need(truth.commitment(sorted(rows))[1] == stat["bag_sha256"], f"{job.name} bag digest")
        status += arq_status(job.name, alternate)
        totals.update(cases=1, rows=len(rows), body_bytes=size)
    receipts(ROOT / scale, summary, status)
    need(all(value == summary[k] for k, value in totals.items()), "panel totals")
    return {"scale": scale, **totals, "arq_status_sha256": sha(status.encode())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", type=Path, help="also verify the public Cargo.lock projection")
    args = parser.parse_args()
    for panel in ("small", "large"):
        print(json.dumps(verify(panel, args.lock), sort_keys=True))
