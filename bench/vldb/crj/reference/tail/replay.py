#!/usr/bin/env python3
"""Audit published answers offline or reproduce every isolated computation."""

import argparse
from pathlib import Path
import json
import re
import subprocess

from compile_paths import program
from decode import calculate, outputs, resolve
from project import (
    CONTROLS,
    TARGETS,
    HERE,
    WD,
    anchor_inputs,
    cases,
    file_hash,
    hdt,
    mapping,
    reference,
    require,
    run,
    schedule,
    stamp,
    write,
)

PUBLIC = HERE.parents[3] / "results/wdbench-hdt-tail"
PINS = {
    "projection": "aea52fb6f1a8002157f6243b082566b0666be5d6bfca4f4ced185c143079eb77",
    "registration": "b532ec34fb944fe8141f526c3517a3237729bd7fc813aa2f2dd957c14ebe75fb",
    "answers": "7a6215509cbb3887de9265daed57f51f6e8404694b7792f1efa1f03ee6a5099d",
    "decode": "af6a05dd3d8d2016b08780001707c3575a74bd82ba583d2cf876bd29ad2da630",
}


def receipt(name):
    p = PUBLIC / (name + ".json")
    require(file_hash(p) == PINS[name], "changed " + name)
    return json.loads(p.read_bytes())


def check_answers(answers, info):
    keys = (HERE / "cohort.txt").read_text().splitlines()
    require(
        keys == info["keys"] and len(set(keys)) == len(keys) == 138,
        "supplement changed",
    )
    require(
        tuple(info["held_controls"]) == CONTROLS
        and tuple(info["extra_targets"]) == TARGETS,
        "challenge labels",
    )
    expected = set(keys + list(CONTROLS) + list(TARGETS))
    require(
        len(expected) == 158 and set(answers) == set(info["query_sha256"]) == expected,
        "case assignment",
    )
    arq = reference("full")
    previous = arq | anchor_inputs()[0]["answers"]
    require(all(k in arq and answers[k] == arq[k] for k in CONTROLS), "ARQ controls")
    require(
        expected.intersection(previous) == set(CONTROLS),
        "supplement overlaps older answers",
    )
    require(len(previous) == 1080, "historical cohort")
    for key in expected - {"c2rpqs/526"}:
        answer = answers[key]
        require(
            type(answer) is list
            and len(answer) == 2
            and type(answer[0]) is int
            and answer[0] >= 0
            and re.fullmatch("[0-9a-f]{64}", answer[1]),
            "malformed typed result",
        )
    extra = answers["c2rpqs/526"]
    require(
        set(extra) == {"blank_nodes", "blank_cells", "rows", "normalized_bag_sha256"}
        and extra["blank_nodes"] == extra["blank_cells"] == 1
        and extra["rows"] == 1193507
        and re.fullmatch("[0-9a-f]{64}", extra["normalized_bag_sha256"]),
        "blank challenge",
    )
    require(sum(answers[k][0] for k in keys) == 656254, "row total")
    return {k: answers[k] for k in keys}


def audit():
    info = receipt("registration")
    require(
        info["expected_triples"] == hdt.TRIPLES
        and info["expected_subjects"] == hdt.SUBJECTS,
        "graph dimensions",
    )
    checked = info.copy()
    mapping(WD / "variant.json", checked)
    require(checked == info, "derived graph view changed")
    projection = receipt("projection")
    require(
        projection["registration.json"] == stamp(PUBLIC / "registration.json"),
        "registration link",
    )
    require(
        sum(v["bytes"] for k, v in projection.items() if k.endswith(".pairs"))
        == 244669107 * 8,
        "incomplete projection",
    )
    require(receipt("decode")["keys.bin"]["bytes"] == 1853717 * 4, "term coverage")
    return check_answers(receipt("answers"), info)


def check_slice(root):
    seen = json.loads((root / "registration.json").read_bytes())
    pinned = receipt("registration")
    for key in (
        "query_sha256",
        "source_commit",
        "source_sha256",
        "keys",
        "extra_targets",
        "held_controls",
        "hdt_sha256",
        "mapping_sha256",
        "graph_variant",
        "index_sha256",
        "sources",
    ):
        require(seen[key] == pinned[key], "different " + key)
    table = receipt("projection")
    for name, stats in table.items():
        if name != "registration.json":
            require(stamp(root / name) == stats, "projection mismatch " + name)


def reproduce(args):
    # From the raw store through results. New output roots only. Every process
    # leaves its own stderr and partial files on failure.
    dest = args.output
    dest.mkdir()
    args.slice = args.output = dest / "slice"
    run(args)
    check_slice(args.slice)
    chosen, _ = schedule(cases(args.source, "full"), receipt("registration")["keys"])
    # The three groups share the table cache but have disjoint public roles.
    order = chosen[-2:] + chosen[-20:-2] + chosen[:-20]
    require(
        [c.key for c in order]
        == list(TARGETS) + list(CONTROLS) + receipt("registration")["keys"],
        "plan order",
    )
    private = dest / "input.plan"
    private.write_text("\n".join(program(args.slice, order)) + "\n")
    require(
        file_hash(private)
        == "bbd7eae944d17dfcbc829404a1e084051bed113381a50d0c331751c252bdcc1f",
        "changed logical program",
    )
    rust = [
        "rustc",
        "+1.100.0",
        "--edition",
        "2024",
        "-D",
        "warnings",
        "-O",
        HERE / "solve.rs",
        "-o",
        dest / "solve",
    ]
    subprocess.run(rust, check=True, timeout=args.timeout)
    log = dest / "solved.log"
    with log.open("x") as out, (dest / "solver.log").open("x") as err:
        subprocess.run(
            [dest / "solve", args.slice, private, dest / "rows"],
            check=True,
            stdout=out,
            stderr=err,
            timeout=args.timeout,
        )
    solved = outputs([(log, dest / "rows")])
    require(list(solved) == [q.key for q in order], "incomplete solver output")
    args.output = dest / "dictionary"
    resolve(args, solved)
    require(
        json.loads((args.output / "decode.json").read_bytes()) == receipt("decode"),
        "dictionary mismatch",
    )
    all_answers = calculate(
        solved, args.output, {q.key: sorted(q.variables) for q in order}
    )
    require(
        all_answers == receipt("answers")
        and file_hash(args.output / "answers.json") == PINS["answers"],
        "answer mismatch",
    )
    write(
        dest / "verified.json",
        dict(
            answers=PINS["answers"],
            private_plan=file_hash(private),
            compiler=subprocess.check_output(
                ["rustc", "+1.100.0", "--version"], text=True
            ).strip(),
            source={
                p.name: file_hash(p)
                for p in HERE.iterdir()
                if p.suffix in {".rs", ".java", ".py"}
            },
        ),
    )
    print("verified", PINS["answers"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("audit")
    live = sub.add_parser("replay")
    hdt.add_arguments(live)
    for k in ("index", "source"):
        live.add_argument("--" + k, type=Path, required=True)
    live.add_argument("--timeout", type=int, default=3600)
    args = p.parse_args()
    print("supplementary typed bags", len(audit()))
    if args.command == "replay":
        hdt.validate(live, args)
        require(
            args.fixture_triples is None and args.timeout > 0,
            "private pinned dataset required",
        )
        reproduce(args)
