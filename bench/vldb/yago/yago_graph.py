"""Reconstruct nested, deterministic YAGO subsets. Never redistribute the input archive here."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from yago_source import MEMBERS, RANGES, provenance, read_range, require, turtle

OX = "0.5.13"
EXCLUDE = {"http://www.w3.org/2000/01/rdf-schema#comment"}
PAGE = "http://schema.org/mainEntityOfPage"
LANGUAGES = {"ar", "en", "fr", "ja"}
SCALES = ("compact", "expanded")
SEGMENTS = ("compact", "multilingual", "pages")


def tier(member, predicate, language):
    if member != "facts":
        return "compact"
    if predicate in EXCLUDE:
        return None
    if predicate == PAGE:
        return "pages"
    return "compact" if language is None or language in LANGUAGES else "multilingual"


def read_members(folder, fetch, ox):
    raw = {key: read_range(folder, key, fetch) for key in RANGES}
    for name, (key, *_) in MEMBERS.items():
        data = turtle(raw[key], name)
        yield name, ox.parse(input=data, format=ox.RdfFormat.TURTLE, rename_blank_nodes=False)


def partition(members, ox):
    rows = {key: [] for key in SEGMENTS}
    accounting = {}
    seen = set()
    for name, stream in members:
        counts = Counter()
        for q in stream:
            counts["source"] += 1
            term = q.object
            require(isinstance(q.subject, ox.NamedNode) and isinstance(term, (ox.NamedNode, ox.Literal))
                    and isinstance(q.graph_name, ox.DefaultGraph), "unexpected RDF term or graph")
            label = tier(name, q.predicate.value, term.language if isinstance(term, ox.Literal) else None)
            if label is None:
                counts["excluded"] += 1
                continue
            line = (str(q) + " .\n").encode()
            if line in seen:
                counts["duplicate"] += 1
                continue
            seen.add(line)
            rows[label].append(line)
            counts[label] += 1
        accounting[name] = dict(counts)
    return rows, accounting


def inspect(path, ox, prefix=None):
    raw = sha256()
    size = count = 0
    predicates, types, languages = Counter(), Counter(), Counter()
    with path.open("rb") as stream:
        for q in ox.parse(path=path, format=ox.RdfFormat.N_TRIPLES):
            line = stream.readline()
            require(line == (str(q) + " .\n").encode(), "noncanonical N-Triples")
            raw.update(line)
            count += 1
            size += len(line)
            if prefix and count == prefix["triples"]:
                require((size, raw.hexdigest()) == (prefix["bytes"], prefix["sha256"]), "compact prefix mismatch")
            predicates[q.predicate.value] += 1
            if isinstance(q.object, ox.Literal):
                types[q.object.datatype.value] += 1
                if q.object.language:
                    languages[q.object.language] += 1
            else:
                types["iri"] += 1
        require(stream.read() == b"" and size == path.stat().st_size, "unparsed bytes")
    require(not prefix or count > prefix["triples"], "empty extension")
    return dict(sha256=raw.hexdigest(), bytes=size, triples=count, predicates=dict(predicates),
                objects=dict(types), languages=dict(languages))


def segments(groups):
    """Cumulative boundaries let a reader reproduce the intermediate language-only extension."""
    raw = sha256()
    size = count = 0
    result = {}
    for label, rows in groups.items():
        for line in rows:
            raw.update(line)
            size += len(line)
            count += 1
        result[label] = dict(bytes=size, triples=count, sha256=raw.hexdigest())
    return result


def prepare(source, output, fetch):
    import pyoxigraph as ox
    require(ox.__version__ == OX, "wrong parser version")
    if fetch:
        source.mkdir(parents=True, exist_ok=True)
    output.mkdir(mode=0o700)
    groups, counts = partition(read_members(source, fetch, ox), ox)
    for name in SCALES:
        with (output / (name + ".nt")).open("xb") as stream:
            for group, lines in groups.items():
                stream.writelines(lines)
                if name == group:
                    break
    bounds = segments(groups)
    del groups
    return finish(output, counts, bounds, ox)


def finish(output, counts, bounds, ox):
    graphs = {}
    for name in SCALES:
        graphs[name] = inspect(output / (name + ".nt"), ox, graphs.get("compact"))
        anchor = bounds["compact" if name == "compact" else "pages"]
        require(all(graphs[name][k] == v for k, v in anchor.items()), "rewritten output")
    manifest = dict(format="yago-4.5.0.2-prefix-v1", parser="pyoxigraph " + OX, upstream=provenance(),
                    facts_excluded=sorted(EXCLUDE), compact_languages=sorted(LANGUAGES),
                    accounting=counts, cumulative=bounds, graphs=graphs)
    with (output / "manifest.json").open("x") as out:
        json.dump(manifest, out, sort_keys=True, indent=2)
        print(file=out)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    result = prepare(args.source, args.output, args.fetch)
    for scale, graph in result["graphs"].items():
        print(scale, graph["triples"], graph["bytes"], graph["sha256"])
