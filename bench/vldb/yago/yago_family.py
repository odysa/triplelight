"""Structural YAGO rectangle cohort. Select anchors without looking at solver outcomes."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

from yago_cases import CAP, GEO, LOC, NEAR, POP, R, S, SUB, TYPE, cases, encoded
from yago_graph import OX
from yago_margin import analyze
from yago_oracle import count, walk
from yago_profile import WalkGraph, rectangles, replay
from yago_reference import digest, query_file, run as references
from yago_source import require
from yago_suite import reconcile

MEMBER = S + "memberOf"
WEIGHTED = ("typed-targets", "located-count", "capital-pairs", "capital-points")
ORDERS = ("typed-forward", "typed-reverse")


def read(path):
    return json.loads(path.read_bytes())


def save(path, data):
    with path.open("xb") as output:
        output.write(encoded(data))


def triple_order():
    start = f"?e <{TYPE}> ?c"
    end = f"?t <{TYPE}> <{R}Class>"
    path = f"?c <{SUB}>+ ?t"

    def ordered(*parts):
        return "SELECT (COUNT(*) AS ?n) WHERE { " + " . ".join(parts) + " }"

    require(ordered(start, end, path) == cases()["typed-targets"], "typed query changed")
    return dict(zip(ORDERS, (ordered(start, path, end), ordered(end, path, start))))


def grouped(edges):
    by_object = defaultdict(list)
    for subject, objects in edges.items():
        for value in objects:
            by_object[value].append(subject)
    return by_object


def ranked(groups):
    return sorted(groups, key=lambda x: (-len(groups[x]), x))


def anchors(edges):
    zones, members, classes = (grouped(edges[p]) for p in (LOC, MEMBER, SUB))
    for rank, location in enumerate(ranked(zones), 1):
        if len(zones[location]) < 100:
            break
        yield f"zone-{rank:02}", LOC, location, location, NEAR
    capitals = set(edges[CAP])
    orgs = [o for o in ranked(members) if set(members[o]) <= capitals]
    for rank, org in enumerate(orgs[:6], 1):
        yield f"members-{rank:02}", MEMBER, org, org, NEAR
    selected = 0
    for base in ranked(classes):
        paths = [(p, q) for p in edges[SUB].get(base, ()) for q in edges[SUB].get(p, ())]
        if not paths:
            continue
        parent, grandparent = min(paths, key=lambda pair: (len(classes[pair[1]]), pair))
        selected += 1
        for suffix, other in [("parent", parent), ("grand", grandparent)]:
            yield f"class-{selected:02}-{suffix}", SUB, base, other, SUB
        if selected == 8:
            break


def cohort(edges):
    # Ordered control probes share exactly the factor relation of typed-targets.
    for label, predicate, left, right in rectangles(edges):
        if label not in WEIGHTED:
            continue
        yield label, cases()[label], predicate, left, right
        if label == "typed-targets":
            for name, query in triple_order().items():
                yield name, query, predicate, left, right
    groups = {p: grouped(edges[p]) for p in (LOC, MEMBER, SUB)}
    for name, axis, source, target, path in anchors(edges):
        query = (f"SELECT (COUNT(*) AS ?n) WHERE {{ ?s <{axis}> <{source}> . "
                 f"?t <{axis}> <{target}> . ?s <{path}>+ ?t }}")
        left, right = [dict.fromkeys(groups[axis][term], 1) for term in (source, target)]
        yield name, query, path, left, right


def siblings(edges, *, start=1, stop=20):
    """Contrast children of one class with the direct parents of a sibling."""
    require(1 <= start <= stop, "invalid sibling class rank range")
    parents = edges[SUB]
    children = grouped(parents)
    selected = 0
    for base in ranked(children):
        if len(children[base]) < 100:
            break
        choices = [(p, sibling) for p in parents.get(base, ()) for sibling in children[p]
                   if sibling != base and len(parents[sibling]) > 1]
        if not choices:
            continue
        _, sibling = min(choices, key=lambda pair: (-len(children[pair[0]]), len(parents[pair[1]]), pair))
        selected += 1
        if selected < start:
            continue
        query = (f"SELECT (COUNT(*) AS ?n) WHERE {{ ?s <{SUB}> <{base}> . "
                 f"<{sibling}> <{SUB}> ?t . ?s <{SUB}>+ ?t }}")
        yield (f"sibling-{selected:02}", query, SUB, dict.fromkeys(children[base], 1),
               dict.fromkeys(parents[sibling], 1))
        if selected == stop:
            break


def load(root):
    import pyoxigraph as ox
    source = root / "compact.nt"
    graph = read(root / "manifest.json")["graphs"]["compact"]
    require(digest(source) == graph["sha256"] and ox.__version__ == OX, "different input")
    edges = {p: defaultdict(list) for p in (SUB, TYPE, NEAR, LOC, CAP, MEMBER, POP, GEO)}
    for q in ox.parse(path=source, format=ox.RdfFormat.N_TRIPLES):
        predicate = q.predicate.value
        if predicate in edges:
            edges[predicate][q.subject.value].append(q.object.value)
    return edges, graph


def freeze(output, graph, entries, size):
    probes = {name: text for name, text, *_ in entries}
    require(len(entries) == len(set(probes.values())) == size and len(probes) == size, "scope changed")
    require(all(len(q.splitlines()) == 1 and q.startswith("SELECT ") for q in probes.values()), "query shape")
    output.mkdir(mode=0o700)
    frozen = query_file(output, probes)
    design = dict(nt=graph["sha256"], queries=frozen, labels=list(probes))
    save(output / "design.json", design)


def direct(output, edges, entries):
    answers = {}
    for label, _, path, left, right in entries:
        answer = sum(left[s] * right.get(t, 0) for s in left for t in walk(edges[path], s))
        answers[label] = count(answer)
        print(label, len(left), len(right), answer, flush=True)
    save(output / "direct.json", answers)


def prepare(root, output, choose):
    edges, graph = load(root)
    entries = list(choose(edges))
    freeze(output, graph, entries, 20 if choose is siblings else 34)
    direct(output, edges, entries)


def probes_at(output):
    design = read(output / "design.json")
    data = read(output / "queries.json")
    require(sha256(encoded(data)).hexdigest() == design["queries"], "query file changed")
    return {name: data[name] for name in design["labels"]}


def reference(root, output, java):
    graph = read(root / "manifest.json")["graphs"]["compact"]
    queries = probes_at(output)
    references(root, java, "compact", directory=output, probes=queries)
    result = reconcile(output, graph, read(output / "direct.json"), probes=queries)
    result.update(reference_version="yago-rectangles-v1")
    with (output / "proof.jsonl").open("x") as out:
        for row in result["cases"]:
            print(json.dumps(row, sort_keys=True), file=out)
    save(output / "manifest.json", result)
    print(result["exceptions"], digest(output / "manifest.json"))
    require(all(row["status"] == "ok" for row in result["cases"]), "unconfirmed reference retained")


def term_order(edges):
    """Assign stable ordinals to every IRI, sharing adjacency among all cases of a predicate."""
    terms = set()
    for p, relation in edges.items():
        terms.update(relation)
        if p not in (GEO, POP):
            for values in relation.values():
                terms.update(values)
    return {term: i for i, term in enumerate(sorted(terms))}


def relations(edges, choose):
    ranks = term_order(edges)

    def ids(factor):
        return {ranks[k]: factor[k] for k in sorted(factor)}

    graphs = {}
    for label, _, predicate, left, right in choose(edges):
        if label in ORDERS:
            continue
        if predicate not in graphs:
            arcs = [(ranks[s], ranks[t]) for s, row in edges[predicate].items() for t in row]
            graphs[predicate] = WalkGraph(range(len(ranks)), arcs)
        yield label, graphs[predicate], ids(left), ids(right)


def profile(root, output, choose):
    edges, graph = load(root)
    probes = probes_at(output)
    answers = read(output / "direct.json")
    require(probes == {k: q for k, q, *_ in choose(edges)}, "cohort changed")
    with (output / "rectangles.jsonl").open("x") as out:
        for label, paths, left, right in relations(edges, choose):
            result = replay(paths, left, right)
            require(count(result["answer"]) == answers[label], "direct count mismatch")
            result["bounds"] = {key: analyze(*paths.orient(reverse), *factors)
                                for key, reverse, factors in (("forward", False, (left, right)),
                                                             ("reverse", True, (right, left)))}
            row = dict(label=label, nt=graph["sha256"], **result)
            print(json.dumps(row, sort_keys=True), file=out, flush=True)
            print(label, *[row[k] for k in ("forward", "reverse", "optimum", "optimum_label")], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "reference", "profile"))
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--java", type=Path)
    parser.add_argument("--siblings", action="store_true")
    args = parser.parse_args()
    select = siblings if args.siblings else cohort
    if args.action == "reference":
        require(args.java is not None, "need --java")
        reference(args.root, args.output, args.java)
    elif args.action == "prepare":
        prepare(args.root, args.output, select)
    else:
        profile(args.root, args.output, select)
