"""Exercise all endpoint degree directions on compact predicates surviving the screen."""

import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

import contact_demo as demo
from contact_demo import checksum, require
from contact_pressure import provenance
import contact_rent_yago as rent
import contact_yago as study
from contact_yago_cases import GRAPH, closure, graphs, typed

RESULTS = Path(__file__).resolve().parents[2] / "results/crj-contact/rent"
SCOPE = "b72a991dded1e2a8357f8dc4b14fcdb10c48e38a441c470aa24613dff638d072"


def selected():
    raw = (RESULTS / "scope.json").read_bytes()
    require(checksum(raw) == SCOPE, "unaudited scope")
    return [r["label"] for r in json.loads(raw)["results"] if not r["excluded"]]


def pattern(key, leaf, predicate, side):
    a, b = (key, leaf) if side == "out" else (leaf, key)
    return f"?{a} {predicate} ?{b}"


def texts(predicate):
    local = predicate.strip("<>").split("/")[-1].split("#")[-1]
    for s, t in product(("out", "in"), repeat=2):
        source = pattern("s", "a", predicate, s)
        target = pattern("t", "b", predicate, t)
        query = (
            "SELECT (COUNT(*) AS ?n) WHERE { " + f"{source} . {target} . ?s {predicate}+ ?t" + " }"
        )
        yield f"{local}-{s}-{t}", query, s, t


def questions(base):
    raw = (base / "graph.nt").read_bytes()
    require(checksum(raw) == GRAPH, "wrong YAGO excerpt")
    labels = selected()
    paths = graphs(raw.decode().splitlines(), set(labels))
    for p in labels:
        graph = paths[p]
        incoming = Counter(t for targets in graph.values() for t in targets)
        outgoing = Counter({s: len(targets) for s, targets in graph.items()})
        degree = {"out": outgoing, "in": incoming}
        queries = list(texts(p))
        totals, cells = Counter(), Counter()
        for root in graph:
            reached = closure(graph, root)
            for side, weights in degree.items():
                live = [weights[t] for t in reached if t in weights]
                amount = sum(live)
                for key, _, left, right in queries:
                    if side == right and root in degree[left]:
                        totals[key] += degree[left][root] * amount
                        cells[key] += len(live)
        for key, query, left, right in queries:
            yield (
                key,
                query,
                dict(
                    target=typed(totals[key]),
                    scalar=totals[key],
                    distinct=cells[key],
                    sources=len(degree[left]),
                    targets=len(degree[right]),
                    sha256=checksum(query.encode()),
                ),
            )


REFERENCE = "4e1b5d4cb144714d773e5212432e653e677891a989e17c75b551a766499179ba"


FIRST = "90e5365e770e63d83336a7a775aa120a9005c6359dd2cd6207a2143ef935ee40"


def expired():
    path = RESULTS / "degrees.json.gz"
    require(checksum(path.read_bytes()) == FIRST, "changed primary attempts")
    panel = rent.read(path)
    rows = panel["rows"]
    missed = {r["name"] for r in rows if r["status"] == "memory_limit"}
    require(
        all((r["name"] in missed) == (r["status"] == "memory_limit") for r in rows),
        "retry scope must be all and only memory failures",
    )
    return [r for r in panel["meta"]["requests"] if r["name"] in missed]


def capture(release, base, private, retry=False, *, panel=rent.PANEL, worker=None):
    demo.fresh_env()
    db = base / "db"
    refs = list(questions(base))
    requests = study.targets(refs)
    require(study.fingerprint(requests) == REFERENCE, "new degree references")
    if retry:
        requests = expired()
        names = {r["name"] for r in requests}
        refs = [q for q in refs if q[0] in names]
        require(study.targets(refs) == requests, "changed retry target")
    prior = rent.read(RESULTS / "ledger.json.gz")["meta"]
    if worker is not None:
        require(not retry and worker["db"] == prior["db"], "different degree store or retry")
        require((worker["source"], worker["tree"]) == panel.pin, "wrong worker revision")
    require(provenance(release).items() <= (worker or prior).items(), "different worker builds")

    def hashes():
        return {f.name: checksum(f.read_bytes()) for f in db.iterdir() if f.is_file()}

    require(hashes() == prior["db"], "different native store")
    private.mkdir(mode=0o700)
    meta = dict(provenance(release), requests=requests, graph=GRAPH, db=hashes(), scope=SCOPE)
    if retry:
        meta.update(first=FIRST, memory_mb=256)
    (private / "meta.json").write_text(json.dumps(meta, sort_keys=True) + "\n")
    with (private / "rows.jsonl").open("x") as out:
        for index, selection in enumerate(study.schedule(panel)):
            mode, plan, sweep = selection
            flags = study.settings(db, plan, sweep)
            if retry:
                flags.memory_mb = 256
            root = private / str(index)
            root.mkdir()
            binary = release / demo.FILES[mode]
            for row in study.requests(root, binary, selection, flags, refs):
                print(json.dumps(row, sort_keys=True, separators=(",", ":")), file=out, flush=True)
                print(index, mode, plan, sweep, row["name"], row["call"], row["status"], flush=True)
    require(hashes() == prior["db"], "changed native store")


def verify(data):
    result = verify_against(data, rent.PANEL, rent.read(RESULTS / "ledger.json.gz")["meta"])
    rent.verify_decisions(data)
    return result


def verify_against(data, panel, base):
    meta = data["meta"]
    require((base["source"], base["tree"]) == panel.pin, "different panel")
    require(meta["scope"] == SCOPE, "changed structural selection")
    for key in ("graph", "source", "tree", "db", "binaries", "compiler"):
        require(meta[key] == base[key], "changed degree inputs")
    retry = "first" in meta
    if retry:
        require(
            meta["first"] == FIRST and meta["memory_mb"] == 256 and meta["requests"] == expired(),
            "changed 256 MiB repeat",
        )
    else:
        require(study.fingerprint(meta["requests"]) == REFERENCE, "different degree products")
    expected = {
        name: checksum(query.encode()) for p in selected() for name, query, _, _ in texts(p)
    }
    refs = {ref["name"]: ref for ref in meta["requests"]}
    if retry:
        expected = {k: v for k, v in expected.items() if k in refs}
    require({k: v["sha256"] for k, v in refs.items()} == expected, "changed query text")
    result = study.verify_rows(data["rows"], meta["requests"], panel)
    for r in data["rows"]:
        ref = refs[r["name"]]
        if r["status"] == "ok":
            (f,) = r["factor_path"]
            dims = ref["sources"], ref["targets"]
            if r["sweep"] == "column":
                dims = dims[::-1]
            require(
                (f["sources"], f["targets"]) == dims and f["count"] == ref["scalar"],
                "different actual factor sizes",
            )
        else:
            require(not r["factor_path"] and "typed" not in r, "partial failed answer")
        for d in r["dispatch_path"]:
            require(d["contact_policy"] == r["plan"].removeprefix("contact-"), "wrong attempt")
            require(
                d["peak_bytes"] <= (256 if retry else 128) << 20,
                "native reservation above configured limit",
            )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="action", required=True)
    take = cmd.add_parser("capture")
    take.add_argument("release", type=Path)
    take.add_argument("base", type=Path)
    take.add_argument("private", type=Path)
    take.add_argument("--retry", action="store_true")
    pack = cmd.add_parser("pack")
    pack.add_argument("private", type=Path)
    pack.add_argument("archive", type=Path)
    check = cmd.add_parser("verify")
    check.add_argument("archive", type=Path)
    args = parser.parse_args()
    if args.action == "capture":
        capture(args.release.resolve(), args.base.resolve(), args.private.resolve(), args.retry)
    data = rent.read(args.archive) if args.action == "verify" else study.packed(args.private)
    print(verify(data))
    if args.action == "pack":
        rent.archive(data, args.archive)


if __name__ == "__main__":
    main()
