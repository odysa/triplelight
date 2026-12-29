"""Independent checker for the fixed synthetic grammar. No engine or acquisition-kit imports."""

from collections import Counter, defaultdict
import json
import re
from packet import check

BASE = {"01": "urn:u:", "02": "https://example.org/union/"}
PANEL = frozenset(
    "base swapped duplicate blank_mixed no_candidates mixed mixed_reverse skew acyclic dense eight".split()
)
WINDOW = {"slice", "slice_swapped"}
CONTEXT = {
    "single": "?x <b>+ ?x .",
    "sequence": "?x (<a>|(<b>/<b>))+ ?x .",
    "inverse_arm": "?x (<a>|^<b>)+ ?x .",
    "blank_join": "?x <blank0> ?y . ?x (<blank0>|<blank1>)+ ?x .",
    "prebound": "VALUES ?x { <a> <a> <tail> <z> <root> } ?x (<a>|<b>)+ ?x .",
    "constant": "?x (<a>|<b>)+ <a> .",
    "selective": "?x (<a>|<b>)+ ?x . FILTER(?x = <a>)",
    "identity": "?x (<a>|<b>)* ?x .",
}


def nodes(relation):
    return {u for edge in relation for u in edge}


def backwards(adjacency, roots, excluded):
    found = set()
    stack = list(roots)
    while stack:
        u = stack.pop()
        if u not in excluded and u not in found:
            found.add(u)
            stack.extend(adjacency.get(u, ()))
    return found


def returns(relation):
    """Two full graph sweeps. No domain pruning, Tarjan state or per-root path evaluation."""
    adj = defaultdict(list)
    rev = defaultdict(list)
    for u, v in relation:
        adj[u].append(v)
        rev[v].append(u)
    finish = []
    seen = set()
    for root in adj:
        if root in seen:
            continue
        stack = [(root, False)]
        while stack:
            u, exit_now = stack.pop()
            if exit_now:
                finish.append(u)
            elif u not in seen:
                seen.add(u)
                stack.append((u, True))
                stack.extend((v, False) for v in adj.get(u, ()))
    assigned = set()
    yes = set()
    for u in reversed(finish):
        if u in assigned:
            continue
        component = backwards(rev, [u], assigned)
        assigned.update(component)
        if len(component) > 1 or (u, u) in relation:
            yes.update(component)
    check(assigned == seen, "component partition")
    return yes


def graph(data, n):
    g = defaultdict(set)
    prefix = "<" + BASE[n]
    lines = data.splitlines()
    check(lines == sorted(lines) and data.endswith("\n"), "graph layout")
    for line in lines:
        u, p, v, dot = line.split(" ")
        check(dot == "." and p.startswith(prefix) and p.endswith(">"), "synthetic triple")
        check(all(x.startswith((prefix, "_:")) for x in (u, v)), "node")
        arm = p.replace(prefix, "<")
        pair = u.replace(prefix, "<"), v.replace(prefix, "<")
        check(pair not in g[arm], "duplicate graph edge")
        g[arm].add(pair)
    return dict(g)


def contextual(g, name):
    a, b = g["<a>"], g["<b>"]
    rel = a | b
    if name == "identity":
        return set().union(*(nodes(r) for r in g.values()))
    if name == "single":
        return returns(b)
    if name == "sequence":
        return returns(a | {(u, v) for u, x in b for y, v in b if x == y})
    if name == "inverse_arm":
        return returns(a | {(v, u) for u, v in b})
    if name == "blank_join":
        cyclic = returns(g["<blank0>"] | g["<blank1>"])
        return [u for u, _ in g["<blank0>"] if u in cyclic]
    if name == "constant":
        rev = defaultdict(set)
        for u, v in rel:
            rev[v].add(u)
        return backwards(rev, rev["<a>"], set())
    cyclic = returns(rel)
    if name == "prebound":
        return [u for u in ("<a>", "<a>", "<tail>", "<z>", "<root>") if u in cyclic]
    check(name == "selective", "unknown modifier")
    return cyclic & {"<a>"}


def expected(g, n, name, case):
    text = case["query"].replace("<" + BASE[n], "<")
    if name in CONTEXT:
        check(text == "SELECT ?x WHERE { " + CONTEXT[name] + " }", "context grammar")
        check(not case["order"] and case["stats"] is None, "bag-only context")
        return sorted(contextual(g, name))
    tail = " LIMIT 2 OFFSET 1" if name in WINDOW else " ORDER BY ?x" if name == "ordered" else ""
    outer = name == "outer_reverse"
    left = "SELECT ?x WHERE { ?x " + ("^(" if outer else "") + "("
    right = ")" + ("+" if not outer else "+)") + " ?x . }" + tail
    check(text.startswith(left) and text.endswith(right) and case["order"], "positive grammar")
    predicates = text[len(left) : -len(right)].split("|")
    check(
        len(predicates) >= 2 and all(re.fullmatch("<[A-Za-z0-9]+>", p) for p in predicates), "direct links"
    )
    rels = [g.get(p, set()) for p in predicates]
    rel = set().union(*rels)
    members = returns(rel)
    candidates = {u for u, _ in rel} & {v for _, v in rel}
    check(members <= candidates, "unpruned inclusion")
    check(
        case["stats"]
        == dict(arms=len(g.keys() & set(predicates)), candidates=len(candidates), rows=len(members)),
        "expected counts",
    )
    rows = []
    for arm in rels:
        hit = {u for u, _ in arm} & members
        rows.extend(sorted(hit))
        members.difference_update(hit)
    check(not members, "unvisited root")
    if name in WINDOW:
        return rows[1:3]
    return sorted(rows) if name == "ordered" else rows


def validate(data, n, cases):
    g = graph(data, n)
    for name, case in cases.items():
        target = [v.replace("<" + BASE[n], "<") for v in case["expected"]]
        check(expected(g, n, name, case) == target, "truth " + name)


def canonical(rows, ordered):
    if ordered:
        ids = {}
        return [ids.setdefault(v, len(ids)) if v.startswith("_:") else v for v in rows]
    counts = Counter(rows)
    return sorted((x, k) for x, k in counts.items() if not x.startswith("_:")), sorted(
        k for x, k in counts.items() if x.startswith("_:")
    )


def unique(items):
    check(len(dict(items)) == len(items), "duplicate JSON key")
    return dict(items)


def response(case, raw):
    check(0 < len(raw.encode()) <= 33554432, "answer byte cap")
    table = json.loads(raw, object_pairs_hook=unique)
    check(
        set(table) == {"head", "results"}
        and table["head"] == {"vars": ["x"]}
        and set(table["results"]) == {"bindings"},
        "schema",
    )
    rows = table["results"]["bindings"]
    check(type(rows) is list and len(rows) <= 100000, "row cap")
    result = []
    for binding in rows:
        check(set(binding) == {"x"} and set(binding["x"]) == {"value", "type"}, "binding")
        cell = binding["x"]
        v = cell["value"]
        check(type(v) is str and v and cell["type"] in ("uri", "bnode"), "term")
        result.append("<" + v + ">" if cell["type"] == "uri" else "_:" + v)
    for ordered in {False, True} if case["order"] else {False}:
        check(canonical(result, ordered) == canonical(case["expected"], ordered), "binding bag or order")
    return len(rows)
