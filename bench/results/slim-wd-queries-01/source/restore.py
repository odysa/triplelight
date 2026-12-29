"""Reconstruct archived SHA-256 inventories, then optionally replay source from Git blobs."""

import gzip
import hashlib
import importlib.util
import json
import lzma
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1] / "slim-directories-01" / "source"
BUILD = HERE / "build"
BASE_SEAL = "336404f439f817a12728da4823fa9408f83778a964d2721331df281ae7a9c071"
BUILD_SEAL = "2653f1fa14dea959c7cdaa94e022c3dd4bc64518c06e120ab75d83c4b1fba8e1"
DIAG_SEAL = "8ef1cda9bcf019fd5aa68dbe69c4734f96e20ba26246ff967911e94bb178e567"
GUARDED = "208ed0bcf3b3aea98335ef7ce7752f374a00555848ef59ab1d07c32d1ee581ae"
EXAMPLE = b"examples/embedded_bench.rs"
SERVER = b"src/bin/server.rs"
EXE = b"target/release/examples/embedded_bench"
ARMS = ("stock", "rev05", "diag02")
VARIANTS = ("clean-http", "rev05-http", "diag-http", *ARMS)
SIZES = (722, 738, 740, 735, 738, 740)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def parse(raw, dotted=False):
    """Strict sha256sum records with a restricted relative path alphabet."""
    result = {}
    mark = b"./" if dotted else b""
    require(raw.endswith(b"\n"), "missing checksum LF")
    for line in raw[:-1].split(b"\n"):
        digest, path = line.split(b"  ", 1)
        require(re.fullmatch(rb"[0-9a-f]{64}", digest), "invalid digest")
        require(path.startswith(mark), "invalid prefix")
        name = path[len(mark):]
        require(re.fullmatch(rb"[A-Za-z0-9_./+-]+", name), "invalid name")
        require(not {b"", b".", b".."}.intersection(name.split(b"/")), "unsafe path")
        require(name not in result, "repeated path")
        result[name] = digest.decode("ascii")
    return result


def seal(root, name, expected=None, missing=()):
    raw = (root / name).read_bytes()
    require(expected is None or sha(raw) == expected, name + " checksum")
    records = parse(raw)
    for path, digest in records.items():
        if path in missing:
            continue
        source = root / path.decode("ascii")
        require(source.is_file() and not source.is_symlink(), "missing or indirect source")
        require(sha(source.read_bytes()) == digest, f"changed {path!r}")
    return records


def library(base):
    seal(base, "SHA256SUMS", BASE_SEAL)
    spec = importlib.util.spec_from_file_location("directory_trees", base / "trees.py")
    trees = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(trees)
    return trees, json.loads((base / "sources.json").read_bytes())


def guarded(original):
    marker = b"        |text| {\n"
    line = b'            let _pos = triplelight::storage::disk_index::slim_diagnostic_request("embedded", text);\n'
    require(original.count(marker) == 1 and line not in original, "invalid example input")
    result = original.replace(marker, marker + line)
    require(sha(result) == GUARDED, "diagnostic example")
    return result


def sections(raw):
    parts = re.split(rb"(?m)(?=^diff --git )", raw)
    require(parts[0] == b"", "extra patch header")
    group = {}
    for part in parts[1:]:
        header = re.match(rb"diff --git a/[-./_a-z]+ b/([-./_a-z]+)\n", part)
        require(header and header[1] not in group, "ambiguous section")
        group[header[1]] = part
    return group


def patches(base, rev, expected):
    ordinary = gzip.decompress((base / "revision5.patch.gz").read_bytes())
    require(sha(ordinary) == rev["sha256"] and len(ordinary) == rev["bytes"], "rev05")
    core = sections(ordinary)
    delta = sections(gzip.decompress((HERE / "instrument.patch.gz").read_bytes()))
    require(len(delta) == 9 and all(core.get(k) != v for k, v in delta.items()), "delta")
    full = core | delta
    combined = b"".join(full[k] for k in sorted(full))
    require(len(full) == 15 and sha(combined) == expected, "cumulative diagnostic")
    return ordinary, combined


def manifest(hashes, dotted=True):
    sep = b"  ./" if dotted else b"  "
    return b"".join(hashes[p].encode("ascii") + sep + p + b"\n" for p in sorted(hashes))


def inventories(trees, base, catalog, example):
    """Rebuild all six selections from one archived list and the two transition records."""
    original = lzma.decompress((BUILD / "stock/source.sha.xz").read_bytes())
    stock = parse(original, True)
    require(manifest(stock) == original and stock[EXAMPLE] == sha(example), "stock input")
    before = stock | {EXAMPLE: catalog["original_example"]}
    clean = trees.inventory(before, False)
    rev = before.copy()
    changes = (base / "changes.tsv").read_bytes().splitlines()[1:]
    for row in changes:
        tag, old, old_hash, new, new_hash = row.split(b"\t")
        if tag != b"revision5" or new == trees.DOC:
            continue
        if old:
            require(rev.pop(old) == old_hash.decode(), "revision preimage")
        require(new not in rev, "duplicate revision file")
        rev[new] = new_hash.decode()
    updated = parse((BUILD / "diagnostic/engine.files").read_bytes())
    diag = rev | updated
    require(len(updated) == 14 and EXAMPLE in updated and SERVER in updated, "diagnostic files")
    result = {
        "clean-http": clean,
        "rev05-http": rev,
        "diag-http": diag,
        "stock": stock,
        "rev05": rev | {EXAMPLE: sha(example)},
        "diag02": diag | {EXAMPLE: sha(guarded(example))},
    }
    require([len(v) for v in result.values()] == list(SIZES), "wrong source inventory sizes")
    return result


def amend(trees, entries, files, path, data):
    require(entries[path][0] == b"100644", "unexpected mode")
    return entries | {path: (b"100644", trees.object_id("blob", data))}, files | {path: data}


def diagnostic(trees, entries, files, patch):
    parts = sections(patch)
    extras = {key: parts.pop(key) for key in (SERVER, EXAMPLE)}
    meta, updated, _ = trees.overlay(entries, files, b"".join(parts.values()))
    for path, section in extras.items():
        header, index, old, new, hunks = section.split(b"\n", 4)
        require(header == b"diff --git a/" + path + b" b/" + path, "diagnostic path")
        require(old == b"--- a/" + path and new == b"+++ b/" + path, "diagnostic headers")
        value = trees.apply_hunks(files[path], hunks)
        meta, updated = amend(trees, meta, updated, path, value)
        left, right = (items[path][1][:9].encode() for items in (entries, meta))
        require(index == b"index " + left + b".." + right + b" 100644", "diagnostic index")
    return meta, updated


def replay(trees, ref, repository, diffs, example):
    clean, revision = (ref["revisions"][k] for k in ("historical", "revision5"))
    clean_meta, clean_files = trees.git_files(repository, clean["base"], clean["base_tree"])
    meta, files = trees.git_files(repository, revision["base"], revision["base_tree"])
    require(clean_files == files, "base selection differs")
    rev, patched, _ = trees.overlay(meta, files, diffs[0])
    require(trees.tree_id(rev) == revision["tree"], "revision tree")
    diag, observed = diagnostic(trees, meta, files, diffs[1])
    variants = {
        "clean-http": (clean_meta, clean_files),
        "rev05-http": (rev, patched),
        "diag-http": (diag, observed),
        "stock": amend(trees, meta, files, EXAMPLE, example),
        "rev05": amend(trees, rev, patched, EXAMPLE, example),
        "diag02": amend(trees, diag, observed, EXAMPLE, guarded(example)),
    }
    return {
        name: (trees.tree_id(entries), trees.inventory(contents, name != "clean-http"))
        for name, (entries, contents) in variants.items()
    }


def selections(inventory):
    return {
        name: {"files": len(mapping), "sha256": sha(manifest(mapping, name != "clean-http"))}
        for name, mapping in inventory.items()
    }


def build(base, repository=None, export=None):
    trees, ref = library(base)
    catalog = json.loads((HERE / "source.json").read_bytes())
    require(catalog["baseline"] == BASE_SEAL, "sibling seal")
    seal(BUILD, "ROOT", BUILD_SEAL)
    seal(BUILD, "KIT")
    example = (BUILD / "owned.rs").read_bytes()
    diagnostic_root = seal(BUILD / "diagnostic", "ROOT", DIAG_SEAL, (b"layout.diff",))
    expected = diagnostic_root[b"layout.diff"]
    require(catalog["diagnostic"] == expected, "instrumentation digest")
    pair = patches(base, ref["revisions"]["revision5"], expected)
    hashes = inventories(trees, base, catalog, example)
    estimates = selections(hashes)
    require(estimates == catalog["inventories"], "source manifests")
    for key, tag in (("clean-http", "clean"), ("rev05-http", "revision5")):
        require(estimates[key]["sha256"] == ref["sources"][tag]["sha256"], "HTTP inputs")
    binaries = {}
    for variant in ARMS:
        record = parse((BUILD / variant / "SEALED").read_bytes())
        require(record[b"source.sha"] == estimates[variant]["sha256"], variant + " inputs")
        require(record[b"ready.rc"] == record[b"lint.rc"] == sha(b"0\n"), "build or lint")
        binaries[variant] = record[EXE]

    require(repository or export is None, "export needs Git history")
    if repository:
        restored = replay(trees, ref, repository, pair, example)
        for name, (tree, files) in restored.items():
            require(tree == catalog["trees"][name], name + " tree")
            actual = {k: sha(v) for k, v in files.items()}
            require(actual == hashes[name], name + " preimages or postimages")
        if export:
            variant, target = export
            require(variant in restored, "unknown selection")
            path = Path(target).resolve()
            for source in (HERE, base.resolve()):
                require(not path.is_relative_to(source), "cannot export inside a source packet")
            trees.export(restored[variant][1], path)
    return ref, binaries, sha(example)
