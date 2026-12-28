"""Reconstruct both workloads, replay the reference and prepare a single shared disk store."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import design as d
sys.path.insert(0, str(d.GENERATOR))
import kit
import lineage
import make


def spelling(first, output):
    """Extend the three generator forms by one inverse and two swapped ticket spellings."""
    output.mkdir()
    (output / "q").mkdir()
    work = (first / "work.nt").read_bytes()
    for filename in ("work.nt", "graph.nt"):
        (output / filename).write_bytes(work)
    answers = d.read(first / "answers.json")
    queries = {k: (first / "q" / (k + ".rq")).read_bytes() for k in answers}
    for case in sorted(k[2:] for k in answers if k.startswith("v-")):
        x = f"?slot <urn:tl:x:{case}> ?x . ".encode("ascii")
        y = f"?slot <urn:tl:y:{case}> ?y . ".encode("ascii")
        for old, new in (("t", "u"), ("i", "z")):
            src, dst = old + "-" + case, new + "-" + case
            d.need(queries[src].count(x + y) == 1, "missing ticket pattern")
            queries[dst] = queries[src].replace(x + y, y + x)
            answers[dst] = answers[src]
        for left, right in ("vw", "ti", "uz"):
            src, dst = left + "-" + case, right + "-" + case
            twin, n = re.subn(rb"\?x (<urn:tl:predicate:[0-9]+>\+) \?y",
                              rb"?y ^\1 ?x", queries[src])
            d.need(n == 1, "path rewrite count")
            if left == "v":
                queries[dst] = twin
                answers[dst] = answers[src]
            d.need(queries[dst] == twin and answers[src] == answers[dst], "pair drift")
    with (output / "requests.tsv").open("xb") as requests:
        for key, q in sorted(queries.items()):
            d.need(q.endswith(b"\n") and q.count(b"\n") == 1 and b"\t" not in q
                   and b"SERVICE" not in q, "invalid query")
            (output / "q" / (key + ".rq")).write_bytes(q)
            requests.write(key.encode("ascii") + b"\t" + q)
    (output / "answers.json").write_bytes(json.dumps(answers, sort_keys=True).encode("ascii"))


def generate(work):
    work.mkdir()
    first = work / "first"
    first.mkdir()
    lineage.save(kit.numeric(), first / "data", False)
    make.build(first / "data", first / "inputs")
    (work / "spelling").mkdir()
    spelling(first / "inputs", work / "spelling" / "inputs")
    for study in d.STUDIES:
        folder = work / "orders" / study
        folder.mkdir(parents=True)
        (folder / "sessions").write_bytes(d.session_bytes(study))
        keys = d.check_workload(work, study)
        for b in range(8):
            (folder / f"block-{b}").write_bytes(d.lines(d.order(study, b, keys)))
    verify(work)


def verify(work):
    kit.audit(work / "first")
    for study in d.STUDIES:
        answers = d.check_workload(work, study)
        folder = work / "orders" / study
        d.need((folder / "sessions").read_bytes() == d.session_bytes(study), "session manifest")
        for b in range(8):
            d.need((folder / f"block-{b}").read_bytes() == d.lines(d.order(study, b, answers)),
                   "query manifest")
        print(study, len(answers), "queries", sum(map(len, answers.values())), "typed answers")


def check_oracle(study, answers, directory):
    names = {key + ".json" for key in answers}
    if study == "spelling":
        names.add("status.tsv")
        statuses = ["name\tstatus"] + [key + "\tok" for key in sorted(answers)]
        d.need((directory / "status.tsv").read_bytes() == d.lines(statuses), "ARQ status drift")
    d.need(directory.is_dir() and not directory.is_symlink() and
           {p.name for p in directory.iterdir()} == names, "ARQ inventory mismatch")
    for key, expected in answers.items():
        path = directory / (key + ".json")
        d.need(path.is_file() and not path.is_symlink() and path.stat().st_size <= 1 << 20,
               "invalid result file")
        try:
            make.check(path.read_bytes(), expected)
        except (ValueError, TypeError, KeyError) as e:
            raise ValueError("ARQ binding drift in " + key) from e


def arq_args(study, java, cp, inputs, out, answers):
    cmd = [java, "-Xmx1g", "-Xss8m"]
    if study == "first":
        return [*cmd, "-cp", cp, d.HERE / "ArqAnswers.java", inputs / "work.nt", out,
                *(inputs / "q" / (key + ".rq") for key in sorted(answers))]
    return [*cmd, "-XX:ActiveProcessorCount=1", "-cp", cp, d.HERE / "SpellingCheck.java",
            inputs, out]


def oracle(work, study, java, cp):
    answers = d.check_workload(work, study)
    root = work / "oracle" / study
    root.mkdir(parents=True)
    output = root / "arq"
    cmd = arq_args(study, java, cp, work / study / "inputs", output, answers)
    with (root / "stdout").open("xb") as out, (root / "stderr").open("xb") as err:
        subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=out, stderr=err, check=True, timeout=300)
    lines = (root / "stdout").read_text().splitlines()
    if study == "first":
        d.need(lines[0] == "ready 10478", "ARQ graph size")
        for key, line in zip(sorted(answers), lines[1:], strict=True):
            name, state, ns, length = line.split()
            d.need(key == name and state == "ok" and int(ns) > 0
                   and int(length) == (output / (key + ".json")).stat().st_size, "ARQ status")
    else:
        d.need(len(lines) == 475 and
               "triples=10478 strict=true optimizer=false valueExtensions=false" in lines[0],
               "ARQ spelling mode")
    check_oracle(study, answers, output)
    d.save(root / "success.json", dict(study=study, returned=0, stdout=d.sha(root / "stdout")))
    print(study, len(answers), "reference results verified")


def require_reference(work, study, answers):
    root = work / "oracle" / study
    d.need(d.read(root / "success.json") ==
           dict(study=study, returned=0, stdout=d.sha(root / "stdout")), "missing ARQ success")
    check_oracle(study, answers, root / "arq")


def store(work, folder):
    verify(work)
    hashes = d.binaries(folder)
    d.need(not (work / "store").exists(), "expected a fresh store")
    base = work / "first"
    with (work / "store.log").open("xb") as log:
        subprocess.run([folder / "triplelight", "build-disk", "inputs/work.nt", "store",
                        "--parallel-load=1"], cwd=base, stdin=subprocess.DEVNULL,
                       stdout=log, stderr=subprocess.STDOUT,
                       env={"PATH": os.environ["PATH"], "RAYON_NUM_THREADS": "1"}, check=True)
    (base / "store").rename(work / "store")
    d.check_store(work)
    d.need(d.binaries(folder) == hashes, "binary change during setup")
    d.save(work / "workers.json", hashes)
    print("Matched all six original disk components")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    for command in ("generate", "verify", "oracle", "store"):
        p = sub.add_parser(command)
        p.add_argument("work", type=Path)
        if command == "oracle":
            p.add_argument("study", choices=d.STUDIES)
            p.add_argument("--java", default="java")
            p.add_argument("--classpath", required=True)
        if command == "store":
            p.add_argument("workers", type=Path)
    a = cli.parse_args()
    work = a.work.resolve()
    if a.action == "oracle":
        oracle(work, a.study, a.java, a.classpath)
    elif a.action == "store":
        store(work, a.workers.resolve())
    elif a.action == "generate":
        generate(work)
    else:
        verify(work)


if __name__ == "__main__":
    main()
