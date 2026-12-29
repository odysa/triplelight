"""Reconstruct the registered workload using public receipts and an optional private checkout."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import prod
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
MANIFEST = "29e281fee6dd4002e6dfa561afade14c37754ac20996f8edaf96fceb633ef44e"
N = 1_253_567_798
PINS = {
    "vldb/wdbench/prepare.py": "43913858662cd1a636739f812cc621ee90cd2e189cade39af4deb3a84a4ce066",
    "vldb/wdbench/paired_scope.py": "7bc00c0ab34260501fa8551b7cabae5a7b23c491657206128e35390e1dea61d4",
    "vldb/wdbench/factor_scope.py": "33cdc7314caa4e433a5ed0b5bf0e8d270e0025dc9e3a7b87f2a3694e2f652469",
    "vldb/wdbench/variant.json": "27ca309319c4a0b099924f1a90e5c41442b5a8a3472235718bd34eac270f443f",
    "results/vldb-wave75/derived.json": "e98c84dc0dfa205dad4458d822d9e193e789a92fe3aace4593fce7dd00420aee",
    "results/wd-cardinality-hdt/registration.json": "348243dee5081d8704251a0f13b029e0140748905dfb615ca3a2bc3b8e579c89",
    "results/wd-cardinality-hdt/scan.out": "2eb9226453493cad1f00df23d3c5ba27b3b7e4da2a069550426ebe4908ddd9e5",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def encode(obj):
    return (json.dumps(obj, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def digest(raw):
    return sha256(raw).hexdigest()


def archive(repo):
    """Recover Jena bags and independent HDT counts without any query text."""
    sources = {}
    for name, pin in PINS.items():
        raw = (repo / "bench" / name).read_bytes()
        require(digest(raw) == pin, "input drift in " + name)
        sources[Path(name).name] = raw
    source = repo / "bench/vldb/wdbench"
    sys.path.insert(0, str(source))
    try:
        import prepare
        import paired_scope
        import factor_scope
    finally:
        sys.path.pop(0)
    for module in (prepare, paired_scope, factor_scope):
        require(Path(module.__file__).resolve() == source / (module.__name__ + ".py"), "module path")
    variant = json.loads(sources["variant.json"])
    wave = json.loads(sources["derived.json"])
    reg = json.loads(sources["registration.json"])
    graph = reg["graph"]
    require(wave["manifest_sha256"] == reg["manifest"] == MANIFEST and
            wave["graph"] == variant["variant"] == graph["graph_variant"] == "derived-55-v1" and
            wave["hdt_sha256"] == variant["hdt_sha256"] == graph["hdt_sha256"] and
            wave["mapping_sha256"] == digest(sources["variant.json"]) == graph["mapping_sha256"] and
            wave["base_sha256"] == graph["index_sha256"] and
            variant["expected_triples"] == graph["expected_triples"] == N and
            variant["dataset"] == graph["dataset"] == "10.5281/zenodo.13741626", "mapping")
    keys = {f"{category}/{i}" for category, (size, _) in prepare.FILES.items() for i in range(1, size + 1)}
    outcomes = wave["modes"]["jena"]["outcomes"]
    require(len(keys) == 2658 and keys == outcomes.keys(), "scope")
    jena = {k: v for k, v in outcomes.items() if type(v) is list}
    require(len(jena) == 1065, "Jena coverage")
    for rows, token in jena.values():
        require(type(rows) is int and 0 <= rows <= 100000 and re.fullmatch("[a-f0-9]{64}", token), "bag")
    direct = sorted((k for k in keys if k.startswith(("single_bgps/", "multiple_bgps/", "opts/"))),
                    key=lambda k: digest(k.encode()))
    scan = sources["scan.out"].decode("ascii").splitlines()
    require(scan[0] == "H 1253567798 92498623 8604 305877616 33580954 889 1633" and
            scan[-1] == "E 1459" and len(direct) == 1459, "HDT scope")
    counts = {}
    for i, (key, line) in enumerate(zip(direct, scan[1:-1], strict=True)):
        kind, slot, shape, center, opt, n = line.split()
        require(kind == "R" and slot == str(i) and reg["shapes"][key] == [shape, int(center), int(opt)],
                "HDT registration order")
        if n != "-":
            require(shape == "stars" and n.isdigit(), "HDT result")
            counts[key] = int(n)
            require(key not in jena or jena[key][0] == counts[key], "oracle disagreement")
    singles = {k: counts[k] for k in direct if k.startswith("single_bgps/")}
    require(len(counts) == 1148 and len(singles) == 280, "scan coverage")
    facts = dict(manifest=MANIFEST, revision=prepare.REVISION, graph=graph,
                 jena_bags=len(jena), scanned=len(counts), overlapping=len(counts.keys() & jena.keys()),
                 singles=len(singles), singles_jena=len(singles.keys() & jena.keys()),
                 singles_zero=sum(n == 0 for n in singles.values()),
                 single_counts_sha256=digest(encode(singles)), jena_sha256=digest(encode(sorted(jena.items()))))
    return facts, jena, counts, direct, reg["all_input_sha256"], prepare, paired_scope


def solve(equations):
    """Solve products of known intersection sizes with exactly one unknown factor."""
    exact = {}
    while True:
        before = len(exact)
        for factors, count in equations:
            known = prod(exact[k] ** n for k, n in factors.items() if k in exact)
            missing = factors.keys() - exact.keys()
            if not missing or known == 0:
                require(known == count, "inconsistent product")
            elif len(missing) == 1:
                k, = missing
                lo, hi = 0, N + 1
                while hi - lo > 1:
                    mid = (lo + hi) // 2
                    if known * mid ** factors[k] <= count:
                        lo = mid
                    else:
                        hi = mid
                require(known * lo ** factors[k] == count, "nonintegral posting evidence")
                exact[k] = lo
        if before == len(exact):
            return exact


def lengths(queries, jena, counts, scope):
    """Lower bounds on individual postings. General join output sizes do not qualify."""
    pairs, visible, equations, long_keys = {}, set(), [], set()
    for k, q in queries.items():
        core, all_atoms, _ = scope.direct(q)
        direct = scope.postings(core)
        pairs[k] = [a[1:] for a in direct]
        if scope.postings(all_atoms):
            visible.add(k)
        if q.category not in ("single_bgps", "multiple_bgps") or not direct:
            continue
        n = counts.get(k, jena[k][0] if k in jena else None)
        if n is None:
            continue
        if len(q.variables) == 1 and n >= 512:
            long_keys.update(pairs[k])
        if len(core) == len(direct):
            groups = defaultdict(set)
            for subject, p, o in direct:
                groups[subject].add((p, o))
            equations.append((Counter(frozenset(v) for v in groups.values()), n))
    exact = solve(equations)
    for group, size in exact.items():
        if size >= 512:
            long_keys.update(group)
    for k, q in queries.items():
        if q.category == "single_bgps" and pairs[k]:
            require(exact[frozenset(pairs[k])] == counts[k], "independent posting length")
    return pairs, visible, long_keys


def rank(tag, key):
    return digest(f"slim-pos-v1|{tag}|{key}".encode("ascii"))


def order(suite, block, keys):
    pair, reverse = divmod(block, 2)
    return sorted(keys, key=lambda k: rank(f"{suite}|{pair}", k), reverse=bool(reverse))


def band(size):
    for end, label in ((0, "empty"), (N % 256, "short"), (256, "tail"), (511, "phase")):
        if size <= end:
            return label
    return "long"


def select(queries, jena, counts, scope):
    pairs, visible, long_keys = lengths(queries, jena, counts, scope)
    natural = {k for k in jena if k in visible or k.startswith("single_bgps/")}
    small = sorted(k for k in natural if jena[k][0] <= 4096)
    strata, singles, chosen = defaultdict(list), {}, {}
    for k in small:
        keys = pairs[k]
        if k.startswith("single_bgps/"):
            label = band(counts[k]) if keys else "nonpos"
            strata[label].append(k)
            if label == "long":
                singles[keys[0]] = k
        elif len(keys) > len(set(keys)):
            strata["duplicate"].append(k)
        elif len(keys) >= 2 and long_keys.intersection(keys):
            strata["multi"].append(k)
    for label, pool in strata.items():
        for k in sorted(pool, key=lambda v: rank("mini", v))[:4]:
            chosen[k] = label
    bridges = [(singles[key], k) for k in small if not k.startswith("single_bgps/")
               for key in set(pairs[k]) if key in singles]
    for a, b in bridges:
        chosen.setdefault(a, "bridge")
        chosen.setdefault(b, "bridge")
    exposure = {k: ("long" if long_keys.intersection(v) else "short" if v else "none")
                for k, v in pairs.items()}
    require(len(chosen) == 36 and len(bridges) == 2, "mini coverage")
    info = dict(natural=len(natural), small=len(small), pools={k: len(v) for k, v in strata.items()},
                bridges=len(bridges), long_keys=len(long_keys))
    all_counts = {"count/" + k: band(counts[k]) if pairs[k] else "nonpos"
                  for k in queries if k.startswith("single_bgps/")}
    return info, exposure, {"mini": chosen, "counts": all_counts}


def build(repo, source):
    facts, jena, counts, direct, hdt_sha, prepare, scope = archive(repo)
    original = prepare.cases(source, "full")
    raw = (json.dumps(prepare.manifest(original, "full"), indent=2) + "\n").encode()
    require(digest(raw) == MANIFEST, "original text manifest")
    queries = {q.key: q for q in original}
    require(digest(b"".join(queries[k].query + b"\n" for k in direct)) == hdt_sha, "scan input")
    enrollment, exposure, suites = select(queries, jena, counts, scope)
    summary = {"archive": facts, "enrollment": enrollment}
    files, oracle, labels = {}, {}, {}
    for suite, selected in suites.items():
        requests = {}
        for key in sorted(selected):
            k = key.removeprefix("count/")
            q = queries[k]
            if suite == "counts":
                require(q.query.startswith(b"SELECT * WHERE"), "projection")
                text = q.query.replace(b"SELECT * WHERE", b"SELECT (COUNT(*) AS ?n) WHERE", 1)
                ref = dict(query_sha256=digest(text), variables=["n"],
                           method="hdt-subject-scan", integer=str(counts[k]))
            else:
                text = q.query
                ref = dict(query_sha256=digest(text), variables=sorted(q.variables),
                           method="jena-mapped", typed=jena[k])
            oracle[key] = ref
            requests[key] = dict(id=key, query=text.decode())
        labels[suite] = [dict(id=k, exposure=exposure[k.removeprefix("count/")], stratum=selected[k])
                         for k in order(suite, 0, selected)]
        for b in range(6):
            files[f"manifests/{suite}-{b:02}.json"] = encode([requests[k] for k in order(suite, b, selected)])
        summary[suite] = dict(
            cases=len(selected), strata=Counter(selected.values()),
            exposure=Counter(x["exposure"] for x in labels[suite]),
            response_rows=sum(oracle[k].get("typed", [1])[0] for k in selected),
            zero_bags=sum(oracle[k].get("typed", [1])[0] == 0 for k in selected),
            answers_sha256=digest(encode({k: oracle[k] for k in sorted(selected)})),
        )
    files["oracle.json"] = encode(oracle)
    files["labels.json"] = encode(labels)
    summary["sha256"] = {name: digest(raw) for name, raw in files.items()}
    return summary, files


def check_files(files, pins):
    require({name: digest(data) for name, data in files.items()} == pins, "private artifacts changed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=HERE.parents[3])
    parser.add_argument("--source", type=Path, help="WDBench root containing Queries")
    parser.add_argument("--emit", type=Path, help="new private folder for the reconstructed files")
    args = parser.parse_args()
    expected = json.loads((HERE / "panel.json").read_bytes())
    if not args.source:
        require(args.emit is None, "--emit needs --source")
        require(archive(args.repo.resolve())[0] == expected["archive"], "archive mismatch")
        print("Verified public archives. Supply --source for selection, query bytes and private answers.")
        return
    observed, files = build(args.repo.resolve(), args.source)
    require(observed == expected, "panel mismatch")
    check_files(files, expected["sha256"])
    if args.emit:
        args.emit.mkdir(mode=0o700)
        (args.emit / "manifests").mkdir(mode=0o700)
        for name, data in files.items():
            with (args.emit / name).open("xb") as f:
                f.write(data)
    print("Verified 36 original SELECTs, 280 count rewrites, both oracles and 12 ordered manifests.")


if __name__ == "__main__":
    main()
