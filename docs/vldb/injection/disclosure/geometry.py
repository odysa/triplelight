"""Small graph checks of the three transfers using one-slot and full-size caches."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from .relative import transfers
from ..hydration import anchors, build, conservation, fixtures, verify
from ...cardinality import java, volume_acquire
from audit_pack import require
from prepare import digest


def generated():
    triples = [("a1", "in", "q"), ("a2", "in", "q"), ("a1", "out", "v"), ("a2", "out", "w"),
               ("r", "first", "v"), ("v1", "middle", "v"), ("t", "last", "v1"),
               ("f", "prev", "e"), ("g", "prev", "f"), ("s", "child", "f"), ("s", "tail", "end")]
    for target, n in (("seven", 7), ("three", 3), ("four", 4), ("five", 5)):
        triples.extend((f"leaf{i}", "link", target) for i in range(n))
    encoded = "".join(f"<urn:{a}> <urn:{p}> <urn:{b}> .\n" for a, p, b in triples)
    return fixtures.dataset() + encoded.encode("ascii")


def examples():
    yield from list(fixtures.examples())[:4]
    yield "?x <urn:in> <urn:q> . ?x <urn:out> ?y . ?z <urn:q>* <urn:q>", 2, (-1, 1)
    inner = "<urn:r> <urn:first> ?x . ?y <urn:middle>* ?x . ?z <urn:last> ?y"
    yield inner + " . ?w <urn:link> <urn:seven>", 7, (-1, -1)
    yield inner + " . ?w <urn:link> <urn:three>", 3, (-1, 3)
    last = "?x <urn:prev>* <urn:e> . ?y <urn:child> ?x . ?y <urn:tail> ?z"
    yield last + " . ?w <urn:link> <urn:four>", 4, (-1, -1)
    yield last + " . ?w <urn:link>+ <urn:five>", 5, (-1, 5)


def audit(plan, heads, rows):
    before, facts, claims, seen = [], [], {}, set()
    for i, item in enumerate(rows):
        first = anchors.first(heads[i], seen)
        row = dict(key=i, metrics=item["before"], rows=item["answer"], status="count")
        hints = tuple(n if n > 0 else None for n in item["hints"])
        before.append(row)
        if any(hints):
            claims[str(i)] = conservation.invert(row, plan[i], hints, heads[i], first)
        facts.append(hints if any(hints) else ())
    proposal = SimpleNamespace(hints=facts, claims=claims)
    model = SimpleNamespace(plans=plan, heads=heads)
    checked = {}
    for i, shape, a, b, low, high in transfers(model, before, proposal):
        item = rows[i]
        saving = sum(item["before"][k] - item["after"][k] for k in ("searches", "visits"))
        require(low <= saving <= high, "escaped transfer")
        checked[shape] = dict(original=[a, b], new=[low, high], observed=saving)
    return checked


def trial(tool, directory):
    directory.mkdir()
    samples = list(examples())
    payload = fixtures.request(samples)
    statements = b"".join(line.split(b"\t", 2)[2] + b"\n" for line in payload.splitlines())
    data, graph = directory / "input.nt", directory / "graph.hdt"
    data.write_bytes(generated())
    results = dict(graph=digest(generated()), requests=digest(payload), answers=len(samples))
    for small, label in ((False, "full"), (True, "one_slot")):
        folder = directory / label
        runtime, metadata = build.compile_private(tool, folder, volume_acquire.registration(),
                                                  narrow=small, audit=True)
        if not small:
            java.execute(folder, "tiny", [*runtime, "TinyHdt", data, graph])
        raw = java.execute(folder, "outline", [*runtime, "SeedOutline"], statements)
        keys = java.execute(folder, "positions", [*runtime, "AnchorIndex"], statements)
        plans, heads = verify.plans(samples, raw, keys)
        measured = java.execute(folder, "trace", [*runtime, "TraceCheck", graph], payload)
        pairs = fixtures.parse(measured, samples, 1 if small else 1 << 21)
        checked = audit(plans, heads, pairs["cases"])
        require(set(checked) == ({"dD", "Dsd", "sdD"} if small else {"dD"}), "changed eligibility")
        results[label] = dict(trace=digest(measured), build=metadata, checked=checked)
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("private", type=Path)
    options = cli.parse_args()
    print(json.dumps(trial(options.tool.resolve(), options.private.resolve()), indent=2, sort_keys=True))
