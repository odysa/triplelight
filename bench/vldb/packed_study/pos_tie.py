#!/usr/bin/env python3
"""Build and natively verify a realizable one-cut counterexample on fresh files."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
from hashlib import sha256
import shutil

from check_comparison import layout, require
from pos_files import payload
from pos_oracle import Frame, certificate, charge, greedy
from pos_plan import REVISION
from verify_frames import DIRECTORY, HEADER, Index, REFERENCE

BLOCKS = 927
ROWS = 256 * BLOCKS
WEIGHT, CALL = 1000, 239


def mixed(plain, shared, target):
    """Emit a new projection containing exactly one eligible descriptor.

    This fixture has one key and one OSP frame per aligned POS block. Use
    independent verified local bytes and the existing checked final descriptor.
    """
    target.mkdir()
    for name in layout.FILES[1:-1]:
        shutil.copyfile(plain / name, target / name)
    with ExitStack() as stack, (target / "pos").open("xb") as out:
        local = Index(plain / "pos", stack)
        borrowed = Index(shared / "pos", stack)
        require(local.magic == b"RDFIDX05" and borrowed.magic == b"RDFPOS01", "wrong codec")
        require(local.count == borrowed.count == ROWS, "wrong fixture size")
        header = borrowed.data[:HEADER.size]
        out.write(header)
        directory = bytearray()
        previous = None
        for i in range(BLOCKS):
            rows = local.read(i)
            require(borrowed.read(i) == rows and len(payload(local, i)) == 283 and
                    len(payload(borrowed, i)) == 22, "wrong frame")
            at, skip, last, left, _, right, _ = REFERENCE.unpack(payload(borrowed, i))
            require((at, skip, last, left, right) == (HEADER.size + 283 * i, 0, 255, 283, 0),
                    "different donor layout")
            for p, o, _ in rows:
                require(previous is None or previous == (p, o), "multiple keys")
                previous = p, o
            index = borrowed if i == BLOCKS - 1 else local
            chunk = payload(index, i)
            out.write(chunk)
            directory.extend(DIRECTORY.pack(*index.entry(i)[:4], (i << 32) | len(chunk)))
        out.write(directory)
        identity = sha256(header + directory).digest()
        out.write(identity)
        # RDFSNAP6 for a four-order default graph has the unified
        # dictionary then SPO, PSO, POS and OSP identities.
        manifest = (plain / "MANIFEST").read_bytes()
        pos = 10 + 3 * 32
        require(manifest[:8] == b"RDFSNAP6" and len(manifest) == 170 and
                manifest[pos:pos + 32].hex() == local.identity, "unexpected snapshot")
        (target / "MANIFEST").write_bytes(manifest[:pos] + identity + manifest[pos + 32:])
        out.flush()
        check = Index(target / "pos", stack)
        require(all(check.read(i) == local.read(i) for i in range(BLOCKS)), "invalid witness")


def trial(release, root):
    require((release / "revision").read_text().strip() == REVISION, "wrong executable source")
    root.mkdir()
    graph = root / "input.nt"
    with graph.open("x") as out:
        for i in range(ROWS):
            out.write(f"<urn:cap:{i:06d}> <urn:cap:000000> <urn:cap:000000> .\n")
    binary = release / "triplelight"
    files = {}
    stores = {k: root / k for k in ("independent", "shared", "priced", "witness")}
    settings = {"TL_FAST_V5": "0", "RAYON_NUM_THREADS": "1"}
    for name, store in stores.items():
        share = "off" if name == "independent" else "share"
        opts = dict(settings, TL_POS_OUTPUT="ordered")
        if name == "priced":
            opts.update(TL_POS_WEIGHT=str(WEIGHT), TL_POS_CALL_BYTES=str(CALL))
        with layout.controls(share, "off", root, opts):
            if name == "witness":
                mixed(stores["independent"], stores["shared"], store)
            else:
                layout.measure(name, [binary, "build-disk", graph, store, "--orders=4",
                                      "--build-external", "--parallel-load=1", "--build-memory-mb=128"])
            layout.measure(name, [binary, "verify", store, f"--scratch={root}"])
        files[name] = layout.store_files(store, 4)
    require(files["independent"] == files["priced"], "ties did not decline")
    require(files["shared"]["osp"]["bytes"] == HEADER.size + BLOCKS*(283 + DIRECTORY.size) + 32,
            "unexpected donor size")
    frames = [Frame(1, i > 0, 283, 283, i) for i in range(BLOCKS)]
    proof = certificate(frames, True, WEIGHT, CALL)
    require(not greedy(frames, WEIGHT, CALL), "expected all-local selector")
    witness = charge(frames, {BLOCKS - 1}, True, WEIGHT, CALL)
    require(witness["score"] == proof["lower"], "witness did not attain the lower bound")
    return dict(revision=REVISION, binary=layout.sha256(binary), source=layout.sha256(graph),
                files=files, verified=list(stores), certificate=proof, witness=witness)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("fresh_work", type=Path)
    args = parser.parse_args()
    print(json.dumps(trial(args.release, args.fresh_work), indent=2, sort_keys=True))
