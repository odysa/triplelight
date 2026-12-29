"""Run one offline, pinned ARQ profile in a fresh private folder and preserve all outputs."""

import argparse
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import FLAGS, HERE, MODES, check, digest, file_hash, inputs, inventory, review, runtime, source, wire


def tools(args):
    files, binaries = [], {}
    for i, (pin, name) in enumerate(runtime()):
        path = (args.jdk_home if i < 2 else args.repository).resolve()/name
        check(os.pathsep not in str(path) and path.is_file(), "missing " + name)
        actual = file_hash(path)
        check(actual == pin or (i < 2 and args.allow_other_jdk21), "changed " + name)
        if i < 2:
            check(os.access(path, os.X_OK), "not executable")
            binaries[name] = actual
        files.append(str(path))
    same = binaries == {name: pin for pin, name in runtime()[:2]}
    return files, dict(flags=FLAGS, jars=len(files)-2, jdk=binaries, same_jdk=same)


def save(path, data):
    with path.open("xb") as out:
        out.write(data)


def run(args):
    dest = args.output.resolve()
    dest.mkdir(mode=0o700)
    sources = source()
    plan, graph, cases, _, _ = inputs(args.pressure, args.scale, args.mode)
    binaries, system = tools(args)
    tmp, data, receipts = [dest/name for name in ("tmp", "input", "receipts")]
    for folder in (tmp, data, receipts, data/"queries"):
        folder.mkdir()
    save(data/"graph.nt", graph)
    for key, case in cases.items():
        save(data/"queries"/(key+".rq"), case["query"].encode())
    save(dest/"UnionJena.java", (HERE/"UnionJena.java").read_bytes())
    save(dest/"before.json", wire(dict(inputs=plan, sources=sources, runtime=system)))
    argv = [binaries[0], *FLAGS, "-Djava.io.tmpdir="+str(tmp), "-Duser.home="+str(tmp),
            "--class-path", os.pathsep.join(binaries[2:]), "--source", "21",
            str(dest/"UnionJena.java"), str(data), str(receipts/"bodies"), args.mode]
    env = dict(PATH="/bin:/usr/bin", TMPDIR=str(tmp), HOME=str(tmp), LC_ALL="C", TZ="UTC")
    with (receipts/"ledger.tsv").open("xb") as stdout, (receipts/"java.stderr").open("xb") as stderr:
        try:
            process = subprocess.run(argv, env=env, cwd=dest, stdin=subprocess.DEVNULL,
                                     stdout=stdout, stderr=stderr, timeout=600)
            code = process.returncode
        except subprocess.TimeoutExpired:
            code = "watchdog"
    save(dest/"exit.json", wire(dict(exit=code)))
    check(tools(args) == (binaries, system) and source() == sources, "runtime or source drift")
    check(file_hash(dest/"UnionJena.java") == sources["UnionJena.java"]
          and file_hash(data/"graph.nt") == digest(graph), "Java or graph drift")
    check({f.stem: file_hash(f) for f in (data/"queries").iterdir()} == plan["queries"], "query drift")
    context = dict(inputs=plan, sources=sources, runtime=system,
                   receipts=inventory(receipts), exit=code, verified_after=True)
    save(receipts/"context.json", wire(context))
    report = review(receipts, args.pressure, args.scale, args.mode)
    save(dest/"report.json", wire(report))
    sys.stdout.buffer.write(wire(report["summary"]))
    return int(bool(report["summary"]["failures"]))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=MODES, default="strict")
    parser.add_argument("--scale", type=int, default=1)
    parser.add_argument("--pressure", type=int, default=0)
    parser.add_argument("--jdk-home", type=Path, required=True)
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--allow-other-jdk21", action="store_true")
    return run(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
