"""Capture or replay three expanded WDBench endpoint-domain checks without timings."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from domain_effects import pair
from trials import TRIPLES, cases, checksum, require, session
from run import check_body, graph

KEYS = ("c2rpqs/133", "c2rpqs/132", "c2rpqs/129")
STORE = "6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202"
REF = Path(__file__).resolve().parents[2] / "results/crj-reference/independent-v1.json"


def capture(args):
    require(checksum(args.store / "MANIFEST") == STORE, "wrong store")
    pool = {case.key: case for case in cases(args.wd, "full")}
    rows = {}
    for arm in ("scalar", "bits"):
        records = rows["domain-" + arm] = []
        with TemporaryDirectory() as scratch:
            dispatch = Path(scratch) / "dispatch"
            domains = Path(scratch) / "domains"
            dispatch.touch()
            domains.touch()
            config = argparse.Namespace(timeout=60, grace=2, startup_timeout=200, store=args.store,
                                        memory_mb=1024, cache_mb=1024, max_bytes=536870912,
                                        max_rows=1000000, expected_triples=TRIPLES, crj="meeting",
                                        domain=arm, factor="1", domain_path=domains, dispatch_path=dispatch)
            with dispatch.open() as f, domains.open() as g, session("ids", args.binary, config) as worker:
                for key in KEYS:
                    case = pool[key]
                    status, body = worker.ask(case.query)
                    typed = None if body is None else check_body(
                        body, case.variables, config.max_rows, status.get("id_rows")).get("typed")
                    batches = [{k: v for k, v in json.loads(line).items() if not k.endswith("_ns")} for line in f]
                    records.append(dict(id=key, status=status["status"], typed=typed, batches=batches,
                                        domain_stats=[json.loads(line) for line in g]))
    data = dict(dataset=graph(False), store=STORE, binary=checksum(args.binary), rows=rows)
    with args.output.open("x") as f:
        json.dump(data, f, indent=2)
        print(file=f)


def verify(data):
    require(data["dataset"] == graph(False) and data["store"] == STORE, "wrong graph")
    rows = data["rows"]
    reference = json.loads(REF.read_bytes())["answers"]
    require(list(rows) == ["domain-scalar", "domain-bits"], "wrong arms")
    for samples in rows.values():
        require(tuple(x["id"] for x in samples) == KEYS, "wrong cohort")
        for x in samples:
            require(x["status"] == "ok" and x["typed"] == reference[x["id"]], "answer changed")
    metrics = pair(rows, False)
    require(not any(v["fallback"] for v in metrics.values()), "inactive producer")
    return {k: sum(x[k] for x in metrics.values()) for k in ("scalar", "bits", "rows", "events")}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    for flag in ("binary", "store", "wd"):
        p.add_argument("--" + flag, type=Path)
    args = p.parse_args()
    if args.binary:
        require(args.store and args.wd, "capture requires all three inputs")
        capture(args)
    print(json.dumps(verify(json.loads(args.output.read_bytes())), indent=2))
