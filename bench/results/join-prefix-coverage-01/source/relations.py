"""Optional single HDT scan using a local JDK and pinned local hdt-java JARs."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import raw


def tables(jdk, lib, out, hdt=None, variant=None):
    out = out.resolve()
    jdk = jdk.resolve(strict=True)
    jars = []
    for name, sha in raw.PINS["jars"].items():
        jar = (lib / name).resolve(strict=True)
        raw.require(raw.digest(jar) == sha, "wrong JAR " + name)
        jars.append(jar)
    if hdt is None:
        spec = ["--tiny", 1, 3, 3, 3, 6]
    else:
        graph = raw.source(hdt, variant)
        dom = graph["domains"]
        spec = [hdt.resolve(strict=True), dom["shared"], dom["subjects"], dom["objects"],
                dom["predicates"], graph["expected_triples"]]
    out.mkdir()
    classes = out / "classes"
    classes.mkdir()
    entries = [classes, *jars]
    raw.require(all(os.pathsep not in str(p) for p in entries), "classpath separator")
    cp = os.pathsep.join(map(str, entries))
    env = dict(HOME=str(out), TMPDIR=str(out), LANG="C", LC_ALL="C")
    flags = ["-XX:ActiveProcessorCount=1", "-XX:-UsePerfData", "-XX:+UseSerialGC",
             f"-Djava.io.tmpdir={out}", "-Xmx1g"]
    subprocess.run([jdk / "bin/javac", *("-J" + x for x in flags), "-proc:none", "-cp", cp,
                    "-d", classes, HERE / "HdtTables.java"], cwd=out, env=env, check=True)
    subprocess.run([jdk / "bin/java", *flags, "-cp", cp, "HdtTables", out, *map(str, spec)],
                   cwd=out, env=env, check=True)
    if hdt is not None:
        for prop in (106, 279):
            for _ in raw.pairs(out, prop, raw.PINS):
                pass
        return raw.PINS["tables"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    for key in ("jdk", "lib", "hdt", "variant"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(tables(**vars(args)), sort_keys=True))
