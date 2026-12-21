"""Pinned graph-structure benchmarks. Use only the projected edges defined below."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import urllib.request

SOURCES = {
    "citations": ("https://snap.stanford.edu/data/cit-HepTh.txt.gz",
                  "7df944b502bd7b687b0e7e94ba9b0a87f202693254558ae5f8ea45657697eb32"),
    "ontology": ("https://release.geneontology.org/2026-08-05/ontology/go-basic.obo",
                 "b08d45b268b8c24ccb2513dbbbc7d4df9f6521c099b413f79eb31e06e0fa3bcc"),
    "web": ("https://snap.stanford.edu/data/web-Stanford.txt.gz",
            "49bfc0e366c3028dbd84e8557b09287cbd61051bde29d160c277688c727cb679"),
}
GO = "http://purl.obolibrary.org/obo/GO_"
ISA = "http://www.w3.org/2000/01/rdf-schema#subClassOf"
RELATIONS = {"part_of", "regulates", "positively_regulates", "negatively_regulates"}


def pin(path):
    with path.open("rb") as source:
        return digest(source)


def digest(file):
    h = sha256()
    for block in iter(lambda: file.read(1 << 20), b""):
        h.update(block)
    return h.hexdigest()


def term(raw):
    if not re.fullmatch("GO:[0-9]{7}", raw):
        raise ValueError("expected a GO term")
    return GO + raw[3:]


def hierarchy(lines):
    """Retain explicit term relationships only. No transitive or inferred edges."""
    inside, subject = False, None
    for line in lines:
        line = line.rstrip()
        if line.startswith("["):
            inside, subject = line == "[Term]", None
        elif inside and line.startswith("id: "):
            subject = term(line[4:])
        elif inside and line.startswith(("is_a: ", "relationship: ")):
            if subject is None:
                raise ValueError("missing id")
            fields = line.split()
            if fields[0] == "is_a:":
                yield subject, ISA, term(fields[1])
            else:
                if fields[1] not in RELATIONS:
                    raise ValueError("unregistered relationship")
                yield subject, "urn:tl:obo:" + fields[1], term(fields[2])


def pairs(lines, name):
    ns = "urn:tl:" + name + ":"
    for line in lines:
        if not line.startswith("#"):
            a, b = line.split()
            if not (a.isascii() and b.isascii() and a.isdecimal() and b.isdecimal()):
                raise ValueError("malformed directed pair")
            yield ns + str(int(a)), ns + "edge", ns + str(int(b))


def records(path, name):
    if name == "ontology":
        with path.open(encoding="utf8") as f:
            yield from hierarchy(f)
    else:
        with gzip.open(path, "rt", encoding="ascii") as f:
            yield from pairs(f, name)


def project(name, source, dest):
    url, expected = SOURCES[name]
    if pin(source) != expected:
        raise ValueError(f"wrong input for {name}")
    counts = Counter()
    with dest.open("xb") as out:
        for s, p, o in records(source, name):
            counts[p] += 1
            out.write(f"<{s}> <{p}> <{o}> .\n".encode("ascii"))
    return dict(format="directed-projection-v1", source=url, sha256=expected, predicates=dict(counts),
                rows=sum(counts.values()), nt_sha256=pin(dest), nt_bytes=dest.stat().st_size)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graph", choices=SOURCES)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    args.directory.mkdir()
    source = args.source
    if source is None:
        url, _ = SOURCES[args.graph]
        source = args.directory / url.rsplit("/", 1)[1]
        with urllib.request.urlopen(url, timeout=120) as response, source.open("xb") as out:
            for block in iter(lambda: response.read(1 << 20), b""):
                out.write(block)
    receipt = project(args.graph, source, args.directory / "graph.nt")
    (args.directory / "projection.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
