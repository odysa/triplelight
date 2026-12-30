"""Reconstruct the original checksummed TSV from measured results, never from oracle rows."""
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fixture
import run
from run import check, digest


def compress(text):
    # Keep this export reversible, including the arbitrary order of each measured bag.
    lines = iter(text.splitlines())
    calls = []
    terms = set()
    for header in lines:
        count = int(header.split("\t")[-1])
        rows = [next(lines) for _ in range(count)]
        cells = [v for row in rows for v in row.split("\t")]
        terms.update(cells)
        calls.append((header, cells, sha256(("\n".join([header] + rows) + "\n").encode()).hexdigest()))
    vocab = sorted(terms)
    ids = {cell: str(i) for i,cell in enumerate(vocab)}
    encoded = []
    for header,cells,pin in calls:
        payload = ",".join(ids[c] for c in cells) or "-"
        encoded.append("\t".join([header,pin,payload]))
    return "\n".join(vocab) + "\n", "\n".join(encoded) + "\n"


def expand(tokens, packed):
    vocab = tokens.splitlines()
    check(vocab == sorted(set(vocab)) and all(v and "\t" not in v for v in vocab), "bad vocabulary")
    lines = []
    for line in packed.splitlines():
        fields = line.split("\t")
        check(len(fields) == 8, "bad block")
        width = len(fields[4].split(","))
        pin, payload = fields[-2:]
        indices = [] if payload == "-" else list(map(int, payload.split(",")))
        check(len(indices) == int(fields[5])*width and all(0 <= i < len(vocab) for i in indices), "bad cell")
        cells = [vocab[i] for i in indices]
        block = ["\t".join(fields[:6])]
        block.extend("\t".join(cells[i:i+width]) for i in range(0,len(cells),width))
        check(sha256(("\n".join(block)+"\n").encode()).hexdigest() == pin, "call digest")
        lines.extend(block)
    raw = "\n".join(lines) + "\n"
    check(compress(raw) == (tokens,packed), "noncanonical evidence")
    return raw


def history():
    # Original pre-publication receipt, result, and injected test, separately anchored.
    for name,pin in [
        ("run.json", "7b6358a060727272a79e95b004cf50554c37e367bb8e85abc060ecd39bf406f6"),
        ("verified.json", "075934881e23b1db25809bf715676bebc0b0ea112025fec6624682205171209f"),
        ("semantics698.rs", "a55e15c9023d19a1c6aa681392eb0f420d869cfabd5239ae7eb71ce8aa67653b"),
    ]:
        check(digest(HERE / name) == pin, name)
    meta = json.loads((HERE / "run.json").read_text())
    check(meta["inputs"] == json.loads((HERE / "source.json").read_text()), "source inputs")
    check(meta["cargo_rc"] == 0 and meta["command"] == run.CARGO, "native status")
    check(meta["writer_sha256"] == run.WRITER, "historical binary")
    check(meta["writer_source"] == run.WRITER_SOURCE, "writer source")
    expected = json.loads((HERE / "verified.json").read_text())
    graph = fixture.suite()[1]
    payload = run.streams(graph)
    tokens = (HERE / "cells.txt").read_text()
    packed = (HERE / "answers.tsv").read_text()
    raw = expand(tokens, packed)
    pages = (HERE / "pages.tsv").read_text()
    orders = (HERE / "orders.tsv").read_text()
    result = run.outcomes(raw)
    result.update(run.storage(graph, orders, pages))
    result["seg"] = sha256(payload["graph.seg"]).hexdigest()
    result["evidence"] = {
        "terms.tsv": sha256(payload["terms.tsv"]).hexdigest(),
        "outcomes.tsv": sha256(raw.encode()).hexdigest(),
        "pages.tsv": digest(HERE / "pages.tsv"), "orders.tsv": digest(HERE / "orders.tsv"),
    }
    # Compressed dictionary bytes were compared by the live reader.
    # This replay regenerates the complete ID map instead of decompressing them.
    check(expected.pop("dictionary") == "36ff442498b43ca3d2cedab04c50b557ce5164a0edf2451f719ef569ce60b120", "dictionary")
    check(result == expected, "historical mismatch")
    return result, raw, tokens, packed, orders, pages


def reject_mutants(raw, tokens, packed, orders, pages):
    def reject(function, *args):
        try:
            function(*args)
        except ValueError:
            return
        raise AssertionError(f"accepted mutation in {function.__name__}")

    graph, cases = fixture.suite()[1:]
    order = "\n".join("\t".join(row) for row in cases["iri_order"][3])
    lines = raw.splitlines()
    swapped = lines.copy()
    swapped[1],swapped[2] = lines[2],lines[1]
    check(run.outcomes("\n".join(swapped)+"\n") == run.outcomes(raw), "valid bag permutation")
    # Bypass file and call checksums to exercise answer checks directly.
    changed = [
        raw+"\n", raw[:-6], raw.replace("\tok\t","\terror\t",1),
        raw.replace("V5\towned", "SEG\towned", 1), raw.replace("s,p,o\t", "p,s,o\t", 1),
        raw.replace("_:left", "_:right", 1), raw.replace('"02"^^', '"2"^^', 1),
        raw.replace(order, "\n".join(order.splitlines()[::-1]), 1),
        raw.replace("\n"+lines[1]+"\n", "\n"+lines[2]+"\n", 1),
        raw.replace("\ntrue\n", "\nfalse\n", 1),
    ]
    for mutant in changed:
        reject(run.outcomes, mutant)
    reject(expand, tokens, packed.replace("V5\towned", "MEM\towned", 1))
    reject(expand, tokens+tokens, packed)
    reject(run.storage, graph, orders.split("\n", 1)[1], pages)
    reject(run.page_checks, pages.split("\n", 1)[1], graph)
    reject(run.page_checks, pages.replace("\t0\t32\t24\t", "\t0\t32\t23\t", 1), graph)
    reject(run.page_checks, pages.replace("\t0\tfalse\t0\t0\n", "\t8\tfalse\t0\t0\n", 1), graph)
    reject(run.streams, graph[1:])
    # Keep the same predicates, vocabulary and population. Change one edge.
    a,p,c,f = map(fixture.term, ("a","p","c","f"))
    reject(run.streams, sorted((a,p,f) if edge == (a,p,c) else edge for edge in graph))
    return len(changed)+8


if __name__ == "__main__":
    run.check_seal()
    result, *records = history()
    count = reject_mutants(*records)
    print(f'{result["calls"]} SPARQL calls, {result["page_calls"]} pages, '
          f'{result["prefixes"]} prefixes, {count} rejected mutations')
