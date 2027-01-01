"""Check the pinned source and independently recover each sampled HDT spelling."""
import hashlib
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "path-union-wd-01/source/oracle"))
from hdt import Reader

expected = {
    "census.tsv": "adcb307e6e5c2d10ecd71205ea4f46443d3e27f780c4fd696ef9214160841855",
    "decimal.tsv": "4aa4736bf3ee887175a9e18a530dc71bec06dfed65234480ad0924a4283d0469",
    "samples.tsv": "9a017ac7f45d605289ed8e3ed894e7cb3a2d6a9fd01712e2ed7ac9546ce634dd",
}


def require(ok):
    if not ok:
        raise ValueError("source or projection mismatch")


def main(path, folder):
    with path.open("rb") as source:
        require(hashlib.file_digest(source, "sha256").hexdigest() ==
                "d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f")
        for name, digest in expected.items():
            with (folder / name).open("rb") as f:
                require(hashlib.file_digest(f, "sha256").hexdigest() == digest)
        (shared, _, predicates, objects), _ = Reader(source.fileno()).layout()
        samples = {}
        with (folder / "samples.tsv").open("rb") as f:
            for line in f:
                _, _, obj, value = line.split()
                key = int(obj) - shared.count
                require(samples.setdefault(key, value) == value)
        ids = sorted(samples)
        for key, word in zip(ids, objects.lookup(ids), strict=True):
            require(word == b'"' + samples[key] + b'"^^<http://www.w3.org/2001/XMLSchema#decimal>')
        totals = [0, 0, 0]
        with (folder / "census.tsv").open("rb") as f:
            labels = predicates.lookup(range(1, predicates.count + 1))
            for i, (line, label) in enumerate(zip(f, labels, strict=True), 1):
                code, name, *counts = line.split()
                require(int(code) == i and name == label)
                totals = [a + int(b) for a, b in zip(totals, counts, strict=True)]
        require(totals == [1192296594, 61271204, 0])
        print("checked", len(ids), "sampled object spellings and", predicates.count, "predicate labels")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
