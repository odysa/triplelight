"""Validate a separately reconstructed engine or stage a new macOS acquisition in scratch."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import (ACQUIRE, ROOT, SOURCE, check, engine, inventory, original_bytes,
                    p, pins, registration)


def check_source(root):
    proof, src = root/"sipcli426", root/"sipcli426-src"
    check(proof.resolve() == proof and src.resolve() == src, "scratch layout")
    previous = pins.members(SOURCE/"engine-build.sha256")
    for rel in ("tree", "intake08.diff"):
        check(p.file_hash(proof/rel) == previous[rel], "candidate identity "+rel)
    expected = engine()
    files = {"Cargo.lock", "Cargo.toml"}
    for part in ("crates", "src"):
        for f in (src/part).rglob("*"):
            if f.is_file() and f.suffix in (".rs", ".toml", ".lock") and "target" not in f.parts:
                files.add(str(f.relative_to(src)))
    check(files == expected.keys(), "source roster")
    for rel, digest in (expected | pins.members(ACQUIRE/"source.sha256")).items():
        f = src/rel
        check(f.resolve() == f and f.is_relative_to(src) and p.file_hash(f) == digest,
              "source mismatch "+rel)
    print("Verified the historical engine tree label, its patch, 539 source files and the enrolled inputs.")


def verify_fixture(root):
    reference = p.decode((SOURCE/"graph.json").read_bytes())
    snapshot = p.decode((ACQUIRE/"base.json").read_bytes())
    base = root/"sip203/base"
    check(base.resolve() == base and {f.name for f in base.iterdir()} == set(reference["files"]),
          "unexpected snapshot layout")
    for name, spec in reference["files"].items():
        path = base/name
        check(path.is_file() and not path.is_symlink(), "snapshot file "+name)
        stamp = pins.stamp(path)
        check(stamp[2] == spec["bytes"] and p.file_hash(path) == spec["sha"]
              and pins.stamp(path) == stamp, "fixture differs "+name)
        snapshot["stamps"][name] = stamp
    return snapshot


def stage(root, snapshot):
    """Expand the registered sources, keep historical provenance separate from new binaries."""
    dest, archive = root/"checkpoints/sipcross454", root/"sipcli426"
    check(dest.resolve() == dest and not dest.exists(), "use fresh scratch")
    check({f.name for f in archive.iterdir()} == {"tree", "intake08.diff"},
          "the provenance directory must contain only tree and intake08.diff")
    dest.mkdir(mode=0o700, parents=True)
    for name in pins.members(SOURCE/"registered.sha256"):
        if name in {"README.md", "base.json"}:
            continue
        f = dest/name
        f.parent.mkdir(exist_ok=True, parents=True)
        with f.open("xb") as writer:
            writer.write(original_bytes(name))
    p.save(dest/"base.json", snapshot)
    with (dest/"SHA256SUMS").open("xb") as writer:
        writer.write(inventory(dest))
    with (archive/"PROVENANCE.md").open("x", encoding="utf-8") as writer:
        writer.write("This is the earlier engine's historical manifest. Its binaries and logs are "
                     "not included. The separate crossover build produces a new manifest.\n")
    with (archive/"SHA256SUMS").open("xb") as writer:
        writer.write((SOURCE/"engine-build.sha256").read_bytes())
    print("New acquisition kit SHA-256", p.file_hash(dest/"SHA256SUMS"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check-source", "bind"))
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    check(inventory(ROOT) == (ROOT/"SHA256SUMS").read_bytes(), "packet inventory")
    registration()
    root = args.root.resolve(strict=True)
    check(not root.is_relative_to(ROOT) and not ROOT.is_relative_to(root), "use separate scratch")
    check_source(root)
    if args.action == "bind":
        stage(root, verify_fixture(root))


if __name__ == "__main__":
    main()
