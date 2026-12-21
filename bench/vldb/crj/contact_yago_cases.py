"""Fixed YAGO counts and direct bag equations for separately labelled controls."""

from collections import defaultdict
import json
import re

from contact_demo import TYPES, check_body, checksum, require

GRAPH = "bfdf618c237b6cee359d1b9e321ba0a0a1f054d356fc298ea1c8339f24115ec2"
MANIFESTS = {
    "family1": "6fd3066fa8b124c57c4992ee4fa14fe3640cc3f1e6a222fc544bdfda78148bbc",
    "family2": "947671b6e7043e552fdd291d5eeee41506cbce6774287f8fb60cba81fb4638ae",
    "system-yago-v3": "94141fbdbc3455a2d99bba236a3000e31e97b6c12fee76ca4320d6782f8e1d06",
}
TEMPLATES = ("zone-01", "members-01", "class-01-parent", "class-02-grand")
MODES = ("bag", "inverse", "star", "shared")
NEIGHBORS = "<http://yago-knowledge.org/resource/neighbors>"


def typed(count):
    value = dict(type="literal", datatype=TYPES, value=str(count))
    body = json.dumps(dict(head=dict(vars=["n"]), results=dict(bindings=[dict(n=value)])))
    return list(check_body(body.encode(), {"n"}, 1, 1)["typed"])


def original(root):
    for family, digest in MANIFESTS.items():
        folder = root / family
        raw = (folder / "manifest.json").read_bytes()
        require(checksum(raw) == digest, "different published manifest")
        manifest = json.loads(raw)
        queries = (folder / "queries.json").read_bytes()
        require(
            manifest["nt"] == GRAPH and checksum(queries) == manifest["queries_sha256"],
            "different graph or queries",
        )
        questions = json.loads(queries)
        direct = json.loads((folder / "direct.json").read_bytes())
        for case in manifest["cases"]:
            name = case["label"]
            text = questions[name]
            require(
                checksum(text.encode()) == case["sha256"]
                and case["status"] == "ok"
                and not case["ordered"]
                and case["typed"] == direct[name],
                "bad reference",
            )
            yield name, text, dict(group=family, sha256=case["sha256"], target=case["typed"])


def closure(graph, source):
    """A zero-length path is absent unless a nonempty cycle closes."""
    seen = set()
    stack = list(graph.get(source, ()))
    while stack:
        node = stack.pop()
        if node not in seen:
            seen.add(node)
            stack.extend(graph.get(node, ()))
    return seen


def count(graph, left, right, mode):
    # Separate witness names multiply endpoint degrees. A shared
    # witness instead requires one equality across the two factors.
    positives = total = 0
    for x in left:
        adjacent = graph.get(x, set())
        reached = closure(graph, x)
        if mode == "star":
            reached.add(x)
        for y in reached & right:
            other = graph.get(y, set())
            weight = len(adjacent & other) if mode == "shared" else len(adjacent) * len(other)
            total += weight
            positives += bool(weight)
    return positives, total


def axes(questions):
    for label in TEMPLATES:
        tokens = re.findall(r"<[^>]*>", questions[label])
        require(len(tokens) == 5, "template changed")
        yield label, tokens


def graphs(lines, predicates):
    """Only the selected subject-IRI, object-IRI relations are used here."""
    out = {p: defaultdict(set) for p in predicates}
    for line in lines:
        fields = line.split(" ", 2)
        if len(fields) == 3 and fields[1] in out:
            x, p, tail = fields
            match = re.fullmatch(r"(<[^>]+>) \.", tail)
            require(x.startswith("<") and match is not None, "unexpected term in IRI graph")
            out[p][x].add(match.group(1))
    return out


def control(name, terms, distinct, answer):
    text = "SELECT (COUNT(*) AS ?n) WHERE { " + " . ".join(terms) + " }"
    return (
        name,
        text,
        dict(
            group="control",
            sha256=checksum(text.encode()),
            target=typed(answer),
            distinct=distinct,
            answer=answer,
        ),
    )


def controls(questions, lines):
    predicates = {p for _, tokens in axes(questions) for p in tokens[::2]}
    indexes = graphs(lines, predicates)
    for label, (p, a, q, b, path) in axes(questions):
        left = {s for s, values in indexes[p].items() if a in values}
        right = {t for t, values in indexes[q].items() if b in values}
        for mode in MODES:
            factors = [
                f"?s {p} {a}",
                f"?t {q} {b}",
                f"?s {path} ?u",
                f"?t {path} ?" + ("u" if mode == "shared" else "v"),
            ]
            step = f"?s {path}" + ("*" if mode == "star" else "+") + " ?t"
            if mode == "inverse":
                step = f"?t ^{path}+ ?s"
            yield control(label + "-" + mode, factors + [step], *count(indexes[path], left, right, mode))
    # Subject chosen by largest direct triangle bag with an IRI tie
    # break. One projected target can have multiple first witnesses.
    graph = indexes[NEIGHBORS]
    triangles = {
        root: [y for x in neighbors for y in neighbors & graph.get(x, set())]
        for root, neighbors in graph.items()
    }
    root = min(triangles, key=lambda key: (-len(triangles[key]), key))
    neighbors = graph[root]
    for suffix, mark in (("edge", ""), ("closure", "+")):
        result = (
            triangles[root] if not mark else [y for x in neighbors for y in neighbors & closure(graph, x)]
        )
        yield control(
            "triangles-" + suffix,
            [f"{root} {NEIGHBORS} ?x", f"{root} {NEIGHBORS} ?y", f"?x {NEIGHBORS}{mark} ?y"],
            len(set(result)),
            len(result),
        )


def cases(root):
    raw = (root / "graph.nt").read_bytes()
    require(checksum(raw) == GRAPH, "wrong YAGO subset")
    frozen = list(original(root))
    questions = {name: text for name, text, _ in frozen}
    require(len(frozen) == len(questions) == 74, "missing original questions")
    extra = list(controls(questions, raw.decode().splitlines()))
    require(len(extra) == 18, "missing controls")
    return frozen + extra
