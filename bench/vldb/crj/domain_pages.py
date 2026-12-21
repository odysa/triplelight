"""Bounded WDBench endpoint-column checks. Publish hashes, never private traces."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from domain_wd import KEYS, REF, STORE
from trials import TRIPLES, canonical, cases, check_body, checksum, controls, digest, graph, require, session

ARMS = ("bits", "span", "byte", "packed")
LOW = ("low", "low-byte")
REFERENCE = Path(__file__).resolve().parents[2] / "results/crj-domains/wd.json"


def observe(args, worker, case, dispatch, domain, trace):
    sample, body = worker.ask(case.query)
    if body is not None:
        sample.update(check_body(body, case.variables, 512, sample.get("id_rows")))
    record = dict(id=case.key, status=sample["status"])
    if sample["status"] == "ok":
        record.update(typed=sample["typed"], ordered=canonical(body, True))
    record["batches"] = [{k: v for k, v in json.loads(line).items() if not k.endswith("_ns")}
                         for line in dispatch]
    record["domain"] = [json.loads(line) for line in domain]
    for raw in trace:
        data = json.loads(raw)
        fields = {k: data[k] for k in ("plus", "inverse", "predicate_known", "pairs")}
        require("trace_sha256" not in record, "extra trace")
        require(len(data["pairs"]) == record["batches"][0]["pairs"] and
                len(data["events"]) == record["batches"][0]["events"], "trace and counters disagree")
        record.update(trace_sha256=digest(raw),
                      demand_sha256=digest(json.dumps(fields, separators=(",", ":")).encode()))
    # Durations on a shared host are useful for troubleshooting only.
    print(args.mode, args.memory_mb, args.domain, case.key, sample["status"],
          sample.get(args.mode + "_ns"), sample.get("wall_ns"), flush=True)
    return record


def capture(args):
    require(checksum(args.store / "MANIFEST") == STORE, "wrong graph layout")
    pool = {c.key: c for c in cases(args.wd, "full")}
    os.environ["RAYON_NUM_THREADS"] = "1"
    args.expected_triples, args.cache_mb = TRIPLES, 128
    args.max_rows, args.max_bytes = 512, 1 << 20
    args.timeout, args.grace, args.startup_timeout = 30, 2, 90
    receipt = dict(dataset=graph(False), store=STORE, binary=checksum(args.binary), mode=args.mode,
                   query_sha256={key: digest(pool[key].query) for key in KEYS}, memory_mib=args.memory_mb,
                   cache_mib=args.cache_mb, threads=1, max_rows=args.max_rows, max_bytes=args.max_bytes,
                   timeout=args.timeout, rows={})
    if args.low:
        receipt["profile"] = "sparse"
    for arm in (ARMS + LOW if args.low else ARMS):
        vars(args).update(controls("domain-" + arm))
        with TemporaryDirectory() as tmp:
            paths = [Path(tmp) / key for key in ("dispatch", "domain", "trace")]
            args.dispatch_path, args.domain_path = paths[:2]
            # Trace growth is charged against the query. Keep pressure
            # observations independent of this diagnostic reservation.
            args.trace_path = paths[2] if args.memory_mb == 128 else None
            with (paths[0].open("x+b") as dispatch, paths[1].open("x+b") as domain,
                  paths[2].open("x+b") as trace, session(args.mode, args.binary.resolve(), args) as worker):
                receipt["rows"][arm] = [observe(args, worker, pool[k], dispatch, domain, trace) for k in KEYS]
    require(checksum(args.store / "MANIFEST") == STORE and checksum(args.binary) == receipt["binary"],
            "graph or worker changed")
    with args.output.open("x") as out:
        print(json.dumps(receipt, indent=2), file=out)


def reservation(stats):
    n, links = stats["label_edges"], stats["link_edges"]
    count = min(n, (n + 5) // 6 + 256)
    hashed = 48 * count + 4 * (1 << (2 * count - 1).bit_length())
    pages = stats["span_pages"]
    directory = 68 * pages + 4 if pages else hashed
    if stats.get("low_groups", 0):
        groups = (2 * pages + 126) // 127
        require(pages and stats["low_groups"] == groups and n + 260 * groups < directory,
                "incorrect sparse group budget")
        directory = n + 260 * groups
    codes = n + 2 * ((n + 63) // 64) if stats["code_width"] == 1 else 2 * n
    require(directory <= hashed and codes <= 2 * n, "layout exceeded control")
    return directory + codes + min(n, 32640) * 16 + min(max(128, links), 65536) * 8 + 2 * stats["row_bytes"]


def verify(data):
    require(data["dataset"] == graph(False) and data["store"] == STORE, "graph drift")
    require(len(bytes.fromhex(data["binary"])) == 32 and data["mode"] in ("ids", "http"), "worker drift")
    sparse = data.get("profile") == "sparse"
    require(sparse or "profile" not in data, "unknown profile")
    caps = (7, 8, 16, 128) if sparse else (16, 128)
    require(data["memory_mib"] in caps and data["cache_mib"] == 128 and data["threads"] == 1
            and data["max_rows"] == 512 and data["max_bytes"] == 1 << 20 and data["timeout"] == 30,
            "changed limits")
    reference = json.loads(REF.read_bytes())
    require(data["query_sha256"] == {k: reference["query_sha256"][k] for k in KEYS}, "wrong queries")
    control = json.loads(REFERENCE.read_bytes())["rows"]["domain-bits"]
    require(tuple(data["rows"]) == (ARMS + LOW if sparse else ARMS), "changed policies")
    traces, order, summary = {}, {}, {}
    for arm, rows in data["rows"].items():
        require(tuple(r["id"] for r in rows) == KEYS, "changed cohort")
        result = summary[arm] = dict(status=dict(Counter(r["status"] for r in rows)))
        for row, base in zip(rows, control, strict=True):
            key = row["id"]
            (stats,) = row["domain"]
            direct = arm in ("span", "packed") + LOW
            narrow = arm in ("byte", "packed", "low-byte")
            require(stats.get("low_groups") == (2846 if arm in LOW else None), "wrong group count")
            require(stats["strategy"] == arm and stats["label_edges"] == 3_082_525
                    and stats["link_edges"] == 3_092_764 and stats["width"] == 114 and stats["row_bytes"] == 56
                    and stats["span_pages"] == (180669 if direct else 0)
                    and stats["span_seeks"] == (20 if direct else 0)
                    and stats["code_width"] == (1 if narrow else 2), "wrong ablation")
            charged = reservation(stats)
            require(charged == stats["requested"] == result.setdefault("requested_bytes", charged), "charge drift")
            if charged > data["memory_mib"] << 20:
                require(not stats["complete"] and stats["reserved"] == stats["subjects"] == stats["pivots"] == 0,
                        "partial producer after denied reservation")
                (batch,) = row["batches"]
                require(batch["fallback"] and batch["reason"] == "producer" and batch["events"] == 0
                        and row["status"] == "memory_limit" and "typed" not in row, "unexpected fallback")
            else:
                require(stats["complete"] and row["status"] == "ok" and stats["reserved"] == charged
                        and stats["multi"] == 90, "incomplete or wrong reservation")
                require(all(stats[k] == v for k, v in base["domain_stats"][0].items()
                            if k not in ("strategy", "reserved")), "producer work drift")
                (batch,) = row["batches"]
                require(all(batch[k] == v for k, v in base["batches"][0].items() if k != "peak_bytes"),
                        "CRJ work drift")
                require(charged + batch["peak_bytes"] <= data["memory_mib"] << 20, "over budget")
                result["peak_crj_bytes"] = max(result.get("peak_crj_bytes", 0), batch["peak_bytes"])
                if data["memory_mib"] != 128:
                    require("trace_sha256" not in row and "demand_sha256" not in row
                            and batch["peak_bytes"] == base["batches"][0]["peak_bytes"], "pressure instrumentation drift")
                else:
                    hashes = row["demand_sha256"], row["trace_sha256"]
                    require(all(len(bytes.fromhex(x)) == 32 for x in hashes) and traces.setdefault(key, hashes) == hashes,
                            "trace order drift")
            if row["status"] == "ok":
                require(row["typed"] == reference["answers"][key] and row["ordered"] == row["typed"]
                        and order.setdefault(key, row["ordered"]) == row["ordered"], "answer drift")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    for key in ("binary", "wd", "store"):
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--mode", choices=("ids", "http"), default="ids")
    parser.add_argument("--low", action="store_true", help="add sparse directory ablations")
    parser.add_argument("--memory-mb", choices=(7, 8, 16, 128), type=int, default=128)
    config = parser.parse_args()
    if config.binary:
        require(config.wd and config.store, "capture requires graph and query inputs")
        require(config.low or config.memory_mb in (16, 128), "7 and 8 MiB require --low")
        capture(config)
    print(json.dumps(verify(json.loads(config.output.read_bytes())), indent=2))
