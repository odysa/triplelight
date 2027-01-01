"""Private spec for independent products of single-triple components."""

from classify import components
import sys
from pathlib import Path


def main(source):
    terms = {}
    mapping = []
    for line in source.read_text().splitlines():
        k, q = line.split("\t", 1)
        if not k.startswith("multiple_bgps/"):
            continue
        triples, sets = components(q)
        if (
            len(sets) != len(triples)
            or len(sets) < 2
            or not all(t[1].startswith("<") for t in triples)
        ):
            continue
        indices = []
        for triple in triples:
            names = {}
            normalized = tuple(
                names.setdefault(x, "?x" + str(len(names) + 1))
                if x.startswith("?")
                else x
                for x in triple
            )
            indices.append(terms.setdefault(normalized, len(terms) + 1))
        mapping.append((k, sum(map(len, sets)), *indices))
    with open("factors.tsv", "x") as f:
        for row in mapping:
            print(*row, sep="\t", file=f)
    print(len(terms))
    for t, n in terms.items():
        print(n, *t)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
