"""Check inferred warm-cache work intervals against measured differences on generated data."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import re

from . import account, anchors, binding, conservation, fixtures, refine
from .build import compile_private
from .. import grammar
from ..factor_span import require
from ...cardinality import java, volume_acquire
from prepare import digest


def paired():
    """Direct degree multiplied by an independent closure with one fresh leaf."""
    edges = [tuple(e) for e in ("ab", "ac", "bc", "cd", "db", "ee")]
    for source, (path, kind), reverse in product("abcde", (
        ("<urn:p>*", "*"), ("<urn:p>+", "+"), ("<urn:p>?", "?"), ("(<urn:p>|<urn:p>)+", "+")
    ), (False, True)):
        seeds = {source} if kind != "+" else set()
        pending = {source}
        for _ in range(1 if kind == "?" else 6):
            next_step = {v for u, v in edges if u in pending}
            seeds |= next_step
            pending = next_step
        count = sum((b if reverse else a) in seeds for a, b in edges)
        require(count > 0, "unexpected empty fixture")
        leaf = "?z <urn:p> ?y" if reverse else "?y <urn:p> ?z"
        body = f"<urn:{source}> {path} ?y . {leaf}"
        left = "<urn:a> <urn:value> ?x"
        yield f"{left} . {body}", count * 3, (3, -1)
        yield f"{body} . {left}", count * 3, (-1, 3)


def plans(samples, raw, layout):
    lines = list(reversed(raw.splitlines()))
    result, registration, cases = {}, dict(roster=list(range(len(samples))), syntax={}), {}
    for index, (pattern, _, _) in enumerate(samples):
        # The local grammar reserves the ?x<digits> spelling for explicit variables.
        renamed = re.sub(rb"\?([a-z])\b", lambda m: b"?x" + str(m[1][0]).encode(), pattern.encode())
        clause, = grammar.branches(renamed)
        seeds = tuple(binding.components(clause, {}))
        tag, ordinal, *tags = lines.pop().decode().split()
        require(tag == "S" and int(ordinal) == index and tags == [s.tag() for s in seeds], "seed mismatch")
        arcs = [lines.pop() for _ in clause.required]
        require(binding.same_terms(clause, arcs), "atom mismatch")
        registration["syntax"][index] = ["ready", 1, len(arcs), None, len(seeds), None]
        result[index] = seeds
        cases[index] = [clause]
    require(lines == [f"E {len(samples)}".encode()], "incomplete shape record")
    heads, _ = anchors.parse(layout, registration, cases, result)
    return result, heads


def validate(panel, plans, heads):
    seen, stats = set(), Counter()
    for index, case in enumerate(panel["cases"]):
        first = anchors.first(heads[index], seen)
        hints = tuple(n if n >= 0 else None for n in case["hints"])
        if not case["answer"] or not any(hints):
            continue
        original = case["before"]
        row = dict(status="count", rows=case["answer"], metrics=original)
        verified = sum(original[k] - case["after"][k] for k in ("searches", "visits"))
        seeds = plans[index]
        low, high = account.interval(seeds, hints, original)
        params = (row, seeds, hints, heads[index], first)
        prior = refine.refine(*params)
        final = conservation.invert(*params)
        require(low <= prior["lower"] <= final["lower"] <= verified
                <= final["upper"] <= prior["upper"] <= high, "unsafe accounting")
        stats.update(checked=1, exact=final["exact"], verified=verified,
                     lower=final["lower"], upper=final["upper"], ruled_out=final["rejected"])
    return stats


def run(tool, folder):
    folder.mkdir()
    registration = volume_acquire.registration()
    samples = [*fixtures.examples(), *paired()]
    commands = fixtures.request(samples)
    queries = b"".join(line.split(b"\t", 2)[2] + b"\n" for line in commands.splitlines())
    nt = folder / "data.nt"
    hdt = folder / "data.hdt"
    nt.write_bytes(fixtures.dataset())
    result = dict(format="substitution-inversion-fixtures-v1", questions=len(samples),
                  graph=digest(nt.read_bytes()), commands=digest(commands))
    for name, small in (("pin", False), ("stress", True)):
        destination = folder / name
        runtime, meta = compile_private(tool, destination, registration, narrow=small, audit=True)
        if not small:
            java.execute(destination, "tiny", [*runtime, "TinyHdt", nt, hdt])
        raw = java.execute(destination, "outline", [*runtime, "SeedOutline"], queries)
        layout = java.execute(destination, "positions", [*runtime, "AnchorIndex"], queries)
        history = java.execute(destination, "trace", [*runtime, "TraceCheck", hdt], commands)
        panel = fixtures.parse(history, samples, 1 if small else 1 << 21)
        costs = validate(panel, *plans(samples, raw, layout))
        result[name] = dict(verified=panel["verified"], costs=costs, source=meta, trace=digest(history),
                            positions=digest(layout), syntax=digest(raw))
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("private", type=Path)
    args = cli.parse_args()
    print(json.dumps(run(args.tool.resolve(), args.private.resolve()), indent=2, sort_keys=True))
