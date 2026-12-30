"""Sealed historical drivers and local build identities used by the Linux experiment."""

import hashlib
import json
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
HISTORY = "487e00e93be11dccaa1b3d74488332e653349e3766a1e1d68f3600aa17db9afd"
PHASES = {
    "layout01": "builds.py",
    "align01": "compare_build.py",
    "order01": "all_orders.py",
    "held01": "recheck.py",
}
RESOURCE = "native/src/bench/vldb/unified/trial/resources.py"
RESIDENCY = "packet/layout_trials.py"
BINARIES = {
    "base": "nbuild01/cycle",
    "scan": "tools10/release/native/cycle",
    "rect04": "rbuild01/rect",
    "rect10": "tools10/release/rect",
    "compare": "rbuild01/compare",
}
ARMS = ("A", "dual-stars:auto", "forward:auto", "smallest:auto", "B", "dual-stars:plain")
ORDERS = ("SPO", "PSO", "POS", "OSP", "SOP", "OPS")


def ensure(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def identity(path):
    return dict(bytes=path.stat().st_size, sha256=sha(path))


def read(path):
    return json.loads(path.read_bytes())


def save(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, sort_keys=True, allow_nan=False, indent=2)
        f.write("\n")


def history():
    file = HERE / "history.json"
    ensure(sha(file) == HISTORY, "historical pins changed")
    return read(file)


def restore(out):
    """Restore all seven files byte for byte, including the two-line steps variant."""
    pins = history()["pins"]
    expected = {name: pins[name] for name in (*PHASES.values(), "steps.py")}
    expected[RESOURCE] = pins["resources_py"]
    expected[RESIDENCY] = pins["residency_py"]
    for target, digest in expected.items():
        name = Path(target).name
        if name == "steps.py":
            raw = (out / "builds.py").read_bytes()
            raw = raw.replace(
                b"arm,state,src):\n    rect=", b"arm,state,src,program=None):\n    rect="
            )
            raw = raw.replace(
                b"prefix=commands(arm)\n", b"prefix=commands(arm) if program is None else program\n"
            )
        else:
            raw = (HERE / "historical" / (name + ".in")).read_bytes()
        ensure(hashlib.sha256(raw).hexdigest() == digest, "driver changed: " + name)
        path = out / target
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as file:
            file.write(raw)
    return expected


def manifests():
    record = history()
    return {
        "src04": record["pins"]["rect_original_manifest"],
        "src10": record["pins"]["rect_revised_manifest"],
        "compare": record["comparator_inventory"],
    }


def verify_sources(root):
    record = history()
    expected = manifests()
    for key, pin in expected.items():
        directory = root / key
        index = directory / "SHA256SUMS"
        ensure(sha(index) == pin, "source manifest: " + key)
        for line in index.read_text("ascii").splitlines():
            digest, name = line.split("  ")
            path = directory / name
            ensure(
                path.parent == directory and not path.is_symlink() and sha(path) == digest,
                "source: " + name,
            )
    ensure(sha(root / "compare/compare.rs") == record["pins"]["comparator_source"], "comparator")
    return expected


def compiler(version):
    lines = version.splitlines()
    ensure(
        "release: 1.100.0" in lines and "commit-hash: " + history()["compiler_commit"] in lines,
        "use rustc 1.100.0",
    )


def local_tools(readers, tools):
    """Bind local binaries to their receipts. Relocation may change machine code."""
    record = history()
    built = read(tools / "built.json")
    compiler(built["rustc"])
    ensure(built["history"] == HISTORY, "wrong tool build")
    plan = read(tools / "plan.json")
    ensure(
        sha(tools / "plan.json") == built["plan"]
        and plan["history"] == HISTORY
        and plan["rustc"] == built["rustc"]
        and plan["manifests"] == manifests(),
        "tool linkage",
    )
    ensure(
        len(plan["commands"]) == 8 and all(read(tools / f"{i}.rc") == 0 for i in range(8)),
        "incomplete build",
    )
    restored = read(readers / "restored.json")
    ensure(restored["revision"] == record["commit"], "wrong native revision")
    files = {}
    for name in ("rect04", "rect10", "compare"):
        ensure(sha(tools / name) == built["binaries"][name], "wrong local binary: " + name)
        files[name] = tools / name
    receipts = []
    for variant, pin in (("base", "native_build_adapter"), ("scan", "native_scan_adapter")):
        folder = readers / variant
        receipt = read(folder / "built.json")
        compiler(receipt["rustc"])
        digest = sha(folder / "src/cycle.rs")
        consumer = hashlib.sha256(
            (digest + sha(folder / "src/pair.rs")).encode("ascii")
        ).hexdigest()
        ensure(
            digest == record["pins"][pin] and consumer == record["consumers"][variant],
            "adapter identity",
        )
        ensure(
            receipt["consumer"] == consumer == restored["consumers"][variant]
            and receipt["history"] == restored["history"]
            and receipt["variant"] == variant
            and receipt["resources"] == record["pins"]["resources_py"],
            "native build",
        )
        ensure(sha(folder / "cycle") == receipt["binary"], "native binary")
        receipts.append(receipt)
        files[variant] = folder / "cycle"
    ensure(
        receipts[0]["libraries"]
        == receipts[1]["libraries"]
        == sha(readers / "build/libraries.json"),
        "different libraries",
    )
    return files


def stage_tools(out, readers, tools):
    binaries = local_tools(readers, tools)
    hashes = {}
    for name, path in binaries.items():
        target = out / BINARIES[name]
        target.parent.mkdir(parents=True, exist_ok=True)
        with path.open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)
        target.chmod(0o500)
        hashes[BINARIES[name]] = sha(target)
        ensure(hashes[BINARIES[name]] == sha(path), "binary copy")
    return hashes
