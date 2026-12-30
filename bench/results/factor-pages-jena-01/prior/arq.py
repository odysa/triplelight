"""Run a single pinned local Apache Jena comparison. Does not fetch any dependency."""
import argparse
from pathlib import Path
import os
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proof import HERE, digest, need, prepare
from verify import verify_seal


def run(jdk, repo, work, allow_jdk):
    verify_seal()
    paths, actual = [], []
    for i,line in enumerate((HERE/"jars.sha256").read_text().splitlines()):
        pin, name = line.split("  ")
        path = (jdk if i < 2 else repo).resolve()/name
        got = digest(path.read_bytes())
        need(got == pin or (i < 2 and allow_jdk), name)
        need(os.pathsep not in str(path), "classpath separator")
        actual.append(f"{got}  {name}")
        paths.append(str(path))
    need(len(paths) == 41, "runtime inventory")
    work = work.resolve()
    work.mkdir(mode=0o700)
    (work/"runtime.sha256").write_text("\n".join(actual)+"\n")
    pages, inputs, expected = prepare()
    for name, data in inputs.items():
        (work/name).write_bytes(data)
    env = {"PATH":str(jdk.resolve()/"bin"), "TMPDIR":str(work), "HOME":str(work), "LC_ALL":"C"}
    flags = ["-XX:ActiveProcessorCount=1","-XX:-UsePerfData","-XX:+UseSerialGC","-Xmx192m",
             "-Dfile.encoding=UTF-8","-Djava.io.tmpdir="+str(work),"-Duser.home="+str(work)]
    cp = os.pathsep.join(paths[2:])
    for name, args in [
        ("compile", [paths[1], *("-J"+f for f in flags), "-proc:none", "-encoding", "UTF-8",
                     "-cp", cp, "-d", str(work), str(HERE/"JenaPages.java")]),
        ("jena", [paths[0], *flags, "-cp", str(work)+os.pathsep+cp, "JenaPages", str(work)]),
    ]:
        proc = subprocess.run(args, cwd=work, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=180)
        (work/(name+".out")).write_bytes(proc.stdout)
        (work/(name+".err")).write_bytes(proc.stderr)
        need(proc.returncode == 0, name+" failed, see "+name+".err")
    need(proc.stderr == b"" or digest(proc.stderr) == "2c58b87a0350a39bb1c3b5f4891defeeb9a785e84aa11a466dc9ddb21253bf58", "unexpected JVM diagnostic")
    need(proc.stdout == expected, "independent Jena replay disagrees with finite stream")
    need(proc.stdout == (HERE/"jena.tsv").read_bytes(), "Jena receipt drift")
    # Same lexical text, different RDF kind. Require the actual Java comparison
    # to reject it at the first cell, independently of Python fingerprint checks.
    bad = work / "wrong-kind"
    bad.mkdir()
    for name in ("witness.nt", "schedule.tsv", "0-0.srj"):
        (bad / name).write_bytes(inputs[name].replace(b'"type":"uri"', b'"type":"literal"', 1))
    mutant = subprocess.run(args[:-1]+[str(bad)], cwd=work, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=180)
    (bad / "jena.out").write_bytes(mutant.stdout)
    (bad / "jena.err").write_bytes(mutant.stderr)
    need(mutant.returncode != 0 and b"IllegalArgumentException: RDF term mismatch" in mutant.stderr,
         "changed term kind escaped Jena verification")
    print(f"Jena ARQ checked {2*len(pages)} physical slices on 1,531 witness edges")


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repository", type=Path, default=Path.home()/".m2/repository")
    p.add_argument("--jdk", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--allow-other-jdk21", action="store_true")
    args=p.parse_args()
    run(args.jdk, args.repository, args.out, args.allow_other_jdk21)
