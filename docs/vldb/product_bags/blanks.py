"""Canonicalize projected typed bags up to one global blank-node bijection."""

from collections import Counter, defaultdict
from itertools import permutations
from math import factorial
import json

from bench.vldb.run_queries import canonical
from .partition import finest, marginal, require

MAX_LINKED = 6
MAX_WORK = 2_000_000


def token(x):
    """Keep all concrete lexical information. Never coerce literal datatypes."""
    require(type(x) is dict and type(x.get("value")) is str, "untyped binding")
    if x.get("type") in ("uri", "bnode"):
        require(set(x) == {"type", "value"} and x["value"], "bad identifier")
        if x["type"] == "bnode":
            return 1, x["value"]
    else:
        require(x.get("type") == "literal", "unsupported RDF term")
        metadata = set(x) - {"type", "value"}
        require(metadata in (set(), {"datatype"}, {"xml:lang"}), "bad literal metadata")
        require(all(type(x[k]) is str and x[k] for k in metadata), "bad literal annotation")
    return 0, json.dumps(x, sort_keys=True, separators=(",", ":"))


def groups(edges):
    """Connected components of blank co-occurrence, including isolated labels."""
    adj = defaultdict(set)
    for row in edges:
        ids = [x for tag, x in row if tag]
        if ids:
            for v in ids:
                adj[ids[0]].add(v)
                adj[v].add(ids[0])
    unseen = set(adj)
    while unseen:
        pending = [unseen.pop()]
        labels = []
        while pending:
            first = pending.pop()
            labels.append(first)
            for other in adj[first]:
                if other in unseen:
                    unseen.remove(other)
                    pending.append(other)
        yield tuple(sorted(labels))


def components(bag, blocks):
    """Every record that mentions blanks belongs to exactly one component."""
    records = []
    for index, block in enumerate(blocks):
        for row, count in marginal(bag, block).items():
            if any(tag for tag, _ in row):
                records.append((index, row, count))
    clusters = list(groups(row for _, row, _ in records))
    owner = {v: i for i, cluster in enumerate(clusters) for v in cluster}
    assigned = [[] for _ in clusters]
    for entry in records:
        label = next(x for tag, x in entry[1] if tag)
        assigned[owner[label]].append(entry)
    for cluster, entries in zip(clusters, assigned, strict=True):
        yield cluster, entries


def local(labels, entries):
    """Return a minimum signature and a witnessing local naming."""

    def signature(order):
        names = {label: i for i, label in enumerate(order)}

        def row_key(row):
            return tuple((1, names[x]) if tag else (0, x) for tag, x in row)

        return tuple(sorted((index, row_key(row), count) for index, row, count in entries))

    return min((signature(order), order) for order in permutations(labels))


def bijection(bag, blocks, stats):
    parts = list(components(bag, blocks))
    size = max((len(labels) for labels, _ in parts), default=0)
    stats["component_width"] = size
    if size > MAX_LINKED:
        return "linked_blanks", None
    cost = sum(
        factorial(len(labels)) * sum(len(row) for _, row, _ in entries) for labels, entries in parts
    )
    stats["rename_work"] = cost
    if cost > MAX_WORK:
        return "blank_budget", None
    names = {}
    for _, order in sorted(local(*part) for part in parts):
        for label in order:
            names[label] = f"b{len(names)}"
    return "renamed" if names else "typed", names


def normalize(names, rows):
    """Only accept complete projections. A resource refusal has no answer digest."""
    rows = list(rows)
    schema = tuple(sorted(names))
    require(schema and len(schema) == len(set(schema)), "bad projection")
    bag = Counter()
    for row in rows:
        require(row.keys() == set(schema), "projection mismatch")
        bag[tuple(token(row[k]) for k in schema)] += 1
    parts = finest(bag, len(schema))
    stats = dict(
        rows=sum(bag.values()),
        distinct=len(bag),
        blank_cells=sum(n * sum(t for t, _ in row) for row, n in bag.items()),
        raw_width=max(map(len, groups(bag)), default=0),
        factors=len(parts.blocks),
        calls=parts.calls,
        widest_prefix=parts.widest_prefix,
    )
    status, labels = bijection(bag, parts.blocks, stats)
    stats["status"] = status
    if labels is None:
        return stats
    stats["blanks"] = len(labels)
    coded = [
        {k: dict(v, value=labels[v["value"]]) if v["type"] == "bnode" else v for k, v in row.items()}
        for row in rows
    ]
    payload = dict(head=dict(vars=schema), results=dict(bindings=coded))
    count, stats["sha256"] = canonical(json.dumps(payload), ordered=False)
    require(count == stats["rows"], "row loss")
    return stats
