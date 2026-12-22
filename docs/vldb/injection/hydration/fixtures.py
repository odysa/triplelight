"""Exercise cache state and count equality on generated RDF and a deliberately colliding cache."""
import argparse
from pathlib import Path

from .build import compile_private
from ...cardinality import java, volume_acquire, volume_io
from ...cardinality.capture import canonical
from audit_pack import require
from prepare import digest


def dataset():
    triples = [f"<urn:{a}> <urn:p> <urn:{b}> ." for a, b in ("ab", "ac", "bc", "cd", "db", "ee")]
    triples += ["<urn:a> <urn:q> <urn:b> .", '<urn:a> <urn:value> "talk"@en .']
    for lexical in ("1", "01"):
        triples.append(f'<urn:a> <urn:value> "{lexical}"^^<http://www.w3.org/2001/XMLSchema#integer> .')
    return ("\n".join(triples) + "\n").encode("ascii")


def examples():
    head = "<urn:a> <urn:p>+ ?x"
    yield head, 3, (3,)
    yield head, 3, (-1,)
    yield "?x <urn:p>+ <urn:c>", 4, (4,)
    yield head, 3, (3,)
    yield "?x <urn:p> ?y", 6, (6,)
    yield "<urn:a> <urn:q> ?x", 1, (1,)
    yield "<urn:a> <urn:p> ?x . ?x <urn:p> <urn:d>", 1, (1,)
    yield "<urn:a> <urn:value> ?v", 3, (3,)
    yield "?x <urn:p>+ ?y", 13, (13,)
    yield "?x <urn:p>* ?y", 17, (17,)
    yield "?x <urn:p> ?x", 1, (1,)
    yield "?x <urn:p>+ ?x", 4, (4,)
    yield "?x <urn:p>* ?x", 8, (8,)
    yield "?x <urn:p> ?y . ?x <urn:q> ?y", 1, (1,)
    yield "<urn:a> ?p <urn:b>", 2, (2,)
    yield "<urn:absent> <urn:p>* ?v", 1, (1,)
    yield "<urn:absent> <urn:p> ?v", 0, (-1,)
    yield "<urn:other> <urn:no-such-link>? ?v", 1, (1,)
    yield "<urn:a> <urn:p> ?x . ?x <urn:p> ?y", 2, (-1,)
    yield "?x <urn:p> ?y . ?y <urn:p> ?z", 6, (-1,)
    yield "?x <urn:p> ?y . ?y <urn:p> ?z . <urn:a> <urn:value> ?v", 18, (-1, 3)
    yield head + " . <urn:a> <urn:p> ?v", 6, (3, -1)
    yield head + " . <urn:a> <urn:p> ?v", 6, (-1, 2)
    yield head + " . <urn:a> <urn:p> ?v", 6, (3, 2)
    yield head + " . <urn:a> <urn:p>+ ?v", 9, (3, 3)
    # Ground atoms are planned first even though the anchored seed occurs earlier in the text.
    yield head + " . <urn:a> <urn:q> <urn:b>", 3, (1, 3)
    yield head + " . <urn:missing> <urn:q> ?v", 0, (-1, -1)
    yield head, 3, (-1,)


def request(panel):
    data = [f"{n}\t{','.join(map(str, hints))}\tSELECT * WHERE {{ {pattern} }}\n"
            for pattern, n, hints in panel]
    return "".join(data).encode("ascii")


def parse(raw, panel, capacity):
    rows = raw.decode("ascii").splitlines()
    require(len(rows) == len(panel)+2 and rows.pop() == f"E {len(panel)} {capacity} nested", "missing state")
    tag, *both = rows.pop().split()
    cold = volume_io.performance(both[8:], "count")
    warm = volume_io.performance(both[:8], "count")
    require(tag == "B" and warm["hits"] == cold["writes"] == 1 and not warm["visits"] and cold["visits"],
            "lost blind omission witness")
    evidence = []
    for i, (row, (_, n, hints)) in enumerate(zip(rows, panel, strict=True)):
        tag, ordinal, result, *counts = row.split()
        require((tag, ordinal, result) == ("V", str(i), str(n)), "changed result")
        original = volume_io.performance(counts[:8], "count")
        updated = volume_io.performance(counts[8:], "count")
        for key in ("hits", "writes", "lookups"):
            require(original[key] == updated[key], "access drift")
        for key in ("searches", "visits"):
            require(original[key] >= updated[key], "extra graph work")
            if min(hints) >= 0:
                require(updated[key] == 0, "fully replaced")
        evidence.append(dict(answer=n, hints=hints, before=original, after=updated))
    require(evidence[3]["before"]["hits"] == int(capacity > 1), "collision test")
    return dict(cache_slots=capacity, verified=len(rows), rejected="nested",
                blind_omission=dict(retained=warm, omitted=cold), cases=evidence)


def run(tool, folder):
    folder.mkdir()
    registration = volume_acquire.registration()
    nt = folder / "tiny.nt"
    hdt = folder / "tiny.hdt"
    nt.write_bytes(dataset())
    panel = list(examples())
    payload = request(panel)
    result = dict(format="cache-roots-v1", graph=digest(dataset()), payload=digest(payload))
    for name, small in (("pin", False), ("stress", True)):
        work = folder / name
        runtime, info = compile_private(tool, work, registration, narrow=small)
        if not small:
            java.execute(work, "dataset", [*runtime, "TinyHdt", nt, hdt])
        output = java.execute(work, "trace", [*runtime, "TraceCheck", hdt], payload)
        result[name] = dict(build=info, trace=digest(output)) | parse(output, panel, 1 if small else 1 << 21)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("private", type=Path)
    args = cli.parse_args()
    print(canonical(run(args.tool.resolve(), args.private.resolve())).decode("ascii"), end="")
