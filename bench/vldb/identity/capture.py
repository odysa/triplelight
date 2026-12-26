"""Collect a new local reference with the registered Jena 5.4.0 classpath."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import identity as audit


def file_hash(path):
    result = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            result.update(block)
    return result.hexdigest()


def runtime(spec, home, cp):
    audit.require(os.pathsep == ":", "a POSIX Java installation is required")
    entries = [Path(item).resolve(strict=True) for item in cp.read_text().strip().split(os.pathsep)]
    jars = {path.name: path for path in entries}
    audit.require(len(jars) == len(entries) == len(spec["jars"]), "different classpath")
    # Resolve by basename, then restore the exact captured class-loader order.
    ordered = [jars[name] for name, _ in spec["jars"]]
    actual = [[p.name, file_hash(p)] for p in ordered]
    audit.require(actual == spec["jars"], "dependency checksum mismatch")
    files = ["release", "bin/java", "bin/javac", "lib/modules"]
    files.append("lib/server/libjvm.dylib" if sys.platform == "darwin" else "lib/server/libjvm.so")
    pins = {name: file_hash(home / name) for name in files}
    version = re.search(r'^JAVA_VERSION="([^"]+)"', (home / "release").read_text(), re.M)
    audit.require(version and int(version[1].split(".")[0]) >= 17, "JDK 17 or newer required")
    info = dict(jdk_files=pins, jdk=version[1], jars=actual, java=spec["java"],
                commands=spec["commands"], environment=spec["env"], timeout=spec["timeout"])
    return info, os.pathsep.join(map(str, ordered))


def command(template, home, cp):
    return [token.replace("@JAVA_HOME@", str(home)).replace("@CLASSPATH@", cp) for token in template]


def invoke(folder, label, cmd, spec, enabled):
    status, rc, out, err = "blocked", None, b"", b""
    if enabled:
        try:
            child = subprocess.run(cmd, cwd=folder, env=spec["env"], stdin=subprocess.DEVNULL,
                                   capture_output=True, timeout=spec["timeout"], check=False)
            rc, out, err = child.returncode, child.stdout, child.stderr
            status = "ok" if rc == 0 else "process-error"
        except subprocess.TimeoutExpired as exc:
            status, out, err = "watchdog", exc.stdout or b"", exc.stderr or b""
        except OSError as exc:
            status, err = "launch-error", str(exc).encode()
    audit.write(folder / (label + ".out"), out)
    audit.write(folder / (label + ".err"), err)
    files = {}
    destination = folder / label / "answers"
    if destination.is_dir():
        for path in sorted(destination.iterdir()):
            audit.require(path.is_file() and path.suffix == ".json", "unexpected answer artifact")
            files[path.stem] = audit.read(path).decode("utf-8")
    return dict(name=label, status=status, rc=rc, stdout=out.decode(errors="replace"),
                stderr=err.decode(errors="replace"), answers=files)


def collect(folder, spec, cases, home, cp):
    home = home.resolve(strict=True)
    environment, jars = runtime(spec, home, cp)
    folder.mkdir(mode=0o700)
    audit.write(folder / "environment.json", audit.encode(environment))
    for model, source in audit.helpers().items():
        work = folder / "work" / model
        (work / "classes").mkdir(parents=True)
        audit.write(work / "ArqAnswers.java", source)
        for panel, details in spec["panels"].items():
            graph = audit.read(audit.ROOT / "inputs" / (details["graph"] + ".nt"))
            audit.write(work / panel / "graph.nt", graph)
            for tag in details["tags"]:
                audit.write(work / panel / (tag + ".rq"), cases[tag]["query"].encode())
        enabled = True
        with (folder / (model + ".jsonl")).open("xb") as receipt:
            for label, template in spec["commands"]:
                cmd = command(template, home, jars)
                result = invoke(work, label, cmd, spec, enabled)
                if label == "compile":
                    enabled = result["status"] == "ok"
                receipt.write(audit.encode(result))
                receipt.flush()
                print(model, label, result["status"], flush=True)
    audit.require((environment, jars) == runtime(spec, home, cp), "runtime drift during capture")
    names = ["environment.json", "value.jsonl", "term.jsonl"]
    ledger = audit.encode(dict(inputs=audit.ASSETS, files={k: file_hash(folder / k) for k in names}))
    audit.write(folder / "ledger.json", ledger)
    return audit.digest(ledger)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java-home", required=True, type=Path)
    parser.add_argument("--classpath", required=True, type=Path, help="Maven dependency classpath file")
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    spec, cases = audit.assets()
    pin = collect(args.folder, spec, cases, args.java_home, args.classpath)
    print("ledger_sha256", pin, flush=True)
    result = audit.fresh(args.folder, pin)
    print("same JDK files", result["same_jdk_files"], "changed typed answers", len(result["typed_changes"]))
    if result["failures"] or result["typed_changes"]:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print("Capture rejected", str(exc), file=sys.stderr)
        raise SystemExit(2)
