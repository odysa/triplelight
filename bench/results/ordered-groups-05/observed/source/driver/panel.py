"""Immutable workload, ordering and on-disk evidence shared with offline replay."""

import csv
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

if not __debug__:
    raise RuntimeError("Assertions must be enabled")
KIT = Path(__file__).resolve().parent
PANEL = KIT.parent
SOURCE_PIN = "60542cf870fb2df9d37ded814d52d1f1dc507691899dab1941345edcbb778e3d"
APIS, ARMS = ("ids", "http"), "FVXS"
CONTRASTS = ("XV", "XF", "XS", "SV", "VF", "SF")
BLOCKS = range(24)
GATES = (-2, -1)
TIMED = ("ridgeok", "ridgelate", "foldok", "foldlate", "denseok", "denselate")
INTENT = json.loads((KIT / "intent.json").read_text())
assert INTENT["arms"] == dict(V="visible", F="1", S="visible", X="observed")
TAGS = ["BRIDGE190", "GROUP253", "ORDERED223", "LATE190", "BASE187", "IRI_RANK214"]
MIN_FREE = 1_500_000_000
MANIFEST = "cd4b33088add815a341a64fb9bffa75bdb651717cc96510760312ecb21dab8cd"

EXE = {"triplelight": "triplelight", "embedded_bench": "examples/embedded_bench"}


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
    assert sys.version_info[:2] == (3, 12), "use Python 3.12 for fresh acquisition"
    if sys.platform == "darwin":

        def attr(key):
            return subprocess.check_output(["/usr/sbin/sysctl", "-n", key]).strip()

        return dict(
            boot=digest(attr("kern.bootsessionuuid")),
            model=attr("machdep.cpu.brand_string").decode(),
            cpu=int(attr("hw.logicalcpu")),
            ram=int(attr("hw.memsize")),
            os=platform.mac_ver()[0],
            python=platform.python_version(),
            arch=platform.machine(),
        )
    assert sys.platform == "linux"
    models = {
        line.partition(":")[2].strip()
        for line in Path("/proc/cpuinfo").read_text().splitlines()
        if line.partition(":")[0].strip() in {"model name", "Hardware"}
    }
    return dict(
        boot=sha(Path("/proc/sys/kernel/random/boot_id")),
        model=sorted(models),
        cpu=os.cpu_count(),
        affinity=sorted(os.sched_getaffinity(0)),
        ram=os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE"),
        os="Linux " + platform.release(),
        python=platform.python_version(),
        arch=platform.machine(),
    )


def source(root):
    paths = [root / name for name in ("Cargo.lock", "Cargo.toml", "bench/vldb/passes.rs")]
    for name in ("src", "crates", "vendor", "examples"):
        paths.extend(p for p in (root / name).rglob("*") if p.is_file())
    for name in ("build.rs", "rust-toolchain.toml", ".cargo/config.toml", ".cargo/config"):
        if (root / name).is_file():
            paths.append(root / name)
    return {str(p.relative_to(root)): sha(p) for p in sorted(paths)}


def fingerprint(files):
    value = digest(canonical(files).encode())
    assert value == SOURCE_PIN, ("source differs from measured input", value)
    return value


def manifest(file):
    entries = {}
    for line in file.read_text("ascii").splitlines():
        h, name = line.split("  ", 1)
        assert name not in entries and ".." not in Path(name).parts and not Path(name).is_absolute()
        entries[name] = h
    return entries


def checked_files():
    members = manifest(PANEL / "SHA256SUMS")
    for file, h in members.items():
        assert sha(PANEL / file) == h, file
    members["SHA256SUMS"] = sha(PANEL / "SHA256SUMS")
    return members


def snapshot(run):
    kit = checked_files()
    inputs = {p: inventory(run / p) for p in ("data", "store", "jena")}
    equal(inputs["data"], manifest(PANEL / "inputs.sha256"))
    assert set(inputs["store"]) == {"MANIFEST", "dictionary.unified", "osp", "pos", "pso", "spo"}
    return dict(kit=kit, inputs=inputs)


def settings(arm, diagnostic):
    env = dict(
        PATH=os.defpath,
        LANG="C",
        RAYON_NUM_THREADS="1",
        BENCH_CACHE_MIB="128",
        TL_BRIDGE="bits-few",
        TL_ORDERED_PROJECT="1",
    )
    if arm is not None:  # The full graph export has no ordering selector.
        env["TL_GROUP_PROJECT"] = INTENT["arms"][arm]
    if diagnostic:
        env.update(TL_BRIDGE_TRACE="1", TL_ORDERED_PROJECT_TRACE="1")
    return env


def expected_action(arm, category):
    if category == "page":
        return "page"
    if arm == "F":
        return "packed"
    if category == "visible" or (arm == "X" and category == "admit"):
        return INTENT["arms"][arm]
    return "fallback"


def cases(run):
    root = run / "data"
    assert sha(root / "manifest.json") == MANIFEST
    manifest = json.loads((root / "manifest.json").read_text())
    for file in ("graph.nt", "requests.tsv", "expected.tsv", "timed.tsv", "diagnostics.tsv"):
        assert sha(root / file) == manifest[Path(file).stem + "_sha256"]
    roster = (root / "requests.tsv").read_text().splitlines()
    with (root / "expected.tsv").open(newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    with (root / "diagnostics.tsv").open(newline="") as stream:
        stats = {r["name"]: r for r in csv.DictReader(stream, delimiter="\t")}
    refs, timed = {}, []
    for row, line in zip(rows, roster, strict=True):
        key, query = line.split("\t")
        assert key == row["name"] and key not in refs and re.fullmatch(r"[a-z]+", key)
        assert (root / "queries" / (key + ".rq")).read_bytes() == (query + "\n").encode("ascii")
        assert row["rows"] == stats[key]["rows"] and 0 <= int(row["rows"])
        assert 0 < int(row["body_bytes"]) <= 64 << 20
        assert row["body_sha256"] == row["sha256"] and re.fullmatch("[a-f0-9]{64}", row["sha256"])
        if row["timed"] == "1":
            timed.append(line)
        row["markers_S"] = row["markers_V"]
        for arm in ARMS:
            patterns = json.loads(row["markers_" + arm])
            assert isinstance(patterns, list) and (not patterns) == (row["category"] == "page")
            for pattern in patterns:
                re.compile(pattern)
        refs[key] = row
    assert len(refs) == len(stats) == manifest["cases"] == 36
    assert {f.name for f in (root / "queries").iterdir()} == {key + ".rq" for key in refs}
    assert tuple(k for k in refs if refs[k]["timed"] == "1") == TIMED
    assert (root / "timed.tsv").read_text() == "".join(line + "\n" for line in timed)
    for field in ("rows", "body_bytes"):
        assert sum(int(r[field]) for r in rows) == manifest[field]
        assert sum(int(refs[k][field]) for k in TIMED) == manifest["timed_" + field]
    for ok, late in zip(TIMED[::2], TIMED[1::2], strict=True):
        assert (refs[ok]["category"], refs[late]["category"]) == ("admit", "cross")
        assert refs[ok]["profile"] == refs[late]["profile"]
        assert refs[ok]["body_bytes"] == refs[late]["body_bytes"]
        assert refs[ok]["body_sha256"] != refs[late]["body_sha256"]
        for field in ("bag_sha256", "rows", "inner", "outer", "matches", "candidates", "unique_keys"):
            assert stats[ok][field] == stats[late][field]
        assert (stats[ok]["strict_crossings"], stats[late]["strict_crossings"]) == ("0", "1")
        assert stats[ok]["first_wrong"] == "-1" and int(stats[late]["first_wrong"]) >= 0
    return refs


def layout(block):
    """Every request row crosses every arm row. Reversals share the leading API."""
    assert block in BLOCKS
    pair, reverse = divmod(block, 2)
    # Periods three and four are coprime. Halfway through, invert the API lead.
    q, a = pair % 3, pair % 4
    lead = (pair % 2) ^ (pair // 6)
    return q + 3 * reverse, (a + 2 * reverse) % 4, lead


def keys(refs, block):
    if block in GATES:
        return [k for k, r in refs.items() if (r["category"] == "page") == (block == -1)]
    q, _, _ = layout(block)
    return [TIMED[(q + i) % 6] for i in (0, 1, 5, 2, 4, 3)]


def jobs(diagnostic):
    slot = 0
    for block in GATES if diagnostic else BLOCKS:
        if diagnostic:
            ids = ARMS
            lead = int(block == -1)
        else:
            _, a, lead = layout(block)
            ids = "".join(ARMS[(a + i) % 4] for i in (0, 1, 3, 2))
        for api in APIS[::-1] if lead else APIS:
            for position, arm in enumerate(ids if api == "ids" else ids[::-1]):
                yield dict(
                    tag=f"slot-{slot:03d}",
                    api=api,
                    arm=arm,
                    block=block,
                    position=position,
                    lead=APIS[lead],
                )
                slot += 1


def read_trace(path, order, refs, arm, diagnostic):
    lines = [line for line in path.read_text().splitlines() if any(tag in line for tag in TAGS)]
    if not diagnostic:
        assert not lines, lines[:2]
        return []
    rows = []
    for k in order * 2:
        patterns = json.loads(refs[k]["markers_" + arm])
        trace, lines = lines[: len(patterns)], lines[len(patterns) :]
        assert len(trace) == len(patterns) and all(
            re.fullmatch(p, t) for p, t in zip(patterns, trace)
        ), (
            k,
            patterns,
            trace,
        )
        rows.append(trace)
    assert not lines, lines[:2]
    return rows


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
