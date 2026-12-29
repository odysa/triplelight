"""Bind a new 468 kit to the independently rebuilt 454 worker and reference physical image.

No compilation, source changes, process launches or benchmark are performed here.
"""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import ACQUIRE, DATA, ROOT, check, inventory, original, p, pins, predecessor, registration


def parent_kit(root, graph):
    old = root/"checkpoints"/"sipcross454"
    check(old.resolve() == old, "unexpected predecessor location")
    known = pins.members(ACQUIRE/"parent454.sha256")
    values = pins.members(old/"SHA256SUMS")
    check(set(values) == set(known)-{"README.md"}, "expected a fresh 454 binding")
    for name, label in values.items():
        src = old/name
        check(src.resolve() == src and src.is_file() and p.file_hash(src) == label, "changed predecessor "+name)
        if name != "base.json":
            check(known[name] == label, "predecessor mismatch "+name)
    path = root/"sip203"/"base"
    ref = p.decode((ACQUIRE/"base.json").read_bytes())
    check(path.resolve() == path and set(ref["stamps"]) == set(graph["files"]) ==
          {x.name for x in path.iterdir()}, "unexpected fixture layout")
    for name, details in graph["files"].items():
        src = path/name
        stamp = pins.stamp(src)
        check(src.is_file() and not src.is_symlink() and stamp[2] == details["bytes"]
              and p.file_hash(src) == details["sha"] and pins.stamp(src) == stamp,
              "physical image differs "+name)
        ref["stamps"][name] = stamp
    check(p.read(old/"base.json") == ref, "image changed after binding 454")
    return (old/"SHA256SUMS").read_bytes(), p.wire(ref)


def release(root, commitment, engine, parent):
    build = root/pins.BUILD_DIR
    manifest = build/"SHA256SUMS"
    check(manifest.resolve() == manifest and p.file_hash(manifest) == commitment, "new release pin")
    records = pins.members(manifest)
    check(set(records) == pins.FILES, "release file roster")
    for rel, value in records.items():
        f = build/rel
        check(f.resolve() == f and p.file_hash(f) == value, "changed release file "+rel)
    check((build/"kit").read_bytes() == (parent+"\n").encode(), "different 454 kit")
    check(records["tree"] == p.sha((pins.TREE+"\n").encode()) and
          records["source"] == records["source.after"] == p.sha(p.wire(dict(engine, kit=parent))) and
          records["test.rc"] == records["build.rc"] == p.sha(b"0\n"), "release proof")
    return manifest.read_bytes(), records[pins.BINARY]


def stage(dest, parent, image, build, binary):
    """Only the two local inventories, physical stamps and three constants are rebound."""
    check(not dest.exists() and dest.resolve() == dest, "use a fresh destination")
    payload = {name: original(name) for name in pins.members(DATA/"registered.sha256")
               if name not in ("README.md", "base.json")}
    payload.update({"parent454.sha256": parent, "base.json": image, "build454.sha256": build})
    code = payload["pins.py"]
    for key, old, new in (("PARENT", pins.PARENT, p.sha(parent)), ("BUILD", pins.BUILD, p.sha(build)),
                          ("BINARY_SHA", pins.BINARY_SHA, binary)):
        prefix = f'{key} = "{old}"'.encode()
        check(code.count(prefix) == 1 and pins.hex_digest(new), "unexpected pin declaration")
        code = code.replace(prefix, f'{key} = "{new}"'.encode())
    payload["pins.py"] = code
    dest.mkdir(mode=0o700)
    for name, raw in payload.items():
        target = dest/name
        target.parent.mkdir(mode=0o700, exist_ok=True)
        with target.open("xb") as f:
            f.write(raw)
    manifest = dest/"SHA256SUMS"
    with manifest.open("xb") as f:
        f.write(inventory(dest))
    return p.file_hash(manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--build", required=True, help="independently retained SHA-256 for the rebuilt manifest")
    parser.add_argument("--crossover", type=Path, default=ROOT.parent/"merge-crossover-01")
    args = parser.parse_args()
    root = args.scratch.resolve(strict=True)
    for packet in (ROOT, args.crossover.resolve(strict=True)):
        check(not root.is_relative_to(packet) and not packet.is_relative_to(root), "use separate scratch")
    check(inventory(ROOT) == (ROOT/"SHA256SUMS").read_bytes(), "changed source packet")
    registration()
    engine, graph = predecessor(args.crossover)
    parent, image = parent_kit(root, graph)
    build, binary = release(root, args.build, engine, p.sha(parent))
    print(stage(root/"checkpoints"/"capacity468", parent, image, build, binary))


if __name__ == "__main__":
    main()
