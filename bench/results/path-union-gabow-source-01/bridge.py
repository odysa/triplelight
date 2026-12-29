"""Recover the K and G path-union sources from the frozen integration snapshot."""

import argparse
from collections import deque
import difflib
from hashlib import sha256
import importlib.abc
import importlib.util
import json
import lzma
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
IDENTITY = "cc86cbb2f8411b82dc390e4449e85351106ec343fb05e4bbd574f35e1f029836"
SOURCE = "path-union-source-01/"
WD = "path-union-wd-01/"
CONTENTS = ("README.md", "bridge.diff.xz", "bridge.py", "capacity.py", "identity.json",
            "test_verify.py", "verify.sh")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def encode(hashes):
    return "".join(f"{h}  {key}\n" for key, h in sorted(hashes.items())).encode()


def pinned(path, expected):
    require(not path.is_symlink() and path.is_file(), f"regular file required for {path.name}")
    data = path.read_bytes()
    require(digest(data) == expected, f"source pin for {path.name}")
    return data


def unpack(data, limit):
    reader = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=16 << 20)
    result = reader.decompress(data, limit + 1)
    require(reader.eof and not reader.unused_data and len(result) <= limit, "invalid archive")
    return result


def packet():
    actual = {}
    for key in CONTENTS:
        path = HERE / key
        require(path.is_file() and not path.is_symlink(), "packet member")
        actual[key] = digest(path.read_bytes())
    require(encode(actual) == (HERE / "SHA256SUMS").read_bytes(), "packet inventory")
    return json.loads(pinned(HERE / "identity.json", IDENTITY))


def inputs(root, identity):
    if root is None:
        root = next((parent for parent in HERE.parents
                     if (parent / SOURCE).is_dir() and (parent / WD).is_dir()), None)
    require(root is not None, "use --results for the two frozen packets")
    return {name: pinned(root / name, h) for name, h in identity["inputs"].items()}


class Frozen(importlib.abc.SourceLoader):
    """Load two SHA-256-pinned helpers directly from bytes, ignoring local bytecode."""

    def __init__(self, blobs):
        self.blobs = blobs

    def get_filename(self, fullname):
        return SOURCE + fullname + ".py"

    def get_data(self, path):
        return self.blobs[path]


def helpers(blobs):
    loaded = {}
    try:
        for name in ("overlay", "history"):
            require(name not in sys.modules, "run in an isolated interpreter")
            spec = importlib.util.spec_from_loader(name, Frozen(blobs))
            loaded[name] = sys.modules[name] = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(loaded[name])
    finally:
        for name in loaded:
            del sys.modules[name]
    return loaded["overlay"], loaded["history"]


def integrated(data):
    raw = unpack(data, 1 << 20)
    content = json.loads(raw)
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    require(canonical.encode() == raw and len(content) == 20, "canonical integration snapshot")
    return {name: text.encode() for name, text in content.items()}


def relative(source, patch, names, overlay, reverse=False):
    """Apply only the three signed paths, in order, with exact hunk positions."""
    header, *parts = re.split(rb"(?m)^--- a/", patch)
    require(not header and len(parts) == len(names), "relative edit count")
    result = dict(source)
    for key, body in zip(names, parts, strict=True):
        rows = deque(body.splitlines(True))
        require(rows.popleft() == f"{key}\n".encode() and
                rows.popleft() == f"+++ b/{key}\n".encode(), "relative edit path")
        result[key] = overlay.edit(source[key], rows, reverse)
        require(result[key] != source[key], "empty relative edit")
    return result


def canonical_delta(before, after, names):
    changes = []
    for name in names:
        old, new = (files[name].splitlines(True) for files in (before, after))
        changes.extend(difflib.diff_bytes(difflib.unified_diff, old, new,
                                          f"a/{name}".encode(), f"b/{name}".encode()))
    return b"".join(changes)


def cumulative(reference, target, names, overlay):
    """All three files were additions to stock. Preserve every other section verbatim."""
    header, *parts = reference.split(b"diff --git ")
    require(not header and len(parts) == 20, "cumulative footprint")
    remaining = set(names)
    for i, part in enumerate(parts):
        name = part.split(b" ", 1)[0][2:].decode()
        if name not in names:
            continue
        require(name in remaining and part.startswith(
            f"a/{name} b/{name}\nnew file mode 100644\n".encode()), "missing regular addition")
        remaining.remove(name)
        data = target[name]
        lines = data.splitlines(True)
        parts[i] = (f"a/{name} b/{name}\nnew file mode 100644\nindex 000000000..".encode()
                    + overlay.oid(data)
                    + f"\n--- /dev/null\n+++ b/{name}\n@@ -0,0 +1,{len(lines)} @@\n".encode()
                    + b"".join(b"+" + line for line in lines))
    require(not remaining, "absent addition")
    return b"".join(b"diff --git " + part for part in parts)


def reconstruct(ident, blobs, delta, overlay, history, repo=None):
    variants = ident["variants"]
    sources = json.loads(blobs[SOURCE + "sources.json"])
    require(ident["base"] == sources["later"] and variants["K"] == sources["variants"]["sparse"]
            and variants["stock"] == sources["variants"]["stock"], "historical source pins")
    inventory = unpack(blobs[WD + "source/stock.sha.xz"], 128 << 10)
    stock = {name: h for h, name in (s.split("  ", 1) for s in inventory.decode().splitlines())}
    require(inventory == encode(stock) and len(stock) == variants["stock"]["files"] == 632
            and digest(inventory) == variants["stock"]["source_sha256"], "stock manifest")
    require(all(history.safe(p) for p in stock)
            and all(stock[p] == h for p, h in sources["locks"].items()), "base paths and locks")

    k = integrated(blobs[WD + "integration.json.xz"])
    require(digest(overlay.manifest(k)) == variants["K"]["overlay_sha256"], "integrated K files")
    k_patch = overlay.decode(k, blobs[SOURCE + "revisions.xz"], sources["variants"])["sparse"]
    edits = ident["delta"]["edits"]
    require(len(delta) == ident["delta"]["bytes"] and digest(delta) == ident["delta"]["sha256"],
            "relative patch bytes")
    g = relative(k, delta, edits, overlay)
    require(relative(g, delta, edits, overlay, True) == k and canonical_delta(k, g, edits) == delta,
            "relative patch round trip")
    g_patch = cumulative(k_patch, g, edits, overlay)
    require(cumulative(g_patch, k, edits, overlay) == k_patch, "reverse cumulative sections")

    recovered = overlay.apply(k, k_patch, k, reverse=True)
    require(set(recovered) == set(k) & set(stock)
            and overlay.hashes(recovered) == {p: stock[p] for p in recovered}
            and digest(overlay.manifest(recovered)) == sources["stock_overlay_sha256"],
            "stock originals")
    base = history.read(repo, sources) if repo else recovered
    trees, patches = {"stock": base}, {"K": k_patch, "G": g_patch}
    for arm, changed in (("K", k), ("G", g)):
        rec, patch = variants[arm], patches[arm]
        require(digest(patch) == rec["patch_sha256"] and len(patch) == rec["patch_bytes"],
                arm + " cumulative patch")
        require(len(changed) == rec["changed"] == 20
                and digest(overlay.manifest(changed)) == rec["overlay_sha256"], arm + " footprint")
        actual = overlay.apply(base, patch, k)
        require(actual == base | changed and overlay.apply(actual, patch, k, reverse=True) == base,
                arm + " source round trip")
        hashes = stock | overlay.hashes(changed)
        require(len(hashes) == rec["files"] == 642 and len(actual) - len(base) == rec["added"] == 10
                and digest(encode(hashes)) == rec["source_sha256"], arm + " source manifest")
        if repo:
            require(overlay.manifest(actual) == encode(hashes), arm + " full source")
        trees[arm] = actual
    return trees, patches


def write_patches(out, patches, delta, overlay):
    out.mkdir(mode=0o700)
    data = {"K.diff": patches["K"], "G.diff": patches["G"], "K-to-G.diff": delta}
    for name, content in (data | {"SHA256SUMS": overlay.manifest(data)}).items():
        with (out / name).open("xb") as stream:
            stream.write(content)


def load(root):
    ident = packet()
    blobs = inputs(root, ident)
    compressed = pinned(HERE / "bridge.diff.xz", ident["delta"]["archive_sha256"])
    return ident, blobs, unpack(compressed, 32 << 10), *helpers(blobs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, help="directory containing both frozen results")
    parser.add_argument("--history", type=Path, help="full local Git clone, read-only")
    parser.add_argument("--patches", type=Path, help="export all three patches to a new directory")
    parser.add_argument("--variant", choices=("stock", "K", "G"))
    parser.add_argument("--out", type=Path, help="export a build tree after checking history")
    args = parser.parse_args()
    if bool(args.variant) != bool(args.out) or (args.out and not args.history):
        parser.error("source export needs --history, --variant and --out")
    if args.out and args.patches:
        parser.error("choose a source tree or a patch directory")
    ident, blobs, delta, overlay, history = load(args.results)
    trees, patches = reconstruct(ident, blobs, delta, overlay, history, args.history)
    if args.patches:
        write_patches(args.patches, patches, delta, overlay)
    if args.out:
        history.write(args.out, trees[args.variant], trees["stock"], patches.get(args.variant))
    scope = "all 642 inputs from Git and patches" if args.history else "20 source files and 642 hashes"
    print(f"Verified K and G, three edits, both cumulative patches and reverse checks ({scope}).")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, IndexError, TypeError, OSError, EOFError, lzma.LZMAError,
            subprocess.CalledProcessError) as error:
        sys.exit(f"Source bridge failed. {error}")
