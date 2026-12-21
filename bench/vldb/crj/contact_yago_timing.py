"""Warm, mirrored timing on all factorized YAGO cases from the diagnostic."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

import contact_demo as demo
from contact_demo import require
import contact_yago as study
from contact_pressure import provenance


def order(arms=study.ARMS):
    """Compare each arm at complementary positions within every block."""
    for block in (0, 1):
        for m, mode in enumerate(list(demo.FILES)[:: 1 if block == 0 else -1]):
            for s, sweep in enumerate(("row", "column")[:: 1 if m == 0 else -1]):
                shift = (m + 2 * s + block) % len(arms)
                rotation = arms[shift:] + arms[:shift]
                for half, sequence in enumerate((rotation, rotation[::-1])):
                    for plan in sequence:
                        yield block, mode, sweep, half, plan


def schedule(refs, block):
    pairs = [r for r in refs if study.active(r["name"])]
    require(len(pairs) == 81, "wrong timing scope")
    for repeat in (-1, 0, 1):
        for ref in pairs[:: 1 if block == 0 else -1]:
            yield repeat, ref


def collect(release, inputs, root, diagnostic, panel=study.ORIGINAL):
    demo.fresh_env()
    meta = diagnostic["meta"]
    require((meta["source"], meta["tree"]) == panel.pin, "wrong timing revision")
    require(provenance(release).items() <= meta.items(), "wrong timing worker")
    db = inputs / "db"

    def store():
        return {f.name: demo.checksum(f.read_bytes()) for f in db.iterdir() if f.is_file()}

    require(store() == meta["db"], "different timing base")
    questions = study.cases(inputs)
    refs = study.targets(questions)
    require(study.fingerprint(refs) == study.REFERENCE, "timing reference changed")
    texts = {name: text.encode() for name, text, _ in questions}
    root.mkdir(mode=0o700)
    bounds = dict(
        source=meta["source"],
        tree=meta["tree"],
        db=meta["db"],
        binaries=meta["binaries"],
        reference=study.REFERENCE,
        memory_mb=128,
        cache_mb=32,
        timeout_s=study.DEADLINE,
    )
    (root / "meta.json").write_text(json.dumps(bounds, sort_keys=True) + "\n")
    with (root / "rows.jsonl").open("x") as target:
        for i, (block, mode, sweep, half, arm) in enumerate(order(panel.arms)):
            flags = study.settings(db, arm, sweep)
            with demo.session(mode, release / demo.FILES[mode], flags) as worker:
                counts = Counter()
                for repeat, ref in schedule(refs, block):
                    name = ref["name"]
                    row, body = worker.ask(texts[name])
                    if body is not None:
                        row.update(demo.check_body(body, {"n"}, 8, row.get("id_rows")))
                        if row["status"] == "ok" and list(row["typed"]) != ref["target"]:
                            row["status"] = "mismatch"
                    row.update(
                        worker=i,
                        block=block,
                        mode=mode,
                        sweep=sweep,
                        half=half,
                        plan=arm,
                        repeat=repeat,
                        name=name,
                    )
                    print(
                        json.dumps(row, sort_keys=True, separators=(",", ":")),
                        file=target,
                        flush=True,
                    )
                    counts[row["status"]] += 1
            print(i, block, mode, sweep, half, arm, dict(counts), flush=True)
    require(store() == meta["db"], "changed timing base")


def verify(data, diagnostic, panel=study.ORIGINAL):
    trial, before = data["meta"], diagnostic["meta"]
    require((trial["source"], trial["tree"]) == panel.pin, "wrong timing revision")
    require(
        all(
            trial[k] == before[k]
            for k in ("source", "tree", "db", "binaries", "memory_mb", "cache_mb", "timeout_s")
        )
        and trial["reference"] == study.REFERENCE,
        "changed timing protocol",
    )
    refs = before["requests"]
    pilot = "contact-bits" if panel == study.ORIGINAL else "contact-retire"
    eligible = {r["name"] for r in diagnostic["rows"] if r["plan"] == pilot and r["factor_path"]}
    require(
        eligible == {r["name"] for r in refs if study.active(r["name"])}, "changed factor sample"
    )
    rows = iter(data["rows"])
    counts = Counter()
    for i, (block, mode, sweep, half, arm) in enumerate(order(panel.arms)):
        start = 1
        for repeat, ref in schedule(refs, block):
            r = next(rows, None)
            key = (i, block, mode, sweep, half, arm, repeat, ref["name"])
            require(
                r is not None
                and tuple(
                    r[k]
                    for k in ("worker", "block", "mode", "sweep", "half", "plan", "repeat", "name")
                )
                == key,
                "timing schedule changed",
            )
            status = r["status"]
            counts[status] += 1
            require(
                status in ("ok", "memory_limit", "timeout")
                and r["wall_ns"] > 0
                and start <= r["start"] <= start + 1,
                "bad timing outcome",
            )
            start = r["start"]
            if status == "ok":
                require(0 < r[mode + "_ns"] <= r["wall_ns"], "bad request clock")
                require(r["typed"] == ref["target"], "bad timed answer")
            else:
                require("typed" not in r, "failed request supplied a timed answer")
    require(next(rows, None) is None, "extra timing attempt")
    return dict(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("diagnostic", type=Path)
    sub = parser.add_subparsers(dest="action", required=True)
    take = sub.add_parser("capture")
    take.add_argument("release", type=Path)
    take.add_argument("inputs", type=Path)
    take.add_argument("root", type=Path)
    seal = sub.add_parser("pack")
    seal.add_argument("root", type=Path)
    seal.add_argument("archive", type=Path)
    check = sub.add_parser("verify")
    check.add_argument("archive", type=Path)
    args = parser.parse_args()
    diagnostic = json.loads(gzip.decompress(args.diagnostic.read_bytes()))
    study.verify(diagnostic)
    if args.action == "capture":
        collect(args.release.resolve(), args.inputs.resolve(), args.root.resolve(), diagnostic)
    if args.action == "verify":
        data = json.loads(gzip.decompress(args.archive.read_bytes()))
    else:
        data = study.packed(args.root)
    result = verify(data, diagnostic)
    if args.action == "pack":
        with args.archive.open("xb") as f:
            f.write(
                gzip.compress(
                    json.dumps(data, sort_keys=True, separators=(",", ":")).encode(), mtime=0
                )
            )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
