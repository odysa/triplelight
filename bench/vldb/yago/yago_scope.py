"""Freeze the query-only structural rule before measuring a new set of class ranks."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

from yago_cases import SUB, encoded
from yago_family import cohort, direct, freeze, load, probes_at, read, save, siblings
from yago_source import require

PREVIOUS = Path(__file__).resolve().parents[2] / "results" / "system-yago-v2"
RANKS = (21, 40)


def marker(query):
    """Only the exact generated BGP qualifies. This is not a SPARQL parser."""
    pattern = rf"SELECT \(COUNT\(\*\) AS \?n\) WHERE \{{ \?s <{re.escape(SUB)}> <([^<>\s]+)> \. "
    ending = rf" \. \?s <{re.escape(SUB)}>\+ \?t \}}"
    node = r"<[^<>\s]+>"
    predicate = f"<{re.escape(SUB)}>"
    middle = rf"(?:\?t {predicate} {node}|{node} {predicate} \?t)"
    match = re.fullmatch(pattern + middle + ending, query)
    require(match is not None, "missing fixed source factor and matching path")
    return match.group(1)


def classes(edges):
    return (entry for entry in cohort(edges) if entry[0].startswith("class-"))


def subsequent(edges):
    return siblings(edges, start=RANKS[0], stop=RANKS[1])


def groups(output):
    yield "classes", PREVIOUS / "family1", classes
    yield "original", PREVIOUS / "family2", siblings
    yield "subsequent", output, subsequent


def policy(output):
    studies = {}
    for key, folder, _ in groups(output):
        names = probes_at(folder)
        if key == "classes":
            names = {k: q for k, q in names.items() if k.startswith("class-")}
        require(len(names) == (16 if key == "classes" else 20), "changed study size")
        studies[key] = dict(inputs=sha256(encoded(names)).hexdigest(),
                            markers={k: marker(q) for k, q in names.items()})
    return dict(format="yago-anchor-v1", studies=studies, ranks=list(RANKS),
                selector="object of fixed source pattern on the path predicate",
                certificate="direct or exhaustion or two paid arrivals at the designated object",
                ablate="same schedule with and without initial matching",
                siblings="also retain zero, one or two first exterior labels, independently of marker",
                comparator="minimum total retained BFS events per query in the same certificate family")


def enroll(root, output):
    edges, graph = load(root)
    freeze(output, graph, list(subsequent(edges)), 20)
    save(output / "protocol.json", policy(output))


def equations(root, output):
    edges, graph = load(root)
    frozen = read(output / "protocol.json")
    require(frozen == policy(output) and read(output / "design.json")["nt"] == graph["sha256"],
            "changed protocol")
    entries = list(subsequent(edges))
    require({k: q for k, q, *_ in entries} == probes_at(output), "new class selection")
    direct(output, edges, entries)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enroll", "equations"))
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    (enroll if args.action == "enroll" else equations)(args.root, args.output)
