"""Check all path-predicate selections and degree denominators on both YAGO v1 views."""

from collections import Counter
import json
from pathlib import Path
import re
from struct import iter_unpack
import subprocess
import sys

from .role_costs import require
from .role_prices import BENCH, REGISTRY, cases, digest, packet


TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"


def terms(path):
    """Exactly the URI path syntax in these two immutable suites."""
    raw = (path / "queries.json").read_bytes()
    manifest = json.loads((path / "manifest.json").read_bytes())
    require(digest(raw) == manifest["queries_sha256"], "query file changed")
    queries = json.loads(raw)
    paths = {label: re.findall(r"<([^<>]+)>[+*]", text) for label, text in queries.items()}
    keys = {iri for uses in paths.values() for iri in uses}
    return {iri: sorted(k for k in queries if iri in paths[k]) for iri in keys}, manifest


def predicates(snapshot, manifest, root):
    """A unique multiplicity determines the matching predicate ID under renaming."""
    nt = root / "graph.nt"
    require(digest(nt.read_bytes()) == manifest["nt"], "different RDF view")
    with nt.open("rb") as stream:
        # The two hash-checked exports have one triple per line and IRI predicates.
        counts = Counter(row.split(None, 2)[1].decode() for row in stream)
    data = (root / "rows.bin").read_bytes()
    fingerprint = digest(data)
    require(f"{fingerprint}  {snapshot}" in (REGISTRY / "README.md").read_text().splitlines(),
            "different SPO view")
    encoded = Counter(p for _, p, _ in iter_unpack("<QQQ", data))
    require(sum(counts.values()) == manifest["triples"] == sum(encoded.values()),
            "unexpected graph size")
    require(sorted(counts.values()) == sorted(encoded.values()), "predicate degrees differ")
    return counts, encoded, data, fingerprint


def degrees(data, codes):
    incidence = {p: (Counter(), Counter()) for p in codes}
    for s, p, o in iter_unpack("<QQQ", data):
        if p in incidence:
            left, right = incidence[p]
            left[s] += 1
            right[o] += 1
    return {p: dict(subjects=len(x), objects=len(y), largest_forward=max(x.values()),
                    largest_reverse=max(y.values())) for p, (x, y) in incidence.items()}


def audit(source, binary):
    result = {}
    for view in ("compact", "expanded"):
        paths, manifest = terms(BENCH / "results/system-yago-v1" / view)
        snapshot = "pilot-" + view
        root = source / ("l4-" + snapshot)
        counts, encoded, raw, fingerprint = predicates(snapshot, manifest, root)
        selected = {}
        for iri in sorted(paths.keys() | {TYPE}):
            local = re.split(r"[/#]", iri)[-1]
            key = snapshot if iri == TYPE else f"{view}-{local}"
            possible = [p for p, n in encoded.items() if n == counts[f"<{iri}>"]]
            require(len(possible) == 1, "no unique predicate multiplicity")
            p = possible[0]
            reference, checksum = packet(key, iri != TYPE)
            require(reference["predicate"] == p and reference["predicate_edges"] == encoded[p],
                    "wrong registry predicate")
            answer = subprocess.check_output([binary.resolve(), root / "rows.bin", str(p)])
            require(digest(answer) == checksum, "reverse BFS packet differs")
            require(key not in result, "repeated selection")
            selected[key] = p
            result[key] = dict(snapshot=snapshot, iri=iri, path_cases=paths.get(iri, []),
                               nt_sha256=manifest["nt"], rows_sha256=fingerprint,
                               query_file_sha256=manifest["queries_sha256"], packet_sha256=checksum,
                               predicate=p, triples=encoded[p])
        stats = degrees(raw, selected.values())
        for name, code in selected.items():
            result[name].update(stats[code])
    require(set(result) == set(cases(True)) | {"pilot-compact", "pilot-expanded"},
            "path panel coverage differs")
    return result


if __name__ == "__main__":
    source, binary = map(Path, sys.argv[1:])
    print(json.dumps(audit(source, binary), indent=2, sort_keys=True))
