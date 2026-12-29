"""Issue fixed SELECTs with the pinned strict Jena harness."""
import hashlib
import json
import re

import argparse
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "jena"))
from verify import FLAGS, HERE, check, digest, file_hash, inventory, runtime, source, wire
FLAGS = [s if s != "-Xmx512m" else "-Xmx768m" for s in FLAGS] + ["-Xss96m"]

PINS = {
    "fan/graph.nt": "c3238427fceb835153f17baf132420d1dcece8a045b4716f00c979bd5f1f61c3",
    "fan/cases.json": "b3d464432636cde524e975d1b5365ad0a148a257e2d529bdc4f4e38d3b7cb3cb",
    "ordinary/graph.nt": "880944bbf75b1023204e906a214a1e7eeeb8bb4281315a1a035973e228cf8732",
    "ordinary/cases.json": "d65e70786cace0c5879069ad01e20e965fa498cf72ee57eabe0a2491964e8d06",
    "stress/graph.nt": "0026f0d846aef9b3e4da0e85016b8264579d85c444f4b2aeaeb226ecd502e847",
    "stress/cases.json": "fc0a3ac7346dda9e102babdf08958ee7e9401e779a5ef59204a35830c20c0250",
    "nested/graph.nt": "30bd057a16e4d2de59fa78392ffb1fa4b18887e8aa1e68196713c5cd31b504bc",
    "nested/cases.json": "aa88e1735a3c10c4f491527c8330dc7d9c4ff0b9e77379b304368829bd84859d"
}
KEYS = {"fan": "u", "nested": "ab"}


def translate(body, profile, inverse=False):
    for key in KEYS[profile]:
        a, b = f"<urn:{key}:".encode(), f"<https://example.org/arm/{key}/".encode()
        if inverse:
            a, b = b, a
        if b in body:
            raise ValueError("namespace collision")
        body = body.replace(a, b)
    return body


def inputs(folder, profile, mode):
    def read(name):
        value = (folder / name).read_bytes()
        if hashlib.sha256(value).hexdigest() != PINS[profile + "/" + name]:
            raise ValueError(name)
        if mode == "mapped":
            mapped = translate(value, profile)
            if translate(mapped, profile, True) != value or b"<urn:" in mapped:
                raise ValueError("namespace inversion")
            return mapped
        if mode != "direct":
            raise ValueError("unknown mode")
        return value

    graph, cases = read("graph.nt"), json.loads(read("cases.json"))
    if not all(re.fullmatch("[a-z0-9_]+", k) for k in cases):
        raise ValueError("unsafe query name")
    plan = dict(profile=profile, mode=mode, graph=hashlib.sha256(graph).hexdigest(),
                triples=graph.count(b"\n"),
                queries={k: hashlib.sha256(v["query"].encode()).hexdigest() for k, v in cases.items()})
    return plan, graph, cases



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
    plan, graph, cases = inputs(args.plan, args.profile, args.mode)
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
            str(dest/"UnionJena.java"), str(data), str(receipts/"bodies"), "strict"]
    env = dict(PATH="/bin:/usr/bin", TMPDIR=str(tmp), HOME=str(tmp), LC_ALL="C", TZ="UTC")
    with (receipts/"ledger.tsv").open("xb") as stdout, (receipts/"java.stderr").open("xb") as stderr:
        try:
            process = subprocess.run(argv, env=env, cwd=dest, stdin=subprocess.DEVNULL,
                                     stdout=stdout, stderr=stderr, timeout=120+90*len(cases))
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
    print(args.profile, args.mode, code, digest(wire(context)), flush=True)
    return int(code != 0)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=("direct", "mapped"), required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--profile", choices=("fan", "ordinary", "stress", "nested"), required=True)
    parser.add_argument("--jdk-home", type=Path, required=True)
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--allow-other-jdk21", action="store_true")
    return run(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
