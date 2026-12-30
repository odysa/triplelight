"""Recover the four audited native readers in a fresh tree, optionally compile offline."""
import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

BASE = Path(__file__).resolve().parent
HISTORY = "5afbc034acc367baab36652d8bab07d191c3fd60ddcc547f6b6ca0b46ac5ae1c"
TRIAL = Path("bench/vldb/unified")
ADAPTER = TRIAL / "production/src"
VARIANTS = ("base", "scan", "rank", "adaptive")


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def encoded(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode()


def save(path, obj):
    with path.open("xb") as out:
        out.write(encoded(obj))


def history():
    data = (BASE / "history.json").read_bytes()
    need(sha256(data).hexdigest() == HISTORY, "historical source pins changed")
    return json.loads(data)


def verify_materials():
    record = history()
    files = {**record["materials"], "source.sha256": record["source_inventory"],
             "resources.py": record["resources"], "pins.json": record["pins"]}
    for name, expected in files.items():
        need(sha(BASE / name) == expected, f"changed kit input {name}")


def inventory():
    data = (BASE / "source.sha256").read_bytes()
    need(sha256(data).hexdigest() == history()["source_inventory"], "snapshot inventory changed")
    result = {}
    for line in data.decode().splitlines():
        digest, name = line.split("  ./", 1)
        need(name == str(Path(name)) and name not in result and not name.startswith("/")
             and ".." not in Path(name).parts, "invalid inventory path")
        result[name] = digest
    return result


def copy_checked(source, target, files):
    for name, expected in files.items():
        src = source / name
        need(src.resolve(strict=True) == src and src.is_file(), f"unexpected input {name}")
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with src.open("rb") as reader, path.open("xb") as writer:
            shutil.copyfileobj(reader, writer)
        need(sha(path) == expected, f"source revision mismatch for {name}")


def diff_bytes(label):
    # Blank unified-diff context lines lose their single space in the
    # portable text files. Restore it before applying or hashing the patch.
    source = BASE / "variants" / (label + ".patch")
    data = source.read_bytes()
    need(sha256(data).hexdigest() == history()["materials"][f"variants/{label}.patch"],
         "patch digest mismatch")
    return b"".join(b" \n" if line == b"\n" else line for line in data.splitlines(True))


def apply(folder, data):
    subprocess.run(["patch", "-s", "-f", "-F", "0", "-p1"], input=data, cwd=folder, check=True)


def consumer(files):
    if "adapter.patch" in files:
        body = encoded(files)
    else:
        body = (files["cycle.rs"] + files["pair.rs"]).encode()
    return sha256(body).hexdigest()


def check_tree(root, expected):
    actual = {}
    for path in root.rglob("*"):
        need(not path.is_symlink(), "unexpected symlink")
        if path.is_file():
            actual[str(path.relative_to(root))] = sha(path)
    need(actual == expected, f"unexpected or changed files in {root}")


def validate_variant(out, name):
    expected = history()["variants"][name]
    folder = out / name
    check_tree(folder / "src", expected["files"])
    need(consumer(expected["files"]) == expected["consumer"], "aggregate consumer digest")
    adapter = out / "source"
    if "adapter.patch" in expected["files"]:
        adapter = folder / "reader"
        need((adapter / "crates").resolve(strict=True) == out / "source/crates", "wrong crate tree")
        contract = TRIAL / "contract.rs"
        need(sha(adapter / contract) == inventory()[str(contract)], "contract changed")
    actual = {file.name: sha(file) for file in (adapter / ADAPTER).glob("*.rs")}
    need(actual == expected["adapter"], f"reader digest mismatch for {name}")
    return expected["consumer"]


def restore(repository, out):
    verify_materials()
    need(not out.is_relative_to(repository) and not out.is_relative_to(BASE),
         "destination must be outside the checkout and kit")
    out.mkdir(mode=0o700)
    files = inventory()
    source = out / "source"
    copy_checked(repository, source, files)
    for name in VARIANTS:
        folder = out / name
        src = folder / "src"
        src.mkdir(parents=True)
        copy_checked(BASE / "control", src, history()["variants"]["base"]["files"])
        if name == "scan":
            apply(src, diff_bytes("scan"))
        if name in ("rank", "adaptive"):
            (src / "pair").mkdir()
            apply(src, diff_bytes("rank"))
            if name == "adaptive":
                apply(src, diff_bytes("adaptive"))
            patch = diff_bytes(name + "-reader")
            (src / "adapter.patch").write_bytes(patch)
            mirror = folder / "reader"
            keep = {key: value for key, value in files.items()
                    if Path(key).parent == ADAPTER or Path(key) == TRIAL / "contract.rs"}
            copy_checked(source, mirror, keep)
            apply(mirror, patch)
            # The original adapter imports storage modules by relative path.
            # This link targets the fresh snapshot, never the input checkout.
            (mirror / "crates").symlink_to("../../source/crates", target_is_directory=True)
    record = validate(out)
    save(out / "restored.json", record)
    return record


def validate(out):
    verify_materials()
    check_tree(out / "source", inventory())
    return {"history": HISTORY, "revision": history()["commit"],
            "consumers": {name: validate_variant(out, name) for name in VARIANTS}}


def checked_build(folder, variant):
    folder = folder.resolve(strict=True)
    record = json.loads((folder / "built.json").read_bytes())
    need(folder.name == variant and record["variant"] == variant
         and record["history"] == HISTORY
         and record["consumer"] == validate_variant(folder.parent, variant)
         and record["resources"] == sha(BASE / "resources.py") == history()["resources"]
         and record["binary"] == sha(folder / "cycle"), "wrong reader or binary digest")
    return record


def jobs_digest(jobs):
    data = json.dumps(jobs, sort_keys=True, separators=(",", ":")).encode()
    return sha256(data).hexdigest()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("repository", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--build", action="store_true", help="also run the offline Rust build and tests")
    args = parser.parse_args()
    out = args.output.resolve()
    record = restore(args.repository.resolve(strict=True), out)
    print(json.dumps(record, sort_keys=True), flush=True)
    if args.build:
        sys.path.insert(0, str(BASE))
        import compile_readers
        compile_readers.build(out)


if __name__ == "__main__":
    main()
