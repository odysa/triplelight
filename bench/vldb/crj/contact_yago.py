#!/usr/bin/env python3
"""Paired weighted CRJ diagnostics on unmodified and adverse real-graph counts."""

import argparse
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass
import gzip
import json
from pathlib import Path
import platform

import contact_demo as demo
from contact_demo import checksum, require
from contact_mask import SOURCE, TREE
from contact_pressure import provenance
from contact_yago_cases import GRAPH, MANIFESTS, cases, typed

ARMS = ("retire", "contact-retire", "contact-bits", "contact-fold", "contact-switch")
DEADLINE = 5
TRIPLES = 299694
REPLAYS = 2
REFERENCE = "f91556ab56e8c9246c6209e76d5aff67b278c942ade1bb75c22dde12c636e26c"
LOGS = ("dispatch_path", "factor_path", "memory_log")


@dataclass(frozen=True)
class Panel:
    pin: tuple[str, str]
    arms: tuple[str, ...]
    same_stream: frozenset[str]
    default: bool = False


ORIGINAL = Panel((SOURCE, TREE), ARMS, frozenset(ARMS[2:]), True)


def schedule(panel=ORIGINAL):
    trials = [("default", None)] if panel.default else []
    trials.extend((a, s) for a in panel.arms for s in ("row", "column"))
    for i, (plan, sweep) in enumerate(trials):
        modes = list(demo.FILES)
        for mode in modes[:: 1 if i % 2 == 0 else -1]:
            yield mode, plan, sweep


def targets(questions):
    return [dict(name=label, **ref) for label, _, ref in questions]


def fingerprint(refs):
    return checksum(json.dumps(refs, sort_keys=True, separators=(",", ":")).encode())


def settings(db, arm, sweep):
    args = demo.worker_args(db, TRIPLES, "contact-retire", "carry", sweep)
    args.timeout = DEADLINE
    if arm == "default":
        args.crj = args.factor = args.frame = None
    else:
        args.crj = "paired" if arm == "retire" else "meeting"
        args.factor = arm
    return args


def requests(root, binary, selection, flags, questions):
    mode, plan, sweep = selection
    with ExitStack() as stack:
        files = {}
        for tag in LOGS:
            path = root / tag
            setattr(flags, tag, path)
            files[tag] = stack.enter_context(path.open("x+b"))
        worker = stack.enter_context(demo.session(mode, binary, flags))
        for label, query, reference in questions:
            for call in range(REPLAYS):
                sample, body = worker.ask(query.encode())
                if body is not None:
                    sample.update(demo.check_body(body, {"n"}, 8, sample.get("id_rows")))
                    if sample["status"] == "ok":
                        cells = json.loads(body)["results"]["bindings"]
                        sample["cell"] = cells[0].get("n") if len(cells) == 1 else None
                        if list(sample["typed"]) != reference["target"]:
                            sample["status"] = "mismatch"
                for tag, stream in files.items():
                    sample[tag] = [json.loads(line) for line in stream]
                yield dict(name=label, mode=mode, plan=plan, sweep=sweep, call=call, **sample)


def capture(release, inputs, private, panel=ORIGINAL):
    demo.fresh_env()
    db = inputs / "db"
    native = json.loads((inputs / "native.json").read_bytes())
    require(
        native["rows"] == TRIPLES
        and native["layout"] == "A"
        and native["dictionary_sha256"] == checksum((db / "dictionary.unified").read_bytes()),
        "wrong store",
    )
    questions = cases(inputs)
    refs = targets(questions)
    require(fingerprint(refs) == REFERENCE, "reference changed")
    meta = dict(
        **provenance(release),
        graph=GRAPH,
        manifests=MANIFESTS,
        native=native,
        db={f.name: checksum(f.read_bytes()) for f in db.iterdir() if f.is_file()},
        machine=platform.machine(),
        os=platform.system(),
        requests=refs,
        memory_mb=128,
        cache_mb=32,
        timeout_s=DEADLINE,
    )
    require((meta["source"], meta["tree"]) == panel.pin, "wrong candidate")
    private.mkdir(mode=0o700)
    (private / "meta.json").write_text(json.dumps(meta, sort_keys=True) + "\n")
    with (private / "rows.jsonl").open("x") as out:
        for index, selection in enumerate(schedule(panel)):
            mode, arm, sweep = selection
            root = private / str(index)
            root.mkdir()
            counts = Counter()
            flags = settings(db, arm, sweep)
            for row in requests(root, release / demo.FILES[mode], selection, flags, questions):
                print(json.dumps(row, sort_keys=True, separators=(",", ":")), file=out, flush=True)
                counts[row["status"]] += 1
            print(index, mode, arm, sweep, dict(counts), flush=True)
    require(
        meta["db"] == {f.name: checksum(f.read_bytes()) for f in db.iterdir() if f.is_file()},
        "base changed during measurement",
    )


def packed(root):
    return dict(
        meta=json.loads((root / "meta.json").read_bytes()),
        rows=[json.loads(line) for line in (root / "rows.jsonl").read_bytes().splitlines()],
    )


def active(name):
    return name not in ("typed-forward", "typed-reverse", "triangles-edge") and not name.endswith(
        ("-star", "-shared")
    )


def stable(sample):
    return [
        {k: v for k, v in batch.items() if not k.endswith("_ns")}
        for batch in sample["dispatch_path"]
    ]


def verify(data, panel=ORIGINAL):
    meta, rows = data["meta"], data["rows"]
    require((meta["source"], meta["tree"]) == panel.pin, "wrong binary revision")
    require(
        meta["graph"] == GRAPH
        and meta["manifests"] == MANIFESTS
        and meta["native"]["rows"] == TRIPLES
        and meta["native"]["layout"] == "A"
        and meta["db"]["dictionary.unified"] == meta["native"]["dictionary_sha256"],
        "wrong base",
    )
    require(
        (meta["memory_mb"], meta["cache_mb"], meta["timeout_s"]) == (128, 32, DEADLINE),
        "wrong limits",
    )
    require(fingerprint(meta["requests"]) == REFERENCE, "alternative reference")
    return verify_rows(rows, meta["requests"], panel)


def verify_rows(rows, requests, panel):
    refs = {r["name"]: r for r in requests}
    expected = [
        (*control, name, call)
        for control in schedule(panel)
        for name in refs
        for call in range(REPLAYS)
    ]
    require(
        [(r["mode"], r["plan"], r["sweep"], r["name"], r["call"]) for r in rows] == expected,
        "plan or attempt omitted or reordered",
    )
    observations = Counter()
    work, stream, controls = {}, {}, {}
    for row in rows:
        ref = refs[row["name"]]
        status = row["status"]
        observations[status] += 1
        require(status in ("ok", "timeout", "memory_limit"), "unverified outcome")
        if status != "ok":
            continue
        name, plan = row["name"], row["plan"]
        identity = (name, plan, row["sweep"])
        decision = (row["factor_path"], stable(row))
        require(controls.setdefault(identity, decision) == decision, "surface or repetition drift")
        require(
            len(row["factor_path"]) == int(plan != "default" and active(name)),
            "unexpected factor dispatch",
        )
        cell = row["cell"]
        require(
            cell["type"] == "literal"
            and cell["datatype"] == demo.TYPES
            and cell["value"].isdecimal()
            and row["typed"] == typed(int(cell["value"]))
            and row["typed"] == ref["target"],
            "wrong typed count",
        )
        for factor in row["factor_path"]:
            require(factor["count"] == int(cell["value"]), "factor answer disagrees")
            require(len(row["dispatch_path"]) == 1, "missing search receipt")
            batch = row["dispatch_path"][0]
            require(
                batch["strategy"] == ("paired" if plan == "retire" else "meeting")
                and batch["events"] == batch["seeks"] + batch["frame_advances"]
                and batch["edges"] <= batch["events"],
                "unexpected search control",
            )
        contacts = [d for d in row["dispatch_path"] if d.get("contact_policy")]
        require(
            len(contacts) == int(plan.startswith("contact-") and active(name)), "wrong dispatch"
        )
        for d in contacts:
            require(d["contact_policy"] == plan.removeprefix("contact-"), "wrong contact")
            require(
                d["plus"] and not d["fallback"] and len(row["factor_path"]) == 1,
                "unexpected refusal",
            )
            f = row["factor_path"][0]
            # The search receipt names only opened roles. A row solved
            # entirely through reverse arrivals still contributes to COUNT.
            omitted = d["contact_unopened"]
            opened = [d["sources"], d["targets"]]
            opened[int(d["contact_transposed"])] += omitted
            require(opened == [f["sources"], f["targets"]], "unaccounted unopened rows")
            require(
                d["contact_bulk"] == f["bulk"]
                and d["pairs"] == f["scanned"]
                and f["bulk"] + f["scanned"] == f["sources"] * f["targets"] <= d["rows"],
                "bad certificate partition",
            )
            require(
                d["events"] + d["contact_reserved"] + d["contact_redeemed"] == 2 * d["rounds"]
                and d["edges"] <= d["events"],
                "unbalanced events",
            )
            key = (name, row["sweep"])
            events = tuple(d[k] for k in ("events", "edges", "rounds", "contact_events", "rows"))
            require(work.setdefault(key, events) == events, "changed paid work")
            if plan in panel.same_stream:
                decision = d["pairs"], d["demand_sha256"]
                require(stream.setdefault(key, decision) == decision, "changed ranked decisions")
    return dict(observations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    take = actions.add_parser("capture")
    take.add_argument("release", type=Path)
    take.add_argument("inputs", type=Path)
    take.add_argument("private", type=Path)
    seal = actions.add_parser("pack")
    seal.add_argument("private", type=Path)
    seal.add_argument("archive", type=Path)
    check = actions.add_parser("verify")
    check.add_argument("archive", type=Path)
    args = parser.parse_args()
    if args.action == "capture":
        capture(args.release.resolve(), args.inputs.resolve(), args.private.resolve())
    if args.action == "verify":
        data = json.loads(gzip.decompress(args.archive.read_bytes()))
    else:
        data = packed(args.private)
    summary = verify(data)
    if args.action == "pack":
        with args.archive.open("xb") as out:
            out.write(
                gzip.compress(
                    json.dumps(data, sort_keys=True, separators=(",", ":")).encode(), mtime=0
                )
            )
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
