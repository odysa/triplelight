"""Screen deterministic path relations for impossible delayed-index decisions."""

import argparse
from collections import Counter, defaultdict, deque
import json
from pathlib import Path
from struct import iter_unpack

from contact_demo import checksum, require
from contact_yago import TRIPLES
from contact_yago_report import receipt


def potential(forward):
    """Pairs admitting a literal meeting before either endpoint hit.

    Skip the three immutable certificate classes. For a direct edge,
    both tapes must still be in the first list. Otherwise use an
    internal vertex on a shortest positive path.
    """
    reverse = {}
    for s in sorted(forward):
        for t in forward[s]:
            reverse.setdefault(t, s)
    for s in sorted(forward):
        adjacent = forward[s]
        if not adjacent:
            continue
        first = min(adjacent)
        reached = set(adjacent)
        todo = deque(t for t in adjacent if t in forward)
        while todo:
            for t in forward[todo.popleft()]:
                if t not in reached:
                    reached.add(t)
                    if t in forward:
                        todo.append(t)
        for t in sorted(reached):
            if first == t or reverse[t] in (s, first):
                continue
            if t not in adjacent or any(
                x < min(s, t) and t in forward.get(x, ()) for x in adjacent
            ):
                yield s, t


def orient(pairs, cap=2):
    """Place each edge against one incidence slot, or produce a dense cut.

    Even IDs denote row vertices and odd IDs column vertices. A failed
    alternating search exposes a closed, saturated set with the pending
    edge internal. Earlier edges never need to be regenerated.
    """
    owned = defaultdict(list)
    elapsed = 0
    for s, t in pairs:
        elapsed += 1
        a, b = 2 * s, 2 * t + 1
        parent = {a: b, b: a}
        reached = [a, b]
        for u in reached:
            if len(owned[u]) < cap:
                while True:
                    v = parent[u]
                    owned[u].append(v)
                    if u in (a, b):
                        break
                    owned[v].remove(u)
                    u = v
                break
            for v in owned[u]:
                if v not in parent:
                    parent[v] = u
                    reached.append(v)
        else:
            require(
                all(len(owned[u]) == cap and all(v in parent for v in owned[u]) for u in reached),
                "unverified density witness",
            )
            columns = sum(u % 2 for u in reached)
            return dict(
                inspected=elapsed,
                excluded=False,
                rows=len(reached) - columns,
                columns=columns,
                internal_at_least=cap * len(reached) + 1,
            )
    require(sum(map(len, owned.values())) == elapsed, "lost orientation charge")
    return dict(inspected=elapsed, excluded=True)


def audit(base):
    original = Path(__file__).resolve().parents[2] / "results/crj-contact/yago"
    header = receipt(original, "ledger")["meta"]
    meta = header["native"]
    text = (base / "graph.nt").read_bytes()
    require(checksum(text) == header["graph"], "wrong triple source")
    names = Counter(line.split(b" ", 2)[1].decode() for line in text.splitlines())
    del text
    raw = (base / "rows.bin").read_bytes()
    require(
        checksum(raw) == meta["dump_sha256"]
        and len(raw) == 24 * TRIPLES
        and meta["encoding"] == "u64le[3]"
        and meta["order"] == "SPO",
        "unsupported input",
    )
    relations = defaultdict(lambda: defaultdict(set))
    for s, p, t in iter_unpack("<QQQ", raw):
        relations[p][s].add(t)
    sizes = {p: sum(map(len, graph.values())) for p, graph in relations.items()}
    require(sorted(sizes.values()) == sorted(names.values()), "different predicate populations")
    frequencies = Counter(names.values())
    unambiguous = {k: label for label, k in names.items() if frequencies[k] == 1}
    results = []
    for p, forward in sorted(relations.items()):
        row = orient(potential(forward))
        if not row["excluded"]:
            row["label"] = unambiguous.get(sizes[p])
        results.append(dict(predicate=p, edges=sizes[p], **row))
    require(sum(r["edges"] for r in results) == TRIPLES, "duplicate input triples")
    return dict(
        dump_sha256=meta["dump_sha256"],
        graph_sha256=header["graph"],
        triples=TRIPLES,
        predicates=len(results),
        excluded=sum(r["excluded"] for r in results),
        excluded_nonempty=sum(r["excluded"] and bool(r["inspected"]) for r in results),
        excluded_edges=sum(r["edges"] for r in results if r["excluded"]),
        results=results,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    print(json.dumps(audit(parser.parse_args().base), indent=2, sort_keys=True))
