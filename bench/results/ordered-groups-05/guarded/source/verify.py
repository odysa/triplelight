"""Reproduce the synthetic answers and the exact response commitments without starting an engine."""

import argparse
import csv
import hashlib
import io
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import effects
import generate
import grade
import normalize
import patch
import truth
from fixtures import sha
from truth import require

HERE = Path(__file__).resolve().parent


def file_hash(path):
    require(path.is_file() and not path.is_symlink(), f"not a regular file {path.name}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_manifest(path):
    entries = {}
    for row in path.read_text("ascii").splitlines():
        h, name = row.split("  ", 1)
        require(len(h) == 64 and int(h, 16) >= 0 and name not in entries, "digest")
        require(
            not Path(name).is_absolute() and ".." not in Path(name).parts,
            "relative file",
        )
        entries[name] = h
    return entries


def verify_kit():
    files = read_manifest(HERE / "SHA256SUMS")
    for name, digest in files.items():
        require(file_hash(HERE / name) == digest, f"modified {name}")
    for name in patch.REVISION:
        patch.read(name)
    with (HERE / "history/revision.tsv").open(encoding="ascii", newline="") as stream:
        builds = list(csv.DictReader(stream, delimiter="\t"))
    for item, name, code in zip(builds, (patch.FIRST, patch.MEASURED), ("1", "0"), strict=True):
        require(
            (item["patch_sha256"], item["source_sha256"]) == patch.REVISION[name][:2],
            "revision",
        )
        require(item["deslop_exit"] == code and item["release_exit"] == "0", "build history")


def verify_measurements(folder):
    manifest = folder / "SHA256SUMS"
    entries = read_manifest(manifest)
    required = {key + ".tsv" for key in normalize.FIELDS}
    if (folder / "admission.json").exists() or "admission.json" in entries:
        require(
            file_hash(manifest) == "af2725fa1c8edb25f399882a83adabdbc66027541e2a756f34f13a501fd735bb",
            "historical measurement manifest",
        )
        required.add("admission.json")
    require(entries.keys() == required, "measurement inventory")
    for name, expected in entries.items():
        require(file_hash(folder / name) == expected, f"changed {name}")


def classpath(lib):
    paths = []
    maven = (HERE / "arq-maven.paths").read_text("ascii").splitlines()
    jars = read_manifest(HERE / "arq-classpath.sha256")
    flat = any((lib / name).exists() for name in jars)
    for relative, (name, expected) in zip(maven, jars.items(), strict=True):
        require(Path(name).name == name and name.endswith(".jar"), "classpath filename")
        target = Path(relative)
        require(
            not target.is_absolute() and ".." not in target.parts and target.name == name,
            "Maven path",
        )
        path = (lib / (name if flat else target)).absolute()
        require(
            os.pathsep not in str(path) and file_hash(path) == expected,
            f"wrong jar {name}",
        )
        paths.append(str(path))
    require(len(paths) == 39, "jar count")
    return os.pathsep.join(paths)


def jena_body(columns, rows):
    """Reproduce ARQ 5.4.0 ResultSetFormatter whitespace for this ASCII, fully bound IRI panel only."""
    out = io.BytesIO()
    columns_json = " , ".join(map(json.dumps, columns))
    out.write(
        (
            '{ "head": {\n    "vars": [ ' + columns_json + " ]\n  } ,\n"
            '  "results": {\n    "bindings": [\n      '
        ).encode("ascii")
    )
    cached = {}
    for i, row in enumerate(rows):
        if i:
            out.write(b" ,\n      ")
        if row not in cached:
            fields = [
                f'"{k}": {{ "type": "uri" , "value": "{v}" }}'
                for k, v in zip(columns, row, strict=True)
            ]
            cached[row] = ("{ \n        " + " ,\n        ".join(fields) + "\n      }").encode("ascii")
        out.write(cached[row])
    out.write(b"\n    ]\n  }\n}\n")
    return out.getvalue()


def jena_receipt(snapshot, graph, jobs):
    lines = ["name\tstatus\tbytes\tsha256\n"]
    for name, text in jobs.items():
        query = truth.parse(text)
        rows, _ = truth.answer(graph, query)
        reply = jena_body(query.columns, rows)
        lines.append(f"{name}\tok\t{len(reply)}\t{sha(reply)}\n")
    status = "".join(lines).encode("ascii")
    completion = (
        f"ARQ 5.4.0\t{snapshot['graph_sha256']}\t{snapshot['requests_sha256']}\t"
        f"{len(jobs)}\t{sha(status)}\n"
    ).encode("ascii")
    return status, completion


def verify_inputs(files):
    require(
        {name: sha(raw) for name, raw in files.items()} == read_manifest(HERE / "inputs.sha256"),
        "generated inputs",
    )
    for name in (
        "requests.tsv",
        "timed.tsv",
        "diagnostics.tsv",
        "expected.tsv",
        "manifest.json",
    ):
        require((HERE / "data" / name).read_bytes() == files[name], f"stored {name}")
    summary = json.loads(files["manifest.json"])
    require(sha(files["manifest.json"]) == grade.PIN, "panel pin")
    jobs = dict(line.split("\t") for line in files["requests.tsv"].decode("ascii").splitlines())
    graph = truth.Graph(files["graph.nt"])
    status, completion = jena_receipt(summary, graph, jobs)
    require(status == (HERE / "jena/status.tsv").read_bytes(), "ARQ answer commitments")
    require(completion == (HERE / "jena/complete").read_bytes(), "ARQ completion")
    expected = list(
        csv.DictReader(io.StringIO(files["expected.tsv"].decode("ascii")), delimiter="\t")
    )
    return {r["name"]: r for r in expected}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repository", type=Path, help="Git repository with the public base commit")
    p.add_argument("--out", type=Path, help="write all generated inputs to a new directory")
    p.add_argument(
        "--measurements",
        type=Path,
        help="check answer commitments and traced counter work",
    )
    p.add_argument(
        "--effects",
        type=Path,
        help="write one row per traced API, pass and case to a new TSV",
    )
    p.add_argument(
        "--classpath",
        type=Path,
        help="only check the jars and print the exact classpath",
    )
    args = p.parse_args()
    verify_kit()
    if args.classpath:
        require(
            not (args.repository or args.out or args.measurements or args.effects),
            "classpath only",
        )
        print(classpath(args.classpath))
        return
    if args.repository:
        patch.verify(args.repository)
        print("Reconstructed the first and measured trees", patch.FIRST_TREE, patch.TREE)
    files = generate.payload()
    refs = verify_inputs(files)
    print("Verified 73,976 triples, 12 ordered answers, 179,577 rows and 12 Jena byte commitments.")
    archive = args.measurements or HERE.parent / "measurements"
    if args.effects or args.measurements or archive.exists():
        verify_measurements(archive)
        details = effects.compare(archive, refs)
        print("Checked 14,640 ordered response commitments, including 240 traced calls.")
        effects.report(details, args.effects)
    if args.out:
        generate.write(args.out, files)
        grade.inputs(args.out)


if __name__ == "__main__":
    main()
