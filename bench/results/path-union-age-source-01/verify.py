"""Recover the G, H, failed E1 and revised E overlays without a compiler."""

import argparse
from hashlib import file_digest, sha256
import importlib.abc
import importlib.util
import json
import lzma
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
IDENTITY = "9871116e5676fdb53c843265f4a631607056b2fe7024790cc241c83dcaf25590"
CONTENTS = ("README.md", "deltas.xz", "failure.txt", "identity.json", "test_verify.py",
            "verify.py", "verify.sh")
GABOW = "path-union-gabow-source-01"
MODULE = "crates/triplelight-exec/src/path/cycles/union/membership/"
FRESH, SPARSE = MODULE + "fresh.rs", MODULE + "sparse.rs"
EDITS = {"H": [SPARSE], "E1": [FRESH, SPARSE], "E": [FRESH, SPARSE]}
BINARIES = {"ids": "wdbench-ids", "http": "triplelight"}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def read(path, pin=None):
    need(path.is_file() and not path.is_symlink(), "regular file required for " + path.name)
    data = path.read_bytes()
    need(pin is None or digest(data) == pin, "input pin for " + path.name)
    return data


def hashes(data):
    return {name: value for value, name in (line.split("  ", 1)
                                           for line in data.decode().splitlines())}


class BridgeLoader(importlib.abc.SourceLoader):
    """Read only the authenticated sibling helper, without a bytecode cache."""

    def __init__(self, code):
        self.code = code

    def get_filename(self, fullname):
        return GABOW + "/bridge.py"

    def get_data(self, path):
        return self.code


def load(root):
    ident = json.loads(read(HERE / "identity.json", IDENTITY))
    parent = {name: read(root / GABOW / name, pin) for name, pin in ident["gabow"].items()}
    spec = importlib.util.spec_from_loader("bridge", BridgeLoader(parent["bridge.py"]))
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    inventory = {name: digest(read(HERE / name)) for name in CONTENTS}
    need(read(HERE / "SHA256SUMS") == bridge.encode(inventory), "packet inventory")

    prior = json.loads(parent["identity.json"])
    blobs = bridge.inputs(root, prior)
    delta = bridge.unpack(parent["bridge.diff.xz"], 32 << 10)
    overlay, history = bridge.helpers(blobs)
    archive = bridge.unpack(read(HERE / "deltas.xz", ident["archive_sha256"]), 80 << 10)
    signed = json.loads(archive)
    need(json.dumps(signed, sort_keys=True, separators=(",", ":")).encode() == archive,
         "noncanonical archive")
    patches = {key: value.encode() for key, value in signed["patches"].items()}
    return ident, patches, signed["receipts"], bridge, (prior, blobs, delta, overlay, history)


def step(arm, before, patch, bridge, overlay):
    names = EDITS[arm]
    if arm == "E":
        after = overlay.apply(before, patch, names)
        undo = overlay.apply(after, patch, names, reverse=True)
    else:
        # These two original deltas used Python unified diffs without index lines.
        bodies = re.sub(rb"(?m)^diff --git [^\n]+\n", b"", patch)
        after = bridge.relative(before, bodies, names, overlay)
        undo = bridge.relative(after, bodies, names, overlay, True)
        canonical = b"".join(f"diff --git a/{p} b/{p}\n".encode()
                             + bridge.canonical_delta(before, after, [p]) for p in names)
        need(canonical == patch, "noncanonical delta")
    need(undo == before and after.keys() == before.keys() and
         sorted(p for p in before if before[p] != after[p]) == names, "edit scope")
    return after


def reconstruct(ident, patches, bridge, inputs, repo=None):
    prior, blobs, _, overlay, _ = inputs
    variants = ident["variants"]
    locks = json.loads(blobs[bridge.SOURCE + "sources.json"])["locks"]
    need(prior["base"] == ident["base"] and prior["variants"]["G"] == variants["G"]
         and locks == ident["locks"], "stock, G and Cargo lock pins")
    need({k: {"bytes": len(v), "sha256": digest(v)} for k, v in patches.items()}
         == ident["deltas"], "incremental patch pins")

    trees, full = bridge.reconstruct(*inputs, repo)
    original, g = trees["stock"], trees["G"]
    stock = hashes(bridge.unpack(blobs[bridge.WD + "source/stock.sha.xz"], 128 << 10))
    for arm, names in EDITS.items():
        trees[arm] = step(arm, g, patches["G-to-" + arm], bridge, overlay)
        full[arm] = bridge.cumulative(full["G"], trees[arm], names, overlay)
        need(bridge.cumulative(full[arm], g, names, overlay) == full["G"], "restore G sections")

    # Apply the independently recorded layout repair both ways. No sparse.rs change.
    fix = patches["E1-to-E"]
    need(overlay.apply(trees["E1"], fix, [FRESH]) == trees["E"] and
         overlay.apply(trees["E"], fix, [FRESH], reverse=True) == trees["E1"],
         "E1 repair disagrees with direct E patch")

    exported = {name + ".diff": data for name, data in patches.items()}
    for arm in ("G", *EDITS):
        tree, patch = trees[arm], full[arm]
        changed = {name: data for name, data in tree.items() if original.get(name) != data}
        manifest = overlay.manifest(changed)
        selected = bridge.encode(stock | hashes(manifest))
        rec = {"patch_sha256": digest(patch), "patch_bytes": len(patch),
               "overlay_sha256": digest(manifest), "source_sha256": digest(selected),
               "added": len(tree) - len(original), "files": len(hashes(selected)),
               "changed": len(changed)}
        need(rec == variants[arm], arm + " cumulative source identity")
        need(overlay.apply(original, patch, changed) == tree and
             overlay.apply(tree, patch, changed, reverse=True) == original, "stock round trip")
        need(not repo or overlay.manifest(tree) == selected, "selected Git bodies")
        exported[arm + ".diff"] = patch
        exported[arm + ".sha256"] = manifest
    return trees, exported


def audit(ident, receipts, bridge, trees, exported, failure):
    def entries(key, pin):
        raw = receipts[key].encode()
        need(digest(raw) == pin, key + " receipt")
        return hashes(raw)

    releases = ident["releases"]
    need(set(releases) == set("GHE") and set(ident["studies"]) == set("HE"), "study coverage")
    for arm, gate in ident["checks"].items():
        qa = entries(arm + "-qa", gate["sha256"])
        prefix = "focused01/" if arm == "E1" else ""
        for key, rc in gate["status"].items():
            need(rc == int(arm == "E1" and key == "deslop")
                 and qa[prefix + key + ".rc"] == digest(f"{rc}\n".encode()), "gate status")
        if arm == "E1":
            for key, data in (("intake01.diff", exported["E1.diff"]),
                              ("SOURCE.sha256", exported["E1.sha256"]),
                              ("age-first.rs", trees["E1"][FRESH]),
                              ("layout.diff", exported["E1-to-E.diff"]),
                              ("focused01/deslop.log", failure)):
                need(qa[key] == digest(data), "E1 " + key)
            sites = [n for n, text in enumerate(trees["E1"][FRESH].splitlines(), 1)
                     if b"survivors.words" in text]
            need(sites == [128, 148, 216, 222, 229] and
                 b"survivors.words" not in trees["E"][FRESH], "E1 field ownership")
            continue
        need(qa["deslop.log"] == digest(b"deslop: ok (1 known findings left)\n"),
             "structural gate")
        release = releases[arm]
        records = entries(arm + "-build", release["sha256"])
        for api, name in BINARIES.items():
            need(records["patch/release/" + name] == release["binaries"][api], "binary pin")
        for part in ("ids", "server"):
            need(records["patch-" + part + ".rc"] == digest(b"0\n"), "build exit code")
        if arm != "G":
            need(records["prior.sha"] == releases["G"]["sha256"]
                 and records["prior.machine"] == hashes(receipts["G-build"].encode())["machine"],
                 "prior G release")

    for arm, study in ident["studies"].items():
        kit = study["kit"]
        need(digest(bridge.encode(kit)) == study["kit_sha256"] and
             study["incremental"] == digest(exported["G-to-" + arm + ".diff"]), "study kit")
        for label in ("G", arm):
            key = label + ".sha256"
            need(kit[key] == digest(exported[key]), "registered overlay")
        need(study["profiles"] == ["stress", "nested", "ordinary"] and
             set(study["profiles"]) == study["pins"].keys() == study["captures"].keys(),
             "profile coverage")
        done = {"seal": study["registration_sha256"], "captures": study["captures"],
                "status": dict.fromkeys(study["profiles"], 0)}
        raw = json.dumps(done, sort_keys=True, separators=(",", ":")) + "\n"
        need(digest(raw.encode()) == study["acquisition_sha256"], "acquisition commitment")


def binaries(root, releases):
    for arm, data in releases.items():
        for key, name in BINARIES.items():
            path = root / arm / name
            need(path.is_file() and not path.is_symlink(), "binary required")
            with path.open("rb") as stream:
                need(file_digest(stream, "sha256").hexdigest() == data["binaries"][key],
                     arm + " " + name + " binary")


def write(out, exported, overlay):
    out.mkdir(mode=0o700)
    for name, data in (exported | {"SHA256SUMS": overlay.manifest(exported)}).items():
        with (out / name).open("xb") as handle:
            handle.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=HERE.parent, help="frozen siblings root")
    parser.add_argument("--history", type=Path, help="read selected Git objects in a full clone")
    parser.add_argument("--binaries", type=Path, help="check archived files in G/, H/ and E/")
    parser.add_argument("--patches", type=Path, help="export exact patches and overlay manifests")
    parser.add_argument("--variant", choices=("G", *EDITS))
    parser.add_argument("--out", type=Path, help="export the selected source tree after --history")
    args = parser.parse_args()
    if bool(args.variant) != bool(args.out) or (args.out and not args.history):
        parser.error("source export requires --history, --variant and --out")
    if args.out and args.patches:
        parser.error("choose a tree or patch export")
    ident, patches, receipts, bridge, inputs = load(args.results)
    trees, exported = reconstruct(ident, patches, bridge, inputs, args.history)
    audit(ident, receipts, bridge, trees, exported, read(HERE / "failure.txt"))
    if args.binaries:
        binaries(args.binaries, ident["releases"])
        print("Matched all six archived binaries.")
    if args.patches:
        write(args.patches, exported, inputs[3])
    if args.out:
        inputs[4].write(args.out, trees[args.variant], trees["stock"], exported[args.variant + ".diff"])
    scope = "642 source bodies" if args.history else "20 source bodies and 642 hashes"
    print(f"Verified G, H, rejected E1, repaired E and two separate study bindings ({scope} each).")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, IndexError, KeyError, OSError, EOFError, TypeError, lzma.LZMAError,
            subprocess.CalledProcessError) as error:
        sys.exit(f"Source replay failed. {error}")
