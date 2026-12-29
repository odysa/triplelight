"""Replay the two fixed AVG diagnostics offline. No engine or RDF package."""
from fractions import Fraction
from hashlib import sha256
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CASES = {"three-one-offer": ("5592407", "5592407.0", "5592407.00"),
         "three": ("5592407.00",) * 3}
FIRST = "7159624a351258c2b12f02fe6feedee6f0a69b358c5b450db237accd3f383e3a"
RETRY = "56fd795592a30339a66e89a1c7a7badfa896595f1b849c420dde9e9c82cb665d"
RUNTIME = "17eb44a08caf7b73e4c3ae041613e21ead7c7e894d07d5e1b68b6d7add33ed4d"
BS = "http://bsbm.org/"
V = "http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01/vocabulary/"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def index(data):
    lines = [s.split("  ", 1) for s in data.decode("ascii").splitlines()]
    by_name = {name: sha for sha, name in lines}
    check(len(lines) == len(by_name), "duplicate digest entry")
    return by_name


def receipt():
    raw = (ROOT / "first.sha256").read_bytes()
    retry = (ROOT / "retry.sha256").read_bytes()
    check(digest(raw) == FIRST and digest(retry) == RETRY, "receipt identity")
    after = index(retry)
    check(after.pop("SHA256SUMS") == FIRST, "unlinked retry")
    return index(raw), after


def triples(name, prices):
    # The exact fixture grammar also certifies which bindings enter AVG.
    rdf = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
    lines = [f"<{BS}Product{i}> <{rdf}> <{BS}ProductType0> ." for i in range(2)]
    lines.append(f"<{BS}Product0> <{V}productFeature> <{BS}Feature0> .")
    for i, price in enumerate(prices):
        j = i if name == "three" else 0
        offer = f"<{BS}Offer{j}>"
        if i == 0 or j:
            lines.append(f"{offer} <{V}product> <{BS}Product1> .")
        lines.append(f'{offer} <{V}price> "{price}"^^<{V}USD> .')
    check(len(lines) == len(set(lines)), "collapsed triple")
    return ("\n".join(lines) + "\n").encode("ascii")


def binary32(x):
    # Exact nearest-even rounding in positive normal binades.
    exponent = x.numerator.bit_length() - x.denominator.bit_length()
    if x < Fraction(2) ** exponent:
        exponent -= 1
    check(-126 <= exponent < 127, "outside modeled range")
    step = Fraction(2) ** (exponent - 23)
    return round(x / step) * step


def averages(prices):
    values = [binary32(Fraction(p)) for p in prices]
    check(values == [5592407] * 3, "cast bag")
    exact = sum(values)
    folded = 0
    for v in values:
        folded = binary32(folded + v)
    check((exact, folded) == (16777221, 16777220), "midpoint rounding")
    return binary32(exact / 3), binary32(folded / 3)


def binding(raw, spelling, expected):
    term = {"type": "literal", "datatype": "http://www.w3.org/2001/XMLSchema#float",
            "value": spelling}
    row = {"feature": {"type": "uri", "value": BS + "Feature0"}, "avgPrice": term}
    check(json.loads(raw) == {"head": {"vars": ["feature", "avgPrice"]},
                              "results": {"bindings": [row]}}, "typed response")
    check(Fraction(spelling) == expected, "arithmetic mismatch")


def verify():
    before, after = receipt()
    error = (ROOT / "disk-error.txt").read_text(encoding="ascii")
    check("panicked at src/bin/triplelight.rs:" in error and
          "open disk snapshot: Os { code: 20, kind: NotADirectory" in error, "disk error note")
    runtime = (ROOT / "jdk.sha256").read_bytes() + (ROOT / "classpath.sha256").read_bytes()
    check(digest(runtime) == RUNTIME, "JDK and jar inventory")
    # The frozen query ends in a line of twelve spaces without a final LF.
    query = (ROOT / "query.rq").read_bytes() + b" " * 12
    check(digest(query) == before["query.rq"], "query")
    out = json.loads((ROOT / "stdout.json").read_bytes())
    stock, jena = out["triplelight"].encode(), out["jena"].encode()
    files = {"query.rq": query, "triplelight.srj": stock, "jena.srj": jena}
    for name, prices in CASES.items():
        filename = name + ".nt"
        graph = (ROOT / filename).read_bytes()
        check(digest(graph) == before[filename] and graph == triples(name, prices), filename)
        files[filename] = graph
        for arm, body, rc in (("native", stock, 0), ("jena", jena, 0), ("disk", b"", 101)):
            stem = name + "-" + arm
            check(before[stem + ".srj"] == digest(body), stem + " stdout")
            check(before[stem + ".rc"] == digest(f"{rc}\n".encode()), stem + " exit")
        check(after[f"disk02/{name}.srj"] == digest(stock), name + " disk retry")
        wide, step = averages(prices)
        binding(stock, "5592407.0", wide)
        binding(jena, "5592406.5", step)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", type=Path, help="write exact fixtures and responses to a new directory")
    args = parser.parse_args()
    sums = index((ROOT / "SHA256SUMS").read_bytes())
    check(set(sums) == {"README.md", "verify.sh", "verify.py", "query.rq", "first.sha256",
                        "retry.sha256", "jdk.sha256", "classpath.sha256", "stdout.json",
                        "three-one-offer.nt", "three.nt", "disk-error.txt"}, "package inventory")
    for name, sha in sums.items():
        check(Path(name).name == name and digest((ROOT / name).read_bytes()) == sha, name)
    files = verify()
    if args.extract:
        args.extract.mkdir()
        for name, data in files.items():
            (args.extract / name).write_bytes(data)
    print("Verified two graphs, six typed answers and two failed disk invocations.")
    print("TripleLight 5592407.0, ARQ 5592406.5. The strict mismatch remains.")


if __name__ == "__main__":
    main()
