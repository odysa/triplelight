"""Optional offline Jena reproduction from raw, uncompressed N-Triples."""

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify as v


def runtime(jdk, maven):
    files = []
    for line in (v.ROOT / "runtime.sha256").read_text().splitlines():
        digest, name = line.split("  ")
        path = (jdk if name.startswith("bin/") else maven) / name
        with path.open("rb") as source:
            v.require(hashlib.file_digest(source, "sha256").hexdigest() == digest, name)
        files.append(str(path))
    java, _, *jars = files
    v.require(len(jars) == 39 and all(":" not in p for p in jars), "classpath")
    return java, ":".join(jars)


def launch(java, classpath, output):
    tmp = output / "tmp"
    env = dict(
        PATH="/bin:/usr/bin", TMPDIR=str(tmp), HOME=str(tmp), LC_ALL="C", TZ="UTC"
    )
    args = [
        java,
        "-XX:ActiveProcessorCount=1",
        "-XX:+UseSerialGC",
        "-Xms128m",
        "-Xmx5g",
        "-XX:-UsePerfData",
        "-Dfile.encoding=UTF-8",
        "-Duser.timezone=UTC",
        f"-Djava.io.tmpdir={tmp}",
        f"-Duser.home={tmp}",
        "--class-path",
        classpath,
        "--source",
        "21",
        str(v.ROOT / "Supplier.java"),
        str(v.ROOT / "queries"),
        str(output / "answers"),
    ]
    return args, env


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    parser.add_argument("--maven", type=Path, required=True)
    parser.add_argument("--nt", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    v.inventory()
    queries, reference = v.reference()
    output = args.output.resolve()
    v.require(not output.is_relative_to(v.ROOT), "keep rerun outside the packet")
    v.require(
        args.nt.is_file() and args.nt.stat().st_size == 13974446481,
        "N-Triples file size",
    )
    java, cp = runtime(args.jdk.resolve(), args.maven.resolve())
    command, env = launch(java, cp, output)
    output.mkdir(mode=0o700)
    (output / "tmp").mkdir(mode=0o700)
    with (
        args.nt.open("rb") as source,
        (output / "ledger.tsv").open("xb") as ledger,
        (output / "java.stderr").open("xb") as errors,
    ):
        status = "launch-error"
        try:
            proc = subprocess.run(
                command,
                stdin=source,
                stdout=ledger,
                stderr=errors,
                timeout=2350,
                env=env,
                cwd=output,
            )
            status = str(proc.returncode)
        except subprocess.TimeoutExpired:
            status = "timeout"
            raise
        finally:
            (output / "exit.tsv").write_text(f"java\t{status}\n")
    proc.check_returncode()
    directory = output / "answers"
    v.rerun(directory, reference)
    raw = {case: (directory / (case + ".srj")).read_bytes() for case in v.CASES}
    v.require(
        (output / "ledger.tsv").read_bytes() == v.ledger(queries, raw), "rerun ledger"
    )
    print("Jena projection and all four typed ordered answers verified")


if __name__ == "__main__":
    main()
