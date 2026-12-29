"""Rebuild the fixed BI11 Q4 certificate, wire bodies and typed score hashes."""
from hashlib import sha256
from pathlib import Path
import argparse
import json
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from witness import TICKS, histograms, nearest, numeric_order, witness

PINS = {
    "query.rq": "a602b9bc7bc761a9df64bf9eb28650c1ba61989336815ab0628a77e274d32a68",
    "stock.srj": "73be4b671f2afbfe1106f6ff1ac310a738d19376a709940a50c5978ea070b1a6",
    "jena.srj": "eab68ddde017e97e883aefbec9898a391ee2c23d924189e7d69afa0d5b2360a5",
    "certificate.tsv": "1334238204f2b1df094b9b2025a6a5afd37a1238a6e711be00ad2d310889302d",
    "rankings.tsv": "8bfbc2ef79e335c70e8e45d36798c949710ccd18e29d4186d533559377ad49d8",
    "orders.json": "ef364ad41e6cc54e51a2d7f74d801b1e9da2d91b7d75a5db75f4bdd92772c460",
}
TYPED = {
    "stock.srj": "a9ed64f2aedafa085a07f054e96e6bbcc34f64c73819784f331c158cb1defcad",
    "jena.srj": "2be062a4256cd3dc9b85e0b724000af8d74edb9ce34e427fc168a1a85edb8094",
}
FLOAT = "http://www.w3.org/2001/XMLSchema#float"
FEATURE = "http://bsbm.org/Feature"


def decimal(tick):
    # Shortest round-tripping fixed point for these particular scores.
    for digits in range(1, 8):
        scale = 10**digits
        x = nearest(tick*scale, TICKS)
        if nearest(x*TICKS, scale) == tick:
            return f"{x//scale}.{x%scale:0{digits}d}"
    raise ValueError("score spelling")


def ranking(ticks):
    assert len(ticks) == 40
    order = sorted(range(40), key=lambda k: (-ticks[k], FEATURE + str(k)))
    assert all(ticks[i] > ticks[j] for i, j in zip(order[:10], order[1:11]))
    return [(k, ticks[k]) for k in order]


def wire(top, jena):
    # Reproduce historical response formatting as well as numeric values.
    assert len(top) == 10 and len(dict(top)) == 10
    if jena:
        terms = [
            '      { \n'
            f'        "feature": {{ "type": "uri" , "value": "{FEATURE}{k}" }} ,\n'
            f'        "avgPrice": {{ "type": "literal" , "datatype": "{FLOAT}" , "value": "{decimal(t)}" }}\n'
            '      }'
            for k, t in top
        ]
        header = '{ "head": {\n    "vars": [ "feature" , "avgPrice" ]\n  } ,\n  "results": {\n    "bindings": [\n'
        return (header + ' ,\n'.join(terms) + '\n    ]\n  }\n}\n').encode()
    bindings = [dict(feature=dict(type="uri", value=FEATURE+str(k)),
                     avgPrice=dict(type="literal", value=decimal(t), datatype=FLOAT)) for k, t in top]
    data = dict(head=dict(vars=["feature", "avgPrice"]), results=dict(bindings=bindings))
    return json.dumps(data, separators=(",", ":")).encode()


def typed_digest(body):
    parsed = json.loads(body)
    names = sorted(parsed["head"]["vars"])
    assert names == ["avgPrice", "feature"]
    h = sha256(json.dumps(names).encode())
    for row in parsed["results"]["bindings"]:
        assert sorted(row) == names
        terms = json.dumps([row[k] for k in names], sort_keys=True, separators=(",", ":"))
        h.update(b"\n" + terms.encode())
    return h.hexdigest()


def table(records):
    lines = ["\t".join(records[0])]
    lines.extend("\t".join(map(str, row.values())) for row in records)
    return ("\n".join(lines) + "\n").encode()


def digest(data):
    return sha256(data).hexdigest()


def calculate(expand):
    # Direct encounter-order fold gives a complete second ranking. Only
    # the top ten of that ranking constrain the paired witness.
    bags = histograms()
    sums = numeric_order(bags)
    numeric = ranking([nearest(s*TICKS, sum(bag)) for s, bag in zip(sums, bags)])
    observed = dict(numeric[:10])
    records, orders = zip(*(witness(k, bag, observed, expand) for k, bag in enumerate(bags)))
    stock = ranking([r["stock_ticks"] for r in records])
    other = ranking([r["other_ticks"] for r in records])
    assert stock == ranking([nearest(r["stock_witness"]*TICKS, r["n"]) for r in records])
    assert other == ranking([nearest(r["other_witness"]*TICKS, r["n"]) for r in records])
    assert other[:10] == numeric[:10] and set(dict(stock[:10])) == set(observed)
    assert (stock[9:11], other[9:11], numeric[9:11]) == (
        [(13, 8596359), (23, 8596222)], [(13, 8596565), (23, 8596222)],
        [(13, 8596565), (23, 8596432)])
    gaps = [observed[k] - score for k, score in stock[:10]]
    lengths = [r["suffix"] for r in records if r["suffix"]]
    assert (min(gaps), max(gaps)) == (181, 221)
    assert (len(lengths), min(lengths), max(lengths), sum(lengths)) == (10, 420, 512, 4692)
    scores = [dict(rank=i, stock_feature=a, stock_score=decimal(x), paired_feature=b,
                   paired_score=decimal(y), numeric_feature=c, numeric_score=decimal(z))
              for i, ((a, x), (b, y), (c, z)) in enumerate(zip(stock, other, numeric), 1)]
    return {
        "query.rq": (ROOT / "query.rq").read_bytes() + b" "*12,
        "stock.srj": wire(stock[:10], False),
        "jena.srj": wire(other[:10], True),
        "certificate.tsv": table(records),
        "rankings.tsv": table(scores),
        "orders.json": (json.dumps(orders, separators=(",", ":")) + "\n").encode(),
    }


def confirm(files):
    for name, sha in PINS.items():
        assert digest(files[name]) == sha, name
    for name, sha in TYPED.items():
        assert typed_digest(files[name]) == sha, name
    for name in ("certificate.tsv", "rankings.tsv"):
        assert files[name] == (ROOT / name).read_bytes(), name


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--expand", action="store_true", help="cross-check each addition of both witnesses")
    p.add_argument("--extract", type=Path, help="write generated files to a new directory")
    args = p.parse_args()
    entries = (ROOT / "SHA256SUMS").read_text().splitlines()
    assert len(entries) == 8
    assert {v.split('  ', 1)[1] for v in entries} == {
        'README.md', 'query.rq', 'witness.py', 'checks.py', 'replay.py', 'verify.sh',
        'certificate.tsv', 'rankings.tsv'}
    for line in entries:
        sha, name = line.split("  ", 1)
        assert Path(name).name == name and digest((ROOT / name).read_bytes()) == sha, name
    files = calculate(args.expand)
    confirm(files)
    from checks import exercise
    exercise(files, confirm)
    if args.extract:
        args.extract.mkdir()
        for name, content in files.items():
            (args.extract / name).write_bytes(content)
    print("Verified both ordered answer hashes, 40 bags, 4,075,500 occurrences and all cutoffs.")
    print("The ten differing groups need 420 to 512 tail positions each, totaling 4,692.")


if __name__ == "__main__":
    main()
