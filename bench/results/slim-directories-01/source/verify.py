"""Rebuild the historical source inventories and stream both reference graphs without compiling code."""

import argparse
import csv
import gzip
import json
import lzma
from pathlib import Path
import runpy
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trees
import ranks
from trees import require, digest

HERE = Path(__file__).resolve().parent
PROFILES = ("historical", "revision5")
DEV = ("revision1", "regression", "revision2", "revision3", "revision4")
TESTS = "crates/triplelight-storage/src/disk_index/version/slim/tests.rs"


def document(path):
    return json.loads(path.read_bytes())


def manifest(folder, pin=None):
    root = folder.resolve(strict=True)
    raw = (root / "SHA256SUMS").read_bytes()
    require(pin is None or digest(raw) == pin, "manifest digest")
    seen = set()
    for line in raw.decode("ascii").splitlines():
        h, name = line.split("  ")
        file = root / name
        require(name not in seen and trees.safe(name.encode()), "manifest path")
        require(file.resolve(strict=True) == file and file.is_file(), "manifest target")
        require(digest(file.read_bytes()) == h, "changed file " + name)
        seen.add(name)
    return seen


def read_patches(lock):
    data = {}
    for profile in PROFILES:
        data[profile] = gzip.decompress((HERE / f"{profile}.patch.gz").read_bytes())
    extra = document_xz(HERE / "history/development.json.xz")
    require(extra.keys() == set(DEV), "development revisions")
    data.update({k: v.encode() for k, v in extra.items()})
    require(data.keys() == lock["revisions"].keys(), "patch inventory")
    for key, raw in data.items():
        row = lock["revisions"][key]
        require(len(raw) == row["bytes"] and digest(raw) == row["sha256"], "decompressed patch " + key)
    return data


def document_xz(path):
    return json.loads(lzma.decompress(path.read_bytes(), memlimit=32 << 20))


def changes():
    groups = {k: {} for k in PROFILES}
    with (HERE / "changes.tsv").open(encoding="ascii", newline="") as source:
        for row in csv.DictReader(source, delimiter="\t", strict=True):
            target = groups[row["profile"]]
            require(row["result"] not in target, "duplicate patch result")
            target[row["result"]] = {
                "from": row["original"] or None,
                "before": row["original_sha256"] or None,
                "after": row["result_sha256"],
            }
    return groups


def verify_inventory(files, profile, lock):
    dotted = profile == "revision5"
    selected = trees.inventory(files, dotted)
    key = {
        "files": len(selected),
        "bytes": sum(map(len, selected.values())),
        "sha256": digest(trees.checksum_file(selected, dotted)),
    }
    require(key == lock["sources"][profile], "original build selection " + profile)
    return selected


def verify_sources(repository, lock, patches, want):
    postimages = changes()
    export = None
    for profile in PROFILES:
        identity = lock["revisions"][profile]
        tree, original = trees.git_files(repository, identity["base"], identity["base_tree"])
        clean = verify_inventory(original, "clean", lock)
        if want == "clean" and profile == "historical":
            export = clean
        result, bodies, applied = trees.overlay(tree, original, patches[profile])
        if profile == "revision5":
            verify_controls(tree, original, patches, lock, applied)
        require(trees.tree_id(result) == identity["tree"], "candidate tree " + profile)
        require(applied == postimages[profile], "preimage or postimage " + profile)
        staged = verify_inventory(bodies, profile, lock)
        if profile == want:
            export = staged
        print(f"{profile} tree {identity['tree']} and {len(staged)} staged files verified.")
    return export


def verify_controls(tree, original, patches, lock, final):
    before = None
    test_bytes = None
    for key in DEV:
        result, _, applied = trees.overlay(tree, original, patches[key])
        require(trees.tree_id(result) == lock["revisions"][key]["tree"], "development tree " + key)
        if key == "regression":
            delta = {k for k in before.keys() | applied.keys() if before.get(k) != applied.get(k)}
            require(delta == {TESTS}, "negative control changed production source")
            test_bytes = applied[TESTS]["after"]
        if test_bytes is not None:
            require(test_bytes == applied[TESTS]["after"], "regression cases drifted")
        before = applied
    require(test_bytes == final[TESTS]["after"], "revision 5 tests differ")


def panel_observations(suite, scale, spec):
    yield {
        "kind": "graph",
        "scale": scale,
        "sha256": spec["graph_nt_sha256"],
        "triples": suite["geometry"](scale)["triples"],
    }
    docs = suite["artifacts"](scale)
    for case, _, body in suite["cases"](scale):
        yield {
            "kind": "answer",
            "scale": scale,
            "id": case,
            "query_sha256": digest(docs[f"queries/{case}.rq"]),
            "rows": len(body["results"]["bindings"]),
            "body": body,
        }


def check_jena(folder, pin):
    names = manifest(folder, pin)
    require({"panel.py", "grade.py", "pins.json", "SlimJena.java"} <= names, "incomplete Jena kit")
    receipts = folder / "receipts"
    suite = runpy.run_path(str(folder / "panel.py"))
    grader = runpy.run_path(str(folder / "grade.py"))
    original = document(receipts / "inputs.json")
    pins = document(folder / "pins.json")
    expected = [{"kind": "engine", "jena": "5.4.0", "jdk": 21, "processors": 1}]
    for scale in ("small", "full"):
        observer = ranks.Fences()
        graph, length = suite["scan"](scale, observer)
        layout = observer.finish()
        layout.check_fixture(suite["geometry"](scale))
        texts = suite["artifacts"](scale)
        generated = dict(
            graph_nt_sha256=graph,
            graph_nt_bytes=length,
            manifest_sha256=digest(suite["manifest"](graph, texts)),
        )
        require(generated == pins[scale], "graph or fixture digest " + scale)
        print(
            f"{scale} graph has {layout.frames:,} frames. Recovered {layout.runs} repeated-fence ranges."
        )
        docs = {name: raw.decode("ascii") for name, raw in texts.items()}
        require(docs == original[scale], "reference texts " + scale)
        expected.extend(panel_observations(suite, scale, generated))
    observed = [json.loads(line) for line in (receipts / "observations.jsonl").read_bytes().splitlines()]
    require(
        json.dumps(observed, sort_keys=True) == json.dumps(expected, sort_keys=True),
        "typed observations",
    )
    report = grader["replay"](receipts)
    require(
        report == document(receipts / "report.json") and report["ok"] and report["passed"] == 32,
        "Jena receipt replay",
    )
    print("Rebuilt both graph streams and matched 32 ordered Jena results.")
    return pins["full"], layout


def check_release(root, lock, full, layout):
    for profile in PROFILES:
        path = root / profile
        info = lock["releases"][profile]
        names = manifest(path, info["manifest"])
        require("receipts/context.json" in names, "missing context")
        context = document(path / "receipts/context.json")
        require(context["binaries"] == info["binaries"], "binary commitments")
        require(context["fixture"] == full, "campaign graph")
        manifest(path / "jena", lock["jena"])
        layout.check_images(document(path / "receipts/images.json"))
    print("Both standalone release manifests, binary labels and full fixture match.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repository", type=Path, default=HERE, help="full clone containing both base commits"
    )
    parser.add_argument("--release", type=Path, help="root with historical/ and revision5/")
    parser.add_argument("--jena", type=Path, help="separate copy of the pinned Jena kit")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--export",
        nargs=2,
        metavar=("PROFILE", "NEW_DIR"),
        help="write the exact staged selection for clean, historical or revision5",
    )
    group.add_argument(
        "--patch",
        nargs=2,
        metavar=("REVISION", "NEW_FILE"),
        help="recover a measured or intermediate diff",
    )
    group.add_argument("--receipts-only", action="store_true", help="skip Git reconstruction")
    args = parser.parse_args()
    names = manifest(HERE)
    require(
        {
            "trees.py",
            "verify.py",
            "changes.tsv",
            "sources.json",
            "ranks.py",
            "history/checks.tsv",
            "history/cases.tsv",
        }
        <= names,
        "source manifest",
    )
    lock = document(HERE / "sources.json")
    patches = read_patches(lock)
    want = args.export[0] if args.export else None
    if want is not None and want not in ("clean", *PROFILES):
        parser.error("use a staged profile name")
    if args.patch and args.patch[0] not in patches:
        parser.error("unknown revision")
    root = args.release
    if root is None and (HERE.parent / "historical/receipts").is_dir():
        root = HERE.parent
    jena = args.jena or (root / "historical/jena" if root else None)
    if jena is None:
        parser.error("specify --release or --jena")
    if not args.receipts_only:
        output = verify_sources(args.repository, lock, patches, want)
    full, layout = check_jena(jena, lock["jena"])
    if root:
        check_release(root, lock, full, layout)
    if args.export:
        trees.export(output, Path(args.export[1]))
    elif args.patch:
        with Path(args.patch[1]).open("xb") as stream:
            stream.write(patches[args.patch[0]])


if __name__ == "__main__":
    main()
