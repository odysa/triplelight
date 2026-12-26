#!/usr/bin/env python3
"""Portable, immutable seed evidence. Archive verification never executes embedded code."""
import argparse
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile, ZipInfo

import scorecard as sc
from seed_capture import digest, encode, manifest, require
from seed_check import answer, parse
from seed_probes import graph, probes

HERE = Path(__file__).resolve().parent
SOURCES = ("seed_probes.py", "seed_capture.py", "seed_check.py", "scorecard.py",
           "seed_bundle.py", "test_seeds.py", "test_scorecard.py", "README.md", "scorecard.md")
PREFIX = "seed-scorecard/"


def table(report, cases):
    runs = list(report["runs"])
    changes = list(report["transitions"])
    lines = [["case", "kind", *runs, *changes]]
    for k, probe in cases.items():
        outcomes = [report["runs"][arm]["cases"][k]["verdict"] for arm in runs]
        steps = [report["transitions"][name]["cases"][k] for name in changes]
        lines.append([k, probe.kind, *outcomes, *steps])
    return "".join("\t".join(line) + "\n" for line in lines).encode()


def fixed(cases):
    files = {name: (HERE / name).read_bytes() for name in SOURCES}
    files.update({"inputs/source.nt": graph(), "inputs/inputs.json": encode(manifest(cases))})
    files.update({"inputs/" + key + ".rq": case.query for key, case in cases.items()})
    return files


def contents(record, cases, bodies):
    observations = {}
    for name, arm in record["arms"].items():
        for layout, run in arm["layouts"].items():
            files = {"MANIFEST", "dictionary.unified", "spo", "pos", "pso", "osp"}
            if layout == "source":
                files.add("values")
            require(run["image"].keys() == files and run["wires"].keys() == cases.keys()
                    and all(re.fullmatch("[0-9a-f]{64}", v) for v in run["image"].values()),
                    "invalid image or answer inventory")
            answers = {}
            for key, (state, sha) in run["wires"].items():
                require(state in {"ok", "error", "timeout"}, "invalid status")
                raw = bodies[sha]
                require(digest(raw) == sha, "changed response")
                try:
                    answers[key] = answer(raw, cases[key]) if state == "ok" else None
                except (KeyError, TypeError, ValueError, RecursionError):
                    answers[key] = None
            observations[name + "/" + layout] = answers
    return observations


def archive(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as bundle:
        for name in sorted(files):
            info = ZipInfo(PREFIX + name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, files[name])
    return stream.getvalue()


def verify(raw, expected):
    require(digest(raw) == expected, "archive pin mismatch")
    with ZipFile(BytesIO(raw)) as bundle:
        files = {k.removeprefix(PREFIX): bundle.read(k) for k in bundle.namelist()}
    require(archive(files) == raw, "changed ZIP structure")
    cases = probes()
    for name, data in fixed(cases).items():
        require(files.pop(name) == data, "input or program drift")
    receipt = files.pop("receipt.json")
    record = parse(receipt)
    sc.validate(record)
    previous = files.pop("initial/receipt.json")
    prior_report = files.pop("initial/report.json")
    require(digest(prior_report) == sc.PARENT and parse(prior_report)["receipt"] == digest(previous),
            "parent pin mismatch")
    prior = parse(previous)
    require(prior["arms"].keys() == {"V8", "V9"} and prior["inputs"] == record["inputs"]
            and all(prior["arms"][k] == record["arms"][k] for k in prior["arms"]),
            "inherited arm changed")
    wires = {s for a in record["arms"].values() for r in a["layouts"].values()
             for _, s in r["wires"].values()}
    bodies = {s: files.pop("responses/" + s) for s in wires}
    outputs = contents(record, cases, bodies)
    calculated = sc.pinned_score(cases, outputs, receipt)
    require(files.pop("report.json") == encode(calculated)
            and files.pop("scorecard.tsv") == table(calculated, cases), "classification drift")
    require(not files, "unexpected archive members")
    return calculated


def pack(root, initial, report_pin):
    cases = probes()
    sc.checker.check(initial, sc.PARENT, cases)
    report = sc.check(root, report_pin, cases)
    files = fixed(cases)
    for key in ("receipt.json", "report.json"):
        files[key] = (root / key).read_bytes()
        files["initial/" + key] = (initial / key).read_bytes()
    require(digest(files["report.json"]) == report_pin, "report changed during read")
    for name, arm in parse(files["receipt.json"])["arms"].items():
        for layout, run in arm["layouts"].items():
            for key, (_, sha) in run["wires"].items():
                body = (root / "runs" / name / layout / (key + ".json")).read_bytes()
                require(digest(body) == sha, "changed capture")
                files["responses/" + sha] = body
    files["scorecard.tsv"] = table(report, cases)
    raw = archive(files)
    require(verify(raw, digest(raw)) == report, "not reproducible")
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pack", nargs=3, metavar=("ROOT", "INITIAL", "REPORT_SHA256"))
    mode.add_argument("--check", metavar="ARCHIVE_SHA256")
    args = parser.parse_args()
    if args.pack:
        root, initial, pin = args.pack
        raw = pack(Path(root), Path(initial), pin)
        with args.archive.open("xb") as stream:
            stream.write(raw)
    else:
        raw = args.archive.read_bytes()
        verify(raw, args.check)
    print("archive_sha256", digest(raw))


if __name__ == "__main__":
    main()
