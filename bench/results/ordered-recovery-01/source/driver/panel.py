"""Immutable workload, ordering and on-disk evidence shared with offline replay."""

import hashlib
import json
import os
import platform
import re
import subprocess
import shutil
import sys
from pathlib import Path

if not __debug__:
    raise RuntimeError("Assertions must be enabled")
KIT = Path(__file__).resolve().parent
PANEL = Path(os.environ.get("PG339_GUARDED", KIT.parents[2] / "ordered-groups-05/guarded/source")).resolve()

SRC = Path(os.environ.get("PG339_TREE", KIT.parent / "tree")).resolve()
PARENT = Path(os.environ.get("PG339_PRIOR", KIT.parent / "inputs")).resolve()
INPUT_PIN = "9eb6b37d0c5b4d2186213bcd5b518b2b84371191044dd53543be2fce210655b9"
DATA_PIN = "15bc225679309c5f6cfc859ab39c9b676c89e164ee6c53d64c4338a0b573bba7"
INTENT = json.loads((KIT / "intent.json").read_text())
assert INTENT["arms"] == dict(A="ordinary", R="page-rank", C="page-recover", S="page-recover")
EXE = {"triplelight": "triplelight", "embedded_bench": "examples/embedded_bench"}
APIS, ARMS, PAIRS = ("ids", "http"), "ARCS", ("CR", "CA", "RA", "SR", "SA", "SC")
BASES = "strideok stridelate fringeok fringelate singleok tightwide ridgeok ridgelate foldok foldlate denseok denselate".split()
SECTIONS = ("random", "stress", "fresh", "cross")
TOTAL, TIMED = 68, 48
BLOCKS = range(12)
GATES = (-1,)
MIN_FREE = 1_500_000_000
TAG = re.compile(r"(?:BRIDGE|ORDERED|GROUP|PAGE|BASE|LATE|IRI_RANK)\d+")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def sha(path):
    assert path.is_file() and not path.is_symlink(), path
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def save(path, value):
    with path.open("x") as f:
        f.write(canonical(value) + "\n")


def equal(a, b):
    assert canonical(a) == canonical(b), (str(a)[:400], str(b)[:400])


def load(path):
    raw = path.read_text()
    data = json.loads(raw)
    assert raw == canonical(data) + "\n", path
    return data


def inventory(path, sealed=False):
    assert path.is_dir() and not path.is_symlink(), path
    files = {}
    for p in sorted(path.rglob("*")):
        assert not p.is_symlink() and (p.is_file() or p.is_dir()), p
        if p.is_file() and (not sealed or p != path / "index.json"):
            files[str(p.relative_to(path))] = sha(p)
    return files


def seal(path, errors):
    save(path / "errors.json", errors)
    save(path / "index.json", inventory(path))
    if errors:
        raise RuntimeError(f"{path} failed. Inspect errors.json")
    return sha(path / "index.json")


def verify(path, pin=None):
    value = sha(path / "index.json")
    assert pin is None or value == pin, ("index drift", path)
    equal(load(path / "index.json"), inventory(path, sealed=True))
    equal(load(path / "errors.json"), [])
    return value


def host():
    def attr(key):
        return subprocess.check_output(["/usr/sbin/sysctl", "-n", key]).strip()

    assert sys.platform == "darwin" and sys.version_info[:2] in ((3, 12), (3, 14))
    return dict(
        boot=digest(attr("kern.bootsessionuuid")),
        model=attr("machdep.cpu.brand_string").decode(),
        cpu=int(attr("hw.logicalcpu")),
        ram=int(attr("hw.memsize")),
        os=platform.mac_ver()[0],
        python=platform.python_version(),
        arch=platform.machine(),
    )


def source():
    paths = [SRC / name for name in ("Cargo.lock", "Cargo.toml", "bench/vldb/passes.rs")]
    for name in ("src", "crates", "vendor", "examples"):
        paths.extend(p for p in (SRC / name).rglob("*") if p.is_file())
    for name in ("build.rs", "rust-toolchain.toml", ".cargo/config.toml", ".cargo/config"):
        if (SRC / name).is_file():
            paths.append(SRC / name)
    return {str(p.relative_to(SRC)): sha(p) for p in sorted(paths)}


def checked_files(root):
    pairs = [row.split("  ", 1) for row in (root / "SHA256SUMS").read_text().splitlines()]
    files = {name: sha(root / name) for _, name in pairs}
    assert len(files) == len(pairs) and all(files[name] == h for h, name in pairs)
    files["SHA256SUMS"] = sha(root / "SHA256SUMS")
    return files


def validate_graph(nt, encoded, count):
    expected = nt.read_text("ascii").splitlines()
    assert len(set(expected)) == len(expected) == count

    def unique(pairs):
        data = dict(pairs)
        assert len(data) == len(pairs)
        return data

    decoded = json.loads(encoded, object_pairs_hook=unique)
    assert sorted(decoded["head"]["vars"]) == ["o", "p", "s"]

    def triple(row):
        assert set(row) == {"s", "p", "o"}
        assert all(x["type"] == "uri" and set(x) == {"type", "value"} for x in row.values())
        return " ".join("<" + row[k]["value"] + ">" for k in "spo") + " ."

    assert sorted(expected) == sorted(map(triple, decoded["results"]["bindings"]))


def snapshot(run):
    data = inventory(run / "data")
    store = inventory(run / "store")
    assert digest(canonical(data).encode()) == DATA_PIN
    provenance = load(run / "data/provenance.json")
    assert digest(canonical(provenance["inputs"]).encode()) == INPUT_PIN
    equal(store, provenance["inputs"]["store"])
    return dict(kit=checked_files(KIT), data=data, store=store)


def cases(run):
    assert digest(canonical(inventory(run / "data")).encode()) == DATA_PIN
    refs = load(run / "data/cases.json")
    assert len(refs) == TOTAL and len(keys(refs, 0)) == TIMED
    return refs


def settings(arm, diagnostic):
    assert arm in (*ARMS, None)
    env = dict(PATH=os.defpath, LANG="C", RAYON_NUM_THREADS="1", BENCH_CACHE_MIB="128")
    if arm in ("R", "C", "S"):
        env.update(TL_BRIDGE="bits-few", TL_ORDERED_PROJECT="1", TL_GROUP_PROJECT=INTENT["arms"][arm])
    if diagnostic:
        env.update(TL_BRIDGE_TRACE="1", TL_ORDERED_PROJECT_TRACE="1")
    return env


def keys(refs, block):
    if block == -1:
        return sorted(refs)
    assert block in BLOCKS
    q, mirror = divmod(block, 2)
    cycle = (0, 1, 11, 2, 10, 3, 9, 4, 8, 5, 7, 6)
    row = [BASES[(q + i) % 12] for i in cycle]
    # Each family occurs in every quarter. Every key occurs in each
    # quarter thrice across the twelve blocks, including reversals.
    orders = ("0123", "1230", "2301", "0312", "3021", "2103")
    order = [SECTIONS[(int(phase) + BASES.index(k)) % 4] + "-" + k for phase in orders[q] for k in row]
    assert len(set(order)) == TIMED and all(k in refs for k in order)
    return order[::-1] if mirror else order


def jobs(diagnostic):
    # Representative permutations of the six mirrored block pairs.
    # Across the two APIs, each of the 24 permutations occurs exactly once.
    schedule = {
        "ids": ("ARCS", "SRCA", "CSRA", "CASR", "SACR", "RASC"),
        "http": ("ACSR", "RCSA", "ASRC", "SRAC", "SCAR", "CRAS"),
    }
    i = 0
    for block in GATES if diagnostic else BLOCKS:
        q, flip = (0, 0) if diagnostic else divmod(block, 2)
        lead = q % 2
        for api in APIS[::-1] if lead else APIS:
            arms = schedule[api][q]
            for position, arm in enumerate(arms[::-1] if flip else arms):
                yield dict(
                    tag=f"slot-{i:03d}", block=block, lead=APIS[lead], api=api, position=position, arm=arm
                )
                i += 1


def route(ref, arm):
    if arm == "A":
        return "ordinary"
    if ref["route"] == "recover" and arm == "R":
        return "fallback"
    return ref["route"]


def markers(ref, arm):
    if arm == "A":
        return []
    if ref["route"] == "recover" and arm == "R":
        return [ref["markers"][0], "PAGE336 fallback"]
    return ref["markers"]


def read_trace(path, order, refs, arm, diagnostic, api):
    lines = path.read_text().splitlines()
    marker = "open and statistics in " if api == "ids" else "statistics ready after "
    ready = [line.removeprefix(marker) for line in lines if line.startswith(marker)]
    assert len(ready) == 1 and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:ns|µs|us|ms|s)", ready[0]), ready
    tags = [line for line in lines if TAG.search(line)]
    expected = [markers(refs[k], arm) if diagnostic else [] for k in order * 2]
    flat = [line for group in expected for line in group]
    if tags != flat:
        from itertools import zip_longest

        raise AssertionError(
            next((i, u, v) for i, (u, v) in enumerate(zip_longest(tags, flat)) if u != v)
        )
    return expected


def check_graph(path):
    graph = PARENT / "data/graph.nt"
    assert sha(graph) == "7c22e69811998338f7673df0135922398ef8c60b5cbe22d26845c4753d6f8777"
    validate_graph(graph, path.read_bytes(), 73976)


def allocated(run):
    return sum(f.stat().st_blocks * 512 for f in run.rglob("*") if f.is_file())


def check_space(run):
    assert shutil.disk_usage(run).free >= MIN_FREE
    # Reserve 50 MB for the active store, responses, receipts and final tables.
    assert allocated(run) < 150_000_000
