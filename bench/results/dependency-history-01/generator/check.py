"""Check the exported RDF and panel answers independently, optionally against SPARQL JSON."""
import argparse
from collections import defaultdict, deque
import json
from pathlib import Path
import re
import struct


def need(ok, why):
    if not ok:
        raise ValueError(why)


def table(root, name):
    rows = (root / (name + ".tsv")).read_text(encoding="ascii").splitlines()
    names = rows[0].split("\t")
    need(len(set(names)) == len(names), name)
    return [dict(zip(names, line.split("\t"), strict=True)) for line in rows[1:]]


def index(rows, *keys):
    grouped = {}
    for r in rows:
        k = tuple(r[key] for key in keys)
        need(k not in grouped, "duplicate key")
        grouped[k] = r
    return grouped


def fixed_point(edges):
    """Iteratively append one RDF edge. The first frontier contains exactly the triples."""
    links = defaultdict(set)
    for x, y in edges:
        links[x].add(y)
    depth = 0
    frontier, distances = set(edges), {}
    while frontier:
        depth += 1
        distances.update(dict.fromkeys(frontier, depth))
        frontier = {(x,z) for x,y in frontier for z in links[y]} - distances.keys()
    return distances


def mincut(pairs, left, right):
    """Independent weighted cover lower bound by integral augmenting paths."""
    residual = defaultdict(lambda: defaultdict(int))
    limit = sum(left.values()) + sum(right.values()) + 1
    for x, y in pairs:
        residual["start"][("F", x)] = left[x]
        residual[("F", x)][("R", y)] = limit
        residual[("R", y)]["end"] = right[y]
    value = 0
    while True:
        q, parent = deque(["start"]), {"start": None}
        while q and "end" not in parent:
            u = q.popleft()
            for v, cap in residual[u].items():
                if cap and v not in parent:
                    parent[v] = u
                    q.append(v)
        if "end" not in parent:
            return value
        path = []
        v = "end"
        while v != "start":
            path.append((parent[v], v))
            v = parent[v]
        delta = min(residual[a][b] for a,b in path)
        for a,b in path:
            residual[a][b] -= delta
            residual[b][a] += delta
        value += delta


def verify_plan(plan, pairs, work):
    xs, ys = {x for x,y in pairs}, {y for x,y in pairs}
    f = {x: work[x][0] for x in xs}
    r = {y: work[y][1] for y in ys}
    need([int(plan[k]) for k in ("distinct", "f_count", "r_count", "f_work", "r_work")]
         == [len(pairs), len(f), len(r), sum(f.values()), sum(r.values())], "orientation totals")
    scale = 1 + sum(f.values()) + sum(r.values())
    units, tied = divmod(mincut(pairs, {x: scale+c for x,c in f.items()},
                                {y: scale+c for y,c in r.items()}), scale)
    need(units == int(plan["unit_count"]) and tied == int(plan["unit_work"]), "unit optimum")
    need(mincut(pairs, f, r) == int(plan["min_work"]), "weighted optimum")
    for objective in ("unit", "min"):
        def anchors(key):
            s = plan[objective + "_" + key]
            return set() if s == "-" else set(s.split(","))
        a, b = anchors("f"), anchors("r")
        need(a <= xs and b <= ys and all(x in a or y in b for x,y in pairs), "missing anchor")
        need(sum(f[x] for x in a) + sum(r[y] for y in b) == int(plan[objective + "_work"]),
             "witness cost")
        if objective == "unit":
            need(len(a) + len(b) == units, "anchor count")


def dataset(root):
    graph = defaultdict(list)
    for line in (root / "graph.nt").read_text(encoding="ascii").splitlines():
        m = re.fullmatch(r"<urn:tl:node:(\d+)> <urn:tl:predicate:(\d+)> <urn:tl:node:(\d+)> \.", line)
        need(m, "invalid triple")
        x, p, y = m.groups()
        graph[p].append((x, y))
    binary = (root / "pairs.bin").read_bytes()
    offsets, distances, costs = 0, {}, {}
    packages = defaultdict(set)
    for row in table(root, "packages"):
        packages[row["predicate"]].add(row["package"])
    charges = index(table(root, "costs"), "predicate", "anchor")
    for row in table(root, "history"):
        p = row["predicate"]
        need(p not in distances and int(row["offset"]) == offsets, "slice")
        triples = graph[p]
        ordered = sorted({(int(x), int(y)) for x,y in triples})
        need(len(ordered) == len(triples) == int(row["edges"]), "edge count")
        need(len(packages[p]) == int(row["packages"]), "package count")
        for pair, (x, y) in zip(ordered, triples, strict=True):
            need(pair == struct.unpack_from("<QQ", binary, offsets) == (int(x), int(y)), "pair order")
            offsets += 16
        d = fixed_point(triples)
        distances[p], costs[p] = d, {}
        for x in packages[p]:
            f = {x} | {y for a,y in d if a == x}
            r = {x} | {a for a,b in d if b == x}
            a, b = sum(u in f for u,v in triples), sum(v in r for u,v in triples)
            row = charges.pop((p, x))
            need([int(row[k]) for k in ("f_rows","f_arcs","r_rows","r_arcs")]
                 == [len(f), a, len(r), b], "anchor charge")
            costs[p][x] = len(f) + a, len(r) + b
    need(offsets == len(binary) and set(distances) == set(graph) and not charges, "extra data")
    return distances, costs


def inspect(root):
    distances, costs = dataset(root)
    rosters = defaultdict(list)
    for row in table(root, "roster"):
        rosters[row["case"]].append(row)
    plans = index(table(root, "plans"), "case")
    queries = index(table(root, "queries"), "case")
    answers = index(table(root, "truth"), "case", "pos")
    jobs = index(table(root, "panels"), "case")
    valid = {}
    for (case,), job in jobs.items():
        p = job["predicate"]
        roster = rosters.pop(case, [])
        need(len(roster) == int(job["slots"]), "panel size")
        if not roster:
            continue
        spec = queries.pop((case,))
        need(spec["predicate"] == p, "query predicate")
        q = re.fullmatch(r"SELECT \?slot \?x \?y WHERE \{ VALUES \(\?slot \?x \?y\) \{ (.*) \} "
                         r"\?x <urn:tl:predicate:(\d+)>\+ \?y \. \} ORDER BY \?slot", spec["query"])
        need(q and q[2] == p, "query shape")
        slot = r"\((\d+) <urn:tl:node:(\d+)> <urn:tl:node:(\d+)>\)"
        need(re.fullmatch(slot + "(?: " + slot + ")*", q[1]), "VALUES syntax")
        triples = re.findall(slot, q[1])
        hits, pairs, hops = [], set(), []
        for i, (binding, row) in enumerate(zip(triples, roster, strict=True)):
            pos, x, y = binding
            need((p, str(i), x, y) == (row["predicate"], row["pos"], row["x"], row["y"])
                 and pos == str(i), "ordered roster")
            d = distances[p].get((x,y), 0)
            answer = answers.pop((case, pos))
            need((answer["value"], answer["distance"]) == (str(int(d > 0)), str(d)), "wrong truth")
            if d:
                hits.append(binding)
            pairs.add((x,y))
            hops.append(d)
        plan = plans.pop((case,))
        need([int(plan[k]) for k in ("hits","indirect","max_distance")]
             == [len(hits), sum(n > 1 for n in hops), max(hops)], "answer totals")
        verify_plan(plan, pairs, costs[p])
        valid[case] = hits
    need(not any((rosters, plans, queries, answers)), "unused rows")
    return valid


def expected(rows):
    def iri(s):
        return {"type": "uri", "value": "urn:tl:node:" + s}
    def integer(i):
        return {"type": "literal", "datatype": "http://www.w3.org/2001/XMLSchema#integer", "value": i}
    return {"head": {"vars": ["slot", "x", "y"]}, "results": {"bindings": [
        {"slot": integer(pos), "x": iri(x), "y": iri(y)} for pos, x, y in rows]}}


def validate(root, jobs):
    def unique(items):
        result = dict(items)
        need(len(items) == len(result), "duplicate JSON member")
        return result
    need({f.name for f in root.iterdir()} == {k + ".json" for k in jobs}, "wrong result inventory")
    for case, hits in jobs.items():
        f = root / (case + ".json")
        need(f.is_file() and not f.is_symlink() and f.stat().st_size <= 1 << 20, "result file")
        actual = json.loads(f.read_text(encoding="utf-8"), object_pairs_hook=unique)
        need(actual == expected(hits), "wrong bindings for " + case)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("data", type=Path)
    cli.add_argument("--results", type=Path)
    args = cli.parse_args()
    jobs = inspect(args.data)
    print("RDF and cover checks", len(jobs), "jobs", sum(map(len, jobs.values())), "positive slots")
    if args.results:
        validate(args.results, jobs)
        print("SPARQL results verified")


if __name__ == "__main__":
    main()
