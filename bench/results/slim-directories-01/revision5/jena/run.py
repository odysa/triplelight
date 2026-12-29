#!/usr/bin/env python3
"""Validate the frozen inputs, run one JVM for both graphs, retain all outputs."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import grade

SOURCE = ("runtime.sha256", "pins.json", "panel.py", "run.py", "grade.py", "SlimJena.java")


def file_hash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def resolve_tools(home, repository, allow_other_jdk):
    names = []
    binaries = {}
    for i, (digest, name) in enumerate(grade.runtime()):
        path = (home if i < 2 else repository) / name
        grade.require(path.is_file() and os.pathsep not in str(path), f"invalid runtime file {name}")
        actual = file_hash(path)
        if i < 2:
            grade.require(os.access(path, os.X_OK), f"not executable {name}")
            binaries[name] = actual
        grade.require(actual == digest or (i < 2 and allow_other_jdk), f"wrong runtime digest {name}")
        names.append(str(path))
    same = binaries == {name: sha for sha, name in grade.runtime()[:2]}
    return names, binaries, same


def capture(directory):
    """Check graph bytes and published manifests, then freeze every non-graph input."""
    pins = grade.parse(grade.checked(HERE / "pins.json", grade.PINS_SHA))
    docs = {}
    for scale in grade.SIZES:
        root = directory / scale
        grade.require(root.is_dir() and not root.is_symlink(), f"bad {scale} folder")
        paths = {p.name for p in root.iterdir()}
        grade.require(paths == {"queries", "expected", "geometry.json", "graph.nt", "SHA256SUMS"},
                      "unexpected input layout")
        grade.require(not any(p.is_symlink() for p in root.iterdir()), "input links forbidden")
        pin = pins[scale]
        graph = root / "graph.nt"
        grade.require(graph.is_file() and graph.stat().st_size == pin["graph_nt_bytes"]
                      and file_hash(graph) == pin["graph_nt_sha256"], f"wrong {scale} graph")
        grade.checked(root / "SHA256SUMS", pin["manifest_sha256"])
        files = [root / "geometry.json", *(root / "queries").iterdir(), *(root / "expected").iterdir()]
        grade.require(len(files) == 33, "wrong input file count")
        docs[scale] = {}
        for p in files:
            grade.require(p.is_file() and not p.is_symlink() and p.stat().st_size < 65_536,
                          "unexpected input file")
            docs[scale][str(p.relative_to(root))] = p.read_bytes().decode("utf-8")
    grade.fixtures(docs)
    return grade.encode(docs)


def launch(args):
    out = args.output.resolve()
    out.mkdir(mode=0o700)
    archive = out / "source"
    temp = out / "tmp"
    receipts = out / "receipts"
    for directory in (archive, temp, receipts):
        directory.mkdir()
    for name in SOURCE:
        (archive / name).write_bytes((HERE / name).read_bytes())
    grade.checked(HERE / "panel.py", grade.GENERATOR_SHA)
    inputs = capture(args.data)
    (receipts / "inputs.json").write_bytes(inputs)
    tools = (args.jdk_home.resolve(), args.repository.resolve(), args.allow_other_jdk21)
    programs, binaries, same = resolve_tools(*tools)
    command = [programs[0], *grade.FLAGS, f"-Djava.io.tmpdir={temp}", f"-Duser.home={temp}",
               "--class-path", os.pathsep.join(programs[2:]), "--source", "21",
               str(archive / "SlimJena.java"), str(args.data.resolve())]
    env = dict(HOME=str(temp), TMPDIR=str(temp), PATH=os.defpath, LC_ALL="C", TZ="UTC")
    observations = receipts / "observations.jsonl"
    stderr = out / "java.stderr"
    with observations.open("xb") as stream, stderr.open("xb") as err:
        proc = subprocess.run(command, env=env, stdin=subprocess.DEVNULL, cwd=out,
                              stdout=stream, stderr=err, check=False)
    (out / "java.rc").write_text(f"{proc.returncode}\n")
    context = dict(exit_code=proc.returncode, flags=grade.FLAGS, binaries=binaries, same_jdk=same,
                   jar_count=len(programs)-2, runtime_sha256=file_hash(archive / "runtime.sha256"),
                   generator_sha256=file_hash(archive / "panel.py"),
                   source_sha256=file_hash(archive / "SlimJena.java"),
                   grader_sha256=file_hash(archive / "grade.py"), runner_sha256=file_hash(archive / "run.py"),
                   inputs_sha256=grade.sha(inputs), observations_sha256=file_hash(observations),
                   stderr_sha256=file_hash(stderr), checked_after_run=False)
    try:
        grade.require(resolve_tools(*tools) == (programs, binaries, same), "runtime changed")
        grade.require(inputs == capture(args.data), "input changed")
        for name in SOURCE:
            grade.require(file_hash(archive / name) == file_hash(HERE / name), "source changed")
        context["checked_after_run"] = True
    finally:
        (receipts / "context.json").write_bytes(grade.encode(context))
        report = grade.replay(receipts)
        (receipts / "report.json").write_bytes(grade.encode(report))
        sys.stdout.buffer.write(grade.encode(grade.summary(report)))
    return 0 if report["ok"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="parent of generated small and full inputs")
    parser.add_argument("output", type=Path, help="new attempt directory")
    parser.add_argument("--jdk-home", required=True, type=Path)
    parser.add_argument("--repository", required=True, type=Path, help="local Maven repository root")
    parser.add_argument("--allow-other-jdk21", action="store_true",
                        help="allow another JDK 21 build and report its hashes, all jars stay pinned")
    return launch(parser.parse_args())


if __name__ == "__main__":
    sys.exit(main())
