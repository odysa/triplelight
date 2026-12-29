"""Offline replay of the repaired CLI matrix with its independent finite oracle."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
CLI = "5cd3f080e86b4b2a7cf649a374a593b26fbf33a63d15bcd809cd570c86e572dd"
NQ = "95e676c2f4b22fb012514d90824de8760ad400d015125ab756a3e1becaeb8ed8"
PATCH = "f8eb84146758dc3b487f2df3ef39eb05a34c43aa183c568cb080eed9164c795f"


def verify_files(folder, manifest):
    for line in manifest.read_text().splitlines():
        digest, path = line.split("  ", 1)
        if hashlib.sha256((folder / path).read_bytes()).hexdigest() != digest:
            raise ValueError(f"file differs: {path}")


def check_receipt(hashes, count, expected):
    import suite
    raw = "".join(f"{digest}  {name}\n" for name, digest in sorted(hashes.items()))
    if len(hashes) != count or suite.sha(raw.encode("ascii")) != expected:
        raise ValueError(f"receipt mismatch: {expected}")


def modes():
    settings = {"unset": {}}
    for seed in ("ids", "postings", "ordered"):
        flags = {"TL_IRI_IN": seed}
        settings[seed] = flags
        settings[seed + "-checked"] = dict(flags, TL_MERGE_STEP="checked")
        settings[seed + "-gather"] = dict(flags, TL_SUBJECT_ACCESS="gather")
    for option in ("span", "decode"):
        settings["ids-" + option] = dict(settings["ids"], TL_SUBJECT_ACCESS=option)
    for fence in ("absent", "fence"):
        for step in ("absent", "linear", "gallop", "checked"):
            if fence == "absent" and step in ("absent", "checked"):
                continue
            flags = dict(settings["ids"])
            if step != "absent":
                flags["TL_MERGE_STEP"] = step
            if fence == "fence":
                flags["TL_MERGE_SIP"] = fence
            settings[fence + "-" + step] = flags
    return settings


def rebuild(out):
    import audit
    import packet
    import receipts
    import suite
    import tests
    from packet import require
    receipts.input_receipt()
    tests.ROOT = out
    tests.PATH = out / "fixture"
    cases, summary = suite.fixture(tests.PATH, True)
    require(summary["sums_sha256"] == tests.SEAL and len(cases) == 37, "fixture")
    log = io.StringIO()
    run = unittest.TextTestRunner(stream=log).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(tests.Qualification))
    require(run.wasSuccessful() and run.testsRun == 6, log.getvalue())
    pool = json.loads((packet.DATA / "answers.json").read_bytes(), object_pairs_hook=suite.unique)
    pool["-"] = None
    sections = packet.sections(packet.DATA / "plans.txt")
    extra = packet.sections(ROOT / "extensions.txt")
    require(sections.keys().isdisjoint(extra), "shadowed plan")
    sections.update(extra)
    driver = ((packet.DRIVERS / "cli.py").read_bytes().split(b"if __name__")[0]
              + (ROOT / "schedule.txt").read_bytes() + b"\n")
    receipts.write(out / "drivers/cli.py", driver)
    hashes = {"run.py": suite.sha(driver)}
    records, grades = {}, {}
    used = set()
    rows = packet.table(ROOT / "calls.tsv",
                        "mode case rc answer tree trace us query_stderr_sha256 plan_stderr_sha256")
    for mode, flags in sorted(modes().items()):
        prefix = mode + "/"
        logged = []
        for case in sorted(cases):
            row = next(rows)
            require((row["mode"], row["case"]) == (mode, case), row)
            failed = case == "in_graph"
            rc = int(row["rc"])
            data = packet.response("cli", mode, pool[row["answer"]])
            plan = packet.explain(sections, row["tree"], row["trace"], row["us"])
            require(rc == int(failed) and bool(data) == bool(plan) == (not failed), row)
            used.update((row["trace"], row["tree"]))
            obj = dict(binary="triplelight", case=case, options=flags)
            for kind, path, payload in (("query", "answer/" + case + ".json", data),
                                        ("plan", case + ".plan", plan)):
                receipts.write(out / "cli" / mode / path, payload)
                hashes[prefix + path] = suite.sha(payload)
                suffix = ".query.err" if kind == "query" else ".explain.err"
                hashes[prefix + case + suffix] = row[kind + "_stderr_sha256"]
                obj[kind] = [rc, suite.sha(payload), len(payload)]
            logged.append(receipts.line(obj))
            records[mode, case] = plan
        hashes[prefix + "results.jsonl"] = suite.sha(b"".join(logged))
        folder = out / "cli" / mode / "answer"
        grades[mode] = grade = suite.grade(cases, folder)
        require(grade["exact"] == 36 and grade["cases"]["in_graph"]["status"] == "invalid", mode)
        hashes.update(receipts.grade_hashes(folder, prefix, cases, summary))
    require(next(rows, None) is None and extra.keys() <= used, "extra receipt")
    check_receipt(hashes, 2791, CLI)
    dataset(out, cases, pool)
    return audit.check(cases, records, modes(), tests.read_graph(), grades)


def dataset(out, cases, pool):
    from packet import DATASET, DRIVERS, dataset_target, require, response, table
    from receipts import write
    import suite
    graph = (out / "fixture/graph.nt").read_bytes()
    named = "".join("".join(f"<{suite.NS}{x}> " for x in ("answer", "small", obj, "A"))
                    + ".\n" for obj in "BAAQ").encode("ascii")
    driver = (DRIVERS / "dataset.py").read_bytes() + b"\n"
    write(out / "drivers/dataset.py", driver)
    hashes = {"dataset.py": suite.sha(driver), "default.nq": suite.sha(graph),
              "populated.nq": suite.sha(graph + named)}
    ledger = []
    rows = table(ROOT / "dataset.tsv", "graph mode rc answer stderr_sha256")
    for name in ("default", "populated"):
        for mode in DATASET:
            row = next(rows)
            require((row["graph"], row["mode"], row["rc"]) == (name, mode, "0"), row)
            doc = pool[row["answer"]]
            require(suite.compare(dataset_target(cases, name), doc)["status"] == "exact", row)
            stem = name + "-" + mode
            raw = response(name, mode, doc)
            write(out / "dataset" / (stem + ".json"), raw)
            hashes[stem + ".json"] = suite.sha(raw)
            hashes[stem + ".err"] = row["stderr_sha256"]
            ledger.append(f"{stem} 0 True\n")
    require(next(rows, None) is None, "extra N-Quads call")
    hashes["dataset.out"] = suite.sha("".join(ledger).encode("ascii"))
    check_receipt(hashes, 24, NQ)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sibling", type=Path, default=ROOT.parent / "iri-semantics-01")
    parser.add_argument("--patch", type=Path, help="check the published second.diff")
    parser.add_argument("--extract", type=Path, help="new output directory")
    args = parser.parse_args()
    verify_files(ROOT, ROOT / "SHA256SUMS")
    sibling = args.sibling.resolve()
    verify_files(sibling, ROOT / "sibling.sha256")
    if args.patch and hashlib.sha256(args.patch.read_bytes()).hexdigest() != PATCH:
        raise ValueError("second.diff mismatch")
    sys.path[:0] = [str(ROOT), str(sibling)]
    if args.extract:
        dest = args.extract.resolve()
        if any(dest.is_relative_to(path) for path in (ROOT, sibling)):
            raise ValueError("extract outside both evidence folders")
        dest.mkdir()
        tables = rebuild(dest)
    else:
        with tempfile.TemporaryDirectory(prefix="iri-verified-") as temp:
            tables = rebuild(Path(temp))
    for name, text in tables.items():
        if text.encode("ascii") != (ROOT / name).read_bytes():
            raise ValueError(f"report differs: {name}")
    print("Disk SELECT 648/666 exact. EXPLAIN 648/666 successful. "
          "18 GRAPH failures retained for each. N-Quads 10/10 exact.")


if __name__ == "__main__":
    main()
