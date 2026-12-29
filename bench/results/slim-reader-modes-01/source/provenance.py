"""Bind the reader variants to the previous, independently sealed build inventory."""

from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[1] / "slim-wd-queries-01/source"
BASE = HERE.parents[1] / "slim-directories-01/source"
ACQUISITION = HERE.parent / "acquisition"
PRIOR_SEAL = "1a8f1a4f48d5bc04ade25c22bedc44ebee3f8e3abaeb7bf2970f9e8e170ca3a9"
RESTORE = "57a1ed696c2934f2bfb70fa33dbd873f10d8cc0053809bc5f00df509b8d0f02c"
MEASURED = "8f8ec4099cb4f3c5ddcbe0cfa8fb41b36ac1bf92626b8b133f8308c1b83f6aca"
GUARDED = "cb7cbbf5f7f110538cff34a5637b729b954c8977534eb8bc35ba536706f6e6f5"
KIT = "c6c064f8ee63b7e9d66ce43309431fcd6d67e26a3656821559efcdcedaf5148d"
DISK = "crates/triplelight-storage/src/disk_index/"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def pinned(path, expected):
    require(path.is_file() and not path.is_symlink(), "expected a regular file")
    raw = path.read_bytes()
    require(digest(raw) == expected, f"commitment mismatch for {path.name}")
    return raw


def manifest(items):
    return "".join(h + "  " + p + "\n" for p, h in items).encode("ascii")


def previous(prior, base, repository=None):
    """Verify the earlier selections, optionally from full Git history."""
    pinned(prior / "SHA256SUMS", PRIOR_SEAL)
    pinned(prior / "restore.py", RESTORE)
    spec = importlib.util.spec_from_file_location("previous_sources", prior / "restore.py")
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    old.seal(prior, "SHA256SUMS", PRIOR_SEAL)
    ref, built, example = old.build(base, repository)
    study = json.loads((prior / "run.json").read_bytes())
    source = study["timed"]["source"]
    http = ref["releases"]["revision5"]["binaries"]
    require(source == {
        "binaries": {
            "stock": {"embedded": built["stock"], "http": http["clean_http"]},
            "patch": {"embedded": built["rev05"], "http": http["patched_http"]},
        },
        "nostats_example": example,
        "clean_release": ref["chains"]["clean_release"],
        "rev05_sealed": ref["chains"]["revision5_release"],
        "rev05_diff": ref["revisions"]["revision5"]["sha256"],
    }, "prior binary chain")
    tools, _ = old.library(base)
    catalog = json.loads((prior / "source.json").read_bytes())
    selections = old.inventories(tools, base, catalog, (old.BUILD / "owned.rs").read_bytes())
    return old, tools, study, selections, ref["revisions"]["revision5"]


def measured_inventories(previous_inputs, sources):
    old, _, _, before, _ = previous_inputs
    files = sources["changed"]
    storage = {k: v["measured"] for k, v in files.items() if k.startswith("crates/")}
    delta = {k: h for k, h in storage.items() if before["rev05"][k.encode()] != h}
    require(set(delta) == {DISK + part for part in ("mod.rs", "reader.rs", "version/slim.rs",
                                                   "version/slim/tests.rs")}, "changed reader scope")
    require(len(storage) == 10, "cumulative storage scope")
    pins = sources["measured"]["kit"]
    require(list(pins) == ["input.patch", "read-only.patch", "slimfast.patch", "delta.sha", "fast.sha"] and
            digest(manifest(pins.items())) == KIT, "experiment kit")
    require(pins["input.patch"] == previous_inputs[-1]["sha256"] and pins["slimfast.patch"] == MEASURED,
            "source base or cumulative digest")
    for name, records in (("delta.sha", delta), ("fast.sha", storage)):
        require(digest(manifest(sorted(records.items()))) == pins[name], "candidate file hashes")
    updates = {k.encode("ascii"): v for k, v in delta.items()}
    variants = {"original-example": before["rev05-http"] | updates, "owned": before["rev05"] | updates}
    return old.selections(variants)


def selector_source(data):
    """A structural cross-check on an authenticated source file, without compiling it."""
    text = data.decode("utf-8")
    require(text.count("TL_SLIM_READ") == 1, "selector lookup")
    selector = text.split("TL_SLIM_READ", 1)[1].split("};", 1)[0]
    cases = re.findall(r'Some\("([a-z]+)"\)\s*=>\s*Mode::(\w+)', selector)
    require(cases == [(key, key.title()) for key in ("fold", "group", "cuts", "both")] and
            selector.count("=>") == 5 and re.search(r"_\s*=>\s*Mode::Scalar", selector),
            "recognized modes or scalar fallback")


def check_changes(files, side, path=None, actual=None):
    """Verify exact changed line spans and the digest of all common spans, without exposing code."""
    require(side in ("measured", "guarded") and not (actual is not None and path), "source side")
    for name, entry in files.items():
        require(re.fullmatch("[-a-z_/0-9.]+", name) and not name.startswith("/") and
                not set(name.split("/")) & {"", ".", ".."}, "source name")
        i = 0 if side == "measured" else 1
        expected, length = entry[side], entry["lines"][i]
        require((expected is None) == (length == 0), "addition marker")
        if expected is None:
            require(side == "measured" and name == "tests/cli/slim.rs", "unexpected addition")
        data = None
        if path:
            if expected is None:
                require(not (path / name).exists(), "file already exists")
                data = b""
            else:
                data = pinned(path / name, expected)
        if actual is not None:
            data = actual.get(name.encode("ascii"), b"")
        if data is not None:
            require((digest(data) if data else None) == expected, "source file")
            if name == DISK + "version/slim.rs":
                selector_source(data)
            lines = data.splitlines(keepends=True)
            require(len(lines) == length, "source line count")
        start = common = 0
        shared = sha256()
        for a, n, b, m in entry["edits"]:
            require(n + m > 0 and min(a, n, b, m) >= 0, "empty edit")
            pos, width = (a, n) if i == 0 else (b, m)
            require(start <= pos and pos + width <= length, "overlapping or out-of-range change")
            require((a - b if i == 0 else b - a) == start - common, "common span length")
            if data is not None:
                shared.update(b"".join(lines[start:pos]))
            start, common = (a + n, b + m) if i == 0 else (b + m, a + n)
        require(length - start == entry["lines"][1 - i] - common, "trailing common span")
        if data is not None:
            shared.update(b"".join(lines[start:]))
            require(shared.hexdigest() == entry["common"], "unchanged source lines")
        require((not entry["edits"]) == (entry["measured"] == entry["guarded"]), "file classification")


def original_patch(previous_inputs, folder, files, repository):
    """Check an independently supplied private patch in memory. No export, checkout or write."""
    old, trees, _, _, revision = previous_inputs
    kit = old.parse(pinned(folder / "KIT", KIT))
    supplied = {k: pinned(folder / k.decode(), h) for k, h in kit.items()}
    entries, blobs = trees.git_files(repository, revision["base"], revision["base_tree"])
    measured, final, _ = trees.overlay(entries, blobs, supplied[b"slimfast.patch"])
    rev, compact, _ = trees.overlay(entries, blobs, supplied[b"input.patch"])
    via_reader, checked, _ = trees.overlay(rev, compact, supplied[b"read-only.patch"])
    require(trees.tree_id(rev) == revision["tree"] and via_reader == measured and checked == final,
            "revision and reader composition")
    check_changes(files, "measured", actual=final)
    owned, replaced = old.amend(trees, measured, final, old.EXAMPLE, (old.BUILD / "owned.rs").read_bytes())
    inventory = {}
    for name, tree, variant in (("original-example", measured, final), ("owned", owned, replaced)):
        selected = trees.inventory(variant, True)
        inventory[name] = dict(tree=trees.tree_id(tree), files=len(selected),
                               sha256=digest(trees.checksum_file(selected, True)))
    return inventory


def guard_patch(previous_inputs, path, files, repository):
    """The files touched by the later diff have identical base bytes at the older revision."""
    old, trees, _, _, revision = previous_inputs
    entries, blobs = trees.git_files(repository, revision["base"], revision["base_tree"])
    parts = old.sections(pinned(path, GUARDED))
    require({p.decode() for p in parts} == set(files), "guarded scope")
    for test in (b"tests/cli/main.rs", b"tests/cli/slim.rs"):
        body = parts.pop(test).split(b"\n@@ ", 1)[1]
        blobs[test] = trees.apply_hunks(blobs.get(test, b""), b"@@ " + body)
    _, result, _ = trees.overlay(entries, blobs, b"".join(parts.values()))
    check_changes(files, "guarded", actual=result)


def source_checks(inputs, data, args):
    before = data["measured"]
    after = data["guarded"]
    require(before["revision_base"] == inputs[-1]["base"] and after["diff"] == GUARDED, "revision identity")
    files = data["changed"]
    require(len(files) == 13 and {path for path in files if not path.startswith("crates/")} ==
            {"docs/persistence.md", "tests/cli/main.rs", "tests/cli/slim.rs"}, "later scope")
    guarded = manifest(sorted((k, v["guarded"]) for k, v in files.items()))
    require(digest(guarded) == after["manifest"], "guarded source manifest")
    check_changes(files, "measured")
    check_changes(files, "guarded", args.guard_tree)
    observed = measured_inventories(inputs, data)
    expected = before["inventories"]
    require(expected.keys() == observed.keys() and
            all(v.items() <= expected[k].items() for k, v in observed.items()), "source inventories")
    if args.experiment:
        require(original_patch(inputs, args.experiment, files, args.repository) == expected,
                "experiment trees or selection")
    if args.guard_diff:
        guard_patch(inputs, args.guard_diff, files, args.repository)
