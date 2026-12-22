"""Cross-check the supplemental incidence calculation on tiny independent graphs."""
import argparse
import json
from pathlib import Path

from . import guarded, java, pair_fixture, pair_plan
from audit_pack import require
from prepare import digest

QUERY = b"SELECT * WHERE { ?x1 <u:P> ?x2 . ?x3 <u:Q> ?x4 . <u:A> <u:P> ?x2 . }"


def fixtures():
    seed = [("A", "P", "A"), ("A", "P", "d"), ("s", "P", "d"), ("s", "P", "A"),
            ("v", "P", "v"), ("A", "Q", "A"), ("s", "Q", "d"), ("b", "Q", "s")]
    yield "coincident", seed
    yield "missing-anchor", [("B", "P", "Z"), ("Z", "Q", "A")]
    yield "missing-member", [("A", "R", "B"), ("B", "Q", "A")]
    yield "missing-other", [("A", "P", "Z"), ("B", "P", "Z")]
    yield "no-seed", [("A", "Q", "A"), ("B", "P", "Z")]
    terms = [f'"{value}"^^<{pair_fixture.INTEGER}>' for value in ("1", "01")]
    terms.extend(['"label"@en', '"label"@fr', '"opaque"^^<u:type>'])
    typed = [("A", "P", terms[x]) for x in (0, 3, 4)]
    typed.extend(("B", "P", term) for term in terms)
    typed.extend([("B", "Q", "A"), ("A", "Q", terms[1])])
    yield "terms", typed
    wide = [(s, "P", f"o{i}") for s in ("A", "b", "c", "d") for i in range(130)]
    yield "cross-words", wide + [("m", "Q", f"o{i}") for i in range(30)]


def explicit(graph):
    require(len(set(graph)) == len(graph), "duplicate input")
    # A direct enumeration of all three BGP binding positions.
    return sum(1 for _, p, obj in graph if p == "P" for a, z, term in graph
               if (a, z, term) == ("A", "P", obj) for _, q, _ in graph if q == "Q")


def trial(tool, folder):
    folder.mkdir()
    runtime = guarded.compile_guard(tool, folder)
    pair_plan.forms(QUERY, guarded.SHAPE)
    results = {}
    for name, graph in fixtures():
        payload = "".join(" ".join(map(pair_fixture.iri, triple)) + " .\n" for triple in graph).encode()
        nt = folder / f"{name}.nt"
        hdt = nt.with_suffix(".hdt")
        nt.write_bytes(payload)
        java.execute(folder, name + "-build", [*runtime, "TinyHdt", nt, hdt])
        invocation = [*runtime, "GuardedCount", hdt, str(len(graph)), "fixture"]
        raw = java.execute(folder, name, invocation, QUERY + b"\n")
        stats = guarded.decode(raw, fixture=True)
        expected = explicit(graph)
        require(stats["rows"] == expected and stats["domain"]["triples"] == len(graph), "explicit mismatch")
        arq = pair_fixture.arq(runtime, folder, name, hdt, len(graph), [QUERY.decode()], [expected])
        results[name] = dict(data_sha256=digest(payload), stream=raw.decode().splitlines(),
                             explicit=expected, arq=arq)
    return dict(query=QUERY.decode(), cases=results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    print(json.dumps(trial(args.tool, args.folder), indent=2, sort_keys=True))
