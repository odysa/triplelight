"""Reconstruct the measured J and M trees and both rejected M predecessors."""

import argparse
import json
from pathlib import Path
import re
import runpy
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from restore import DELTAS, KITS, checked, digest, manifest, require, unpack

IDENTITY = "9931a2e726fc6f306ade293dc071eba7a850a8b303b5473f412661ea5e5c41a5"
AGE = "0a3cd1e456c2143ca1625de5fd5920a2c947ff54a0cace1cd2da58e915224391"
MODULE = "crates/triplelight-exec/src/path/cycles/union/membership"
SPARSE = MODULE + "/sparse.rs"
ARMS = ("J", "M1", "M2", "M")


def identity():
    return json.loads(checked(HERE / "identity.json", IDENTITY))


def inputs(results, repo=None):
    meta = identity()
    archive = unpack(HERE / "source.xz", meta["archive"])
    patches = {name: data.encode() for name, data in archive["patches"].items()}
    helper = results / "path-union-age-source-01" / "verify.py"
    checked(helper, AGE)
    age = runpy.run_path(str(helper))
    base, changes, _, bridge, shared = age["load"](results)
    require(base["base"] == meta["base"] and base["variants"]["E"] == meta["variants"]["E"]
            and base["releases"]["E"] == meta["releases"]["E"], "E parent identity")
    trees, exported = age["reconstruct"](base, changes, bridge, shared, repo)
    _, blobs, _, overlay, history = shared
    stock = age["hashes"](bridge.unpack(blobs[bridge.WD + "source/stock.sha.xz"], 128 << 10))
    context = (bridge, overlay, history, stock, trees["stock"], trees["E"], exported["E.diff"])
    return meta, patches, archive["receipts"], context


def relative(before, patch, names, bridge, overlay, plain=False):
    """Two original relative patches omit Git index lines. Re-emit those byte for byte."""
    if plain:
        bodies = re.sub(rb"(?m)^diff --git [^\n]+\n", b"", patch)
        after = bridge.relative(before, bodies, names, overlay)
        prior = bridge.relative(after, bodies, names, overlay, True)
        canonical = b"".join(f"diff --git a/{name} b/{name}\n".encode()
                             + bridge.canonical_delta(before, after, [name]) for name in names)
        require(canonical == patch, "relative delta")
    else:
        after = overlay.apply(before, patch, names)
        prior = overlay.apply(after, patch, names, reverse=True)
    require(prior == before and before.keys() == after.keys() and
            sorted(k for k in before if before[k] != after[k]) == names, "edit scope")
    return after


def recover(meta, patches, context):
    bridge, overlay, _, stock, base, parent, cumulative = context
    require({k: digest(v) for k, v in patches.items()} == meta["patches"], "patch inventory")
    trees = {"E": parent}
    exports = {name + ".diff": data for name, data in patches.items()}
    exports["E.diff"] = cumulative
    for arm in ARMS:
        names = [SPARSE] if arm == "J" else [MODULE + ".rs", SPARSE]
        tree = relative(parent, patches["E-to-" + arm], names, bridge, overlay, arm in ("J", "M1"))
        patch = bridge.cumulative(cumulative, tree, names, overlay)
        require(bridge.cumulative(patch, parent, names, overlay) == cumulative, "reverse sections")
        trees[arm] = tree
        exports[arm + ".diff"] = patch
    for first, second in (("M1", "M2"), ("M2", "M")):
        repair = patches[first + "-to-" + second]
        require(relative(trees[first], repair, [SPARSE], bridge, overlay) == trees[second],
                "repair disagrees with independent direct patch")
    for arm, tree in trees.items():
        patch = exports[arm + ".diff"]
        changed = {k: v for k, v in tree.items() if base.get(k) != v}
        require(overlay.apply(base, patch, changed) == tree and
                overlay.apply(tree, patch, changed, reverse=True) == base, "stock round trip")
        files = manifest(changed)
        inputs = stock | overlay.hashes(changed)
        selected = bridge.encode(inputs)
        measured = dict(added=len(tree) - len(base), changed=len(changed), files=len(inputs),
                        overlay_sha256=digest(files), source_sha256=digest(selected),
                        patch_sha256=digest(patch), patch_bytes=len(patch))
        require(measured == meta["variants"][arm], arm + " source identity")
        if len(base) == len(stock):
            require(manifest(tree) == selected, "selected Git files")
        exports[arm + ".sha256"] = files
    return trees, exports


def audit(meta, receipts, exports):
    def hashes(label, pin):
        data = receipts[label].encode()
        require(digest(data) == pin, label + " receipt")
        return {name: sha for sha, name in (row.split("  ") for row in data.decode().splitlines())}

    require(meta["drivers"] == DELTAS and set(meta["releases"]) == set("EJM"), "driver lineage")
    for arm in ARMS:
        gate = meta["checks"][arm]
        prefix = {"M1": "focused01/", "M2": "focused02/"}.get(arm, "")
        record = hashes(arm + "-qa", gate["sha256"])
        for name, rc in gate["gate"].items():
            expected = {("M1", "clippy"): 101, ("M2", "deslop"): 1}.get((arm, name), 0)
            require(rc == expected and record[prefix + name + ".rc"] == digest(f"{rc}\n".encode()),
                    "gate status")
        if arm in ("M1", "M2"):
            key = "SOURCE.sha256" if arm == "M1" else "SOURCE02.sha256"
            repair = ("trait.diff", "M1-to-M2.diff") if arm == "M1" else ("rank.diff", "M2-to-M.diff")
            require(record["intake0" + arm[1] + ".diff"] == digest(exports[arm + ".diff"]) and
                    record[key] == digest(exports[arm + ".sha256"]) and
                    record[repair[0]] == digest(exports[repair[1]]), "failed intake")
            if arm == "M2":
                require(record["M.diff"] == digest(exports["E-to-M2.diff"]), "M2 increment")
            continue
        release = meta["releases"][arm]
        build = hashes(arm + "-build", release["sha256"])
        require(build["prior.sha"] == meta["releases"]["E"]["sha256"] and
                build["patch-ids.rc"] == build["patch-server.rc"] == digest(b"0\n"),
                "E predecessor or release exit status")
        for api, name in (("ids", "wdbench-ids"), ("http", "triplelight")):
            require(release["binaries"][api] == build["patch/release/" + name], "binary pin")
        study = meta["studies"]["E" + arm]
        require(study["kit"] == KITS["E" + arm]
                and study["incremental"] == digest(exports["E-to-" + arm + ".diff"]), "trial link")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=HERE.parent)
    parser.add_argument("--history", type=Path, help="check selected inputs from a full local clone")
    parser.add_argument("--patches", type=Path, help="export all patches and overlays into a new folder")
    parser.add_argument("--variant", choices=("E", *ARMS))
    parser.add_argument("--out", type=Path, help="export selected source tree into a new folder")
    args = parser.parse_args()
    if bool(args.variant) != bool(args.out) or args.out and (not args.history or args.patches):
        parser.error("source export requires --history, --variant, --out and no --patches")
    meta, patches, receipts, context = inputs(args.results, args.history)
    trees, exports = recover(meta, patches, context)
    audit(meta, receipts, exports)
    if args.patches:
        args.patches.mkdir(mode=0o700)
        for name, data in (exports | {"SHA256SUMS": manifest(exports)}).items():
            with (args.patches / name).open("xb") as stream:
                stream.write(data)
    if args.out:
        _, _, history, _, base, _, _ = context
        history.write(args.out, trees[args.variant], base, exports[args.variant + ".diff"])
    scope = "642 inputs" if args.history else "20 edited files and 642 hashes"
    print(f"Verified E, J, M1, M2 and M source identities and repairs ({scope} each).")


if __name__ == "__main__":
    main()
