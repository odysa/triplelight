"""Make, independently recount and check rectangular triangle fixtures."""

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rect_cases import FIXED, SCALING, SCALES, spec
from rect_oracle import ROW, SMALL, check, oracle


def encoded(program):
    buf = bytearray()
    for triple in program.rows():
        buf.extend(ROW.pack(*triple))
        if len(buf) >= 8192 * ROW.size:
            yield bytes(buf)
            buf.clear()
    if buf:
        yield bytes(buf)


def stream(program, output=None):
    digest = sha256()
    for data in encoded(program):
        digest.update(data)
        if output is not None:
            output.write(data)
    return digest.hexdigest()


def plans():
    for name in FIXED + SCALING:
        for scale in (("toy",) if name in FIXED else SCALES):
            yield name, scale, spec(name, scale)


def catalog():
    yield "case\tscale\ttriples\tbytes\tPQ\tQR\tRP\tcount"
    for name, scale, program in plans():
        row = name, scale, program.size(), ROW.size*program.size(), *program.wedges, program.count
        yield "\t".join(str(x) if x is not None else "measure" for x in row)


def verify_model(program, truth, digest):
    check(program.size() == truth["input"]["triples"] and digest == truth["input"]["sha256"],
          "generator row identity")
    check(program.count is None or program.count == truth["count"], "closed-form count")
    wedges = tuple(truth["joins"][pair]["before"]["rows"] for pair in ("PQ", "QR", "RP"))
    check(wedges == program.wedges, "closed-form wedges")


def files(truth, bag):
    out = {"expected.json": (json.dumps(truth, sort_keys=True, separators=(",", ":"))+"\n").encode(),
           "predicates.txt": (" ".join(map(str, truth["predicates"]))+"\n").encode()}
    if bag is not None:
        out["solutions.le"] = bag
    sums = {name: sha256(data).hexdigest() for name, data in out.items()}
    if truth["case"] != "external":
        sums["triples.le"] = truth["input"]["sha256"]
    out["SHA256SUMS"] = "".join(f"{v}  {k}\n" for k, v in sorted(sums.items())).encode()
    return out


def make(folder, name, scale, source=None, predicates=None):
    folder.mkdir(mode=0o700)
    if source is None:
        program = spec(name, scale)
        predicates = program.predicates
        source = folder/"triples.le"
        with source.open("xb") as dest:
            digest = stream(program, dest)
    truth, bag = oracle(source, predicates)
    if name != "external":
        verify_model(program, truth, digest)
    truth.update(case=name, scale=scale)
    for rel, data in files(truth, bag).items():
        with (folder/rel).open("xb") as f:
            f.write(data)
    return truth


def verify(folder, source=None, count=None, result=None):
    check(folder.is_dir() and not folder.is_symlink(), "reference folder")
    names = set()
    for path in folder.iterdir():
        check(path.is_file() and not path.is_symlink(), "unexpected directory or link")
        names.add(path.name)
    meta = folder/"expected.json"
    check(meta.stat().st_size <= 16*1024**2, "metadata bound")
    saved = json.loads(meta.read_bytes())
    name, scale = saved["case"], saved["scale"]
    if name != "external":
        check(source is None, "unexpected external input")
        source = folder/"triples.le"
        program = spec(name, scale)
        predicates = program.predicates
    else:
        check(source is not None and scale is None, "external --input required")
        predicates = tuple(saved["predicates"])
    truth, bag = oracle(source, predicates)
    if name != "external":
        verify_model(program, truth, stream(program))
    truth.update(case=name, scale=scale)
    expected = files(truth, bag)
    check(names == set(expected) | ({"triples.le"} if name != "external" else set()), "file census")
    for rel, data in expected.items():
        path = folder/rel
        check(path.stat().st_size == len(data) and path.read_bytes() == data, "bad "+rel)
    if count is not None:
        check(type(count) is int and count == truth["count"], "candidate count")
    if result is not None:
        check(bag is not None and result.is_file() and result.stat().st_size == len(bag),
              f"candidate bag size or coverage (limit {SMALL})")
        check(sorted(ROW.iter_unpack(result.read_bytes())) == list(ROW.iter_unpack(bag)),
              "candidate bag including multiplicity")
    return truth


def compare(baseline, trial):
    a, b = verify(baseline), verify(trial)
    pair = a["case"], b["case"]
    supported = (("bridge", "switch"), ("repeat", "scramble"),
                 ("uniform", "parity"), ("uniform-live", "parity-live"))
    check(a["scale"] == b["scale"] and pair in supported,
          "pair or profile")
    check(a["input"]["sha256"] != b["input"]["sha256"] and
          a["input"]["bytes"] == b["input"]["bytes"], "perturbation")
    for k in "PQR":
        for side in ("out", "in"):
            x, y = (t["degrees"][k][side] for t in (a, b))
            check(x["degree_sha256"] == y["degree_sha256"], "labelled degrees")
            if pair[0].startswith("uniform"):
                check(x["unit_runs"] == y["unit_runs"], "adjacent-ID runs")
            if k == "P" or pair[0] != "bridge":
                check(x["list_classes"] < y["list_classes"], "expected fewer repeated lists")
            else:
                check(x == y, "unchanged directions")
    for join in a["joins"]:
        x, y = (t["joins"][join] for t in (a, b))
        check(x["hubs"] == y["hubs"], "middle degree products")
        if pair[0] in ("bridge", "uniform"):
            check(x == y, "changed endpoint projection")
        if pair[0] == "uniform-live":
            check(x["before"] == y["before"] and x["left_after"] == y["left_after"] and
                  x["after"]["hist"] == y["after"]["hist"] and
                  x["after"]["endpoint_sha256"] != y["after"]["endpoint_sha256"], "live pair")
    if pair[0] in ("bridge", "uniform"):
        check(a["bag_sha256"] == b["bag_sha256"] and a["count"] == b["count"] == 8,
              "solution identity")
    return {"degree_match": True, "before_bags_match_required": pair[0] != "repeat",
            "solution_identity_required": pair[0] in ("bridge", "uniform"),
            "unique_payload": [sum(v["unique_payload"] for sides in t["degrees"].values()
                                   for v in sides.values()) for t in (a, b)],
            "counts": [a["count"], b["count"]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="op", required=True)
    sub.add_parser("list")
    gen = sub.add_parser("make")
    gen.add_argument("name", choices=FIXED + SCALING)
    gen.add_argument("scale", choices=SCALES)
    gen.add_argument("folder", type=Path)
    ref = sub.add_parser("oracle")
    ref.add_argument("input", type=Path)
    ref.add_argument("predicates", nargs=3, type=int)
    ref.add_argument("folder", type=Path)
    check_one = sub.add_parser("verify", allow_abbrev=False)
    check_one.add_argument("folder", type=Path)
    check_one.add_argument("--input", type=Path)
    check_one.add_argument("--count", type=int)
    check_one.add_argument("--bag", type=Path)
    pair = sub.add_parser("pair")
    pair.add_argument("baseline", type=Path)
    pair.add_argument("trial", type=Path)
    args = parser.parse_args()
    if args.op == "list":
        print("\n".join(catalog()))
        return
    if args.op == "pair":
        print(json.dumps(compare(args.baseline, args.trial), sort_keys=True))
        return
    if args.op == "make":
        result = make(args.folder, args.name, args.scale)
    elif args.op == "oracle":
        result = make(args.folder, "external", None, args.input, args.predicates)
    else:
        result = verify(args.folder, args.input, args.count, args.bag)
    print(json.dumps({"case": result["case"], "scale": result["scale"],
                      "input": result["input"], "predicates": result["predicates"],
                      "wedges": {k: v["before"]["rows"] for k, v in result["joins"].items()},
                      "count": result["count"], "bag_sha256": result["bag_sha256"],
                      "checked_count": getattr(args, "count", None) is not None,
                      "checked_bag": getattr(args, "bag", None) is not None}, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        raise SystemExit(f"rejected: {error}") from error
