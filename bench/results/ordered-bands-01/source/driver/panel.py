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
PANEL = Path(
    os.environ.get("BAND_GUARDED", KIT.parent.parents[1] / "ordered-groups-05/guarded/source")
).resolve()
GUARD = KIT.parent / "model"
SOURCE_PIN = "820985381ec4b28083853dfeb2c59b39c21542928d1bdb21955c075c3b27426f"
INPUT_PIN = "9eb6b37d0c5b4d2186213bcd5b518b2b84371191044dd53543be2fce210655b9"
APIS, ARMS = ("ids", "http"), "TZBDS"
CONTRASTS = ("BT", "DB", "BZ", "DT", "DZ", "ZT", "ST", "BS", "DS", "ZS")
BLOCKS = range(60)
GATES = (-1,)
PRIMARY = ("strideok", "stridelate", "fringeok", "fringelate", "singleok", "tightwide")
SECONDARY = ("ridgeok", "ridgelate", "foldok", "foldlate", "denseok", "denselate")
TIMED = PRIMARY + SECONDARY
SOURCE_REQUESTS = "98651526aaa7921cf10e1669b81bf92f6e7d8afbc3efbf4591677fccfab5e762"
SOURCE_ANSWERS = [
    "f198ff190c6666abdb1e7bfef685709acc97b7f48ecb13d59e8a10afc74eb667",
    "bea4b1c10e13c96426a5d38fe36a124a183e5ec718faa2eaf78fde9852ee219a",
    "d0e38b822ef23353107de57a8132625245f8c369f8117b7943fee13cec30a225",
    "2c88c80b2c2c3bd4107a9180857279e3c48e9fcd7c7168761ce49f64d064c838",
    "36499fe3777cdb4befeefb1284eff796de7a3339c463aada4e9d5eff47cd4551",
    "2deaf993d30e2044d39cdad77fdac3ac2e8debc037914097cf998c01be42083c",
]
INTENT = json.loads((KIT / "intent.json").read_text())
assert INTENT["arms"] == dict(T="weighted", Z="guarded", B="banded", D="binned", S="weighted")
TAGS = ["BRIDGE190", "GROUP253", "ORDERED223", "LATE190", "BASE187", "IRI_RANK214"]
MIN_FREE = 1_500_000_000
MANIFEST = "a53474523349db9b1b700b1715db48ae48680b09c717cd27d7bc2edde9c21254"
PANEL_PIN = "22f6d8809173eaac7878f8189883beab4ace7fcbce48f73357d96534dbdfa79d"
PANEL_FILES = (
    "WeightedReplay.java",
    "arq-classpath.sha256",
    "fixtures.py",
    "diagnostics.py",
    "generate.py",
    "truth.py",
    "grade.py",
)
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
    members = manifest(KIT.parent / "SHA256SUMS")
    for file, h in members.items():
        assert sha(KIT.parent / file) == h, file
    members["SHA256SUMS"] = sha(KIT.parent / "SHA256SUMS")
    return members


def snapshot(run):
    panel = {name: sha(PANEL / name) for name in PANEL_FILES}
    assert digest(canonical(panel).encode()) == PANEL_PIN
    kit = checked_files()
    inputs = {p: inventory(run / p) for p in ("data", "store", "jena")}
    equal(inputs["data"], manifest(PANEL / "inputs.sha256"))
    assert set(inputs["store"]) == {"MANIFEST", "dictionary.unified", "osp", "pos", "pso", "spo"}
    assert digest(canonical(inputs).encode()) == INPUT_PIN, (
        "inputs differ from the registered guarded campaign"
    )
    return dict(kit=kit, panel=panel, inputs=inputs, guard=guard_model())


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
    if arm in "TS":
        return "weighted"
    if arm == "Z":
        return "guarded" if category == "admit" else "guarded-packed"
    return INTENT["arms"][arm] + ("-packed" if category == "capacity" else "")


def guard_model():
    files = {
        "predictions.tsv": "bb803522641cce3defdb33f05d0c99946eda8c2abab35e996da2766bf14a7a11",
        "synthetic.tsv": "dee6a6f543d2494f2f271dbdf529abe143306780754ea639166a717dc12770ca",
    }
    equal(files, {name: sha(GUARD / name) for name in files})
    return files


def predictions():
    guard_model()
    with (GUARD / "predictions.tsv").open(newline="") as f:
        work = list(csv.DictReader(f, delimiter="\t"))
    with (GUARD / "synthetic.tsv").open(newline="") as f:
        traces = list(csv.DictReader(f, delimiter="\t"))
    assert tuple(r["case"] for r in work) == tuple(r["name"] for r in traces) == TIMED
    return {r["case"]: (r, t) for r, t in zip(work, traces, strict=True)}


def extend(row, stats, pair):
    """Verify the independent synthetic model against the original weighted roster."""
    work, traces = pair
    assert row["body_sha256"] == work["body_sha256"]
    for k in ("rows", "matches", "encoded", "outer", "inner", "distinct"):
        assert stats[k] == work[k], (row["name"], k)
    capacity = row["category"] == "capacity"
    assert int(work["capacity"]) == capacity == (int(work["inner"]) > 128)
    slots = int(work["distinct"]) ** 2
    bins = slots if not capacity and slots <= int(work["outer"]) else 0
    assert int(work["bins"]) == bins and (bins > 0) == (row["name"] in PRIMARY[:4])
    assert int(work["queued"]) > 0 or capacity
    row["band"] = {k: int(work[k]) for k in ("direct", "queued", "peak_live", "runs", "mixed", "bins")}
    row["markers_B"] = traces["markers_banded"]
    row["markers_D"] = traces["markers_binned"]
    # The prior file contained a packed sham. The duplicate arm now repeats T.
    row["markers_S"] = row["markers_T"]
    if capacity:
        reference = json.loads(row["markers_T"])
        for arm in ("B", "D"):
            predicted = json.loads(row["markers_" + arm])
            action = expected_action(arm, row["category"])
            assert predicted[:-1] == reference[:-1]
            assert predicted[-1] == reference[-1].replace("GROUP253 weighted ", f"GROUP253 {action} ")
    else:
        producer = json.loads(row["markers_T"])[0]
        counters = " ".join(
            f"{k}={work[k]}" for k in ("rows", "matches", "encoded", "inner", "runs", "mixed")
        )
        equal(json.loads(row["markers_B"]), [producer, f"GROUP253 banded {counters}"])
        equal(json.loads(row["markers_D"]), [producer, f"GROUP253 binned {counters} bins={bins}"])


def classify(row, stats):
    for arm in ARMS:
        patterns = json.loads(row["markers_" + arm])
        assert isinstance(patterns, list) and patterns
        for pattern in patterns:
            re.compile(pattern)
    assert row["markers_T"] == row["markers_S"]
    weighted = json.loads(row["markers_T"])[-1]
    fields = re.fullmatch(
        r"GROUP253 weighted rows=(\d+) matches=(\d+) encoded=(\d+) weighted=(\d+) pushes=(\d+)",
        weighted,
    )
    assert fields, weighted
    rows, matches, encoded, uniform, pushes = map(int, fields.groups())
    assert rows == int(row["rows"]) and encoded > 0
    assert 0 <= uniform <= matches <= pushes <= rows
    assert (matches, uniform, pushes) == tuple(int(stats[k]) for k in ("matches", "weighted", "pushes"))
    row.update(
        matches=matches,
        weighted=uniform,
        pushes=pushes,
        nonuniform=int(uniform < matches),
        saved=rows - pushes,
    )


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
    models = predictions()
    refs = {}
    for row, line in zip(rows, roster, strict=True):
        key, query = line.split("\t")
        assert key == row["name"] and key not in refs and re.fullmatch(r"[a-z]+", key)
        assert (root / "queries" / (key + ".rq")).read_bytes() == (query + "\n").encode("ascii")
        assert row["rows"] == stats[key]["rows"] and 0 <= int(row["rows"])
        assert 0 < int(row["body_bytes"]) <= 64 << 20
        assert row["body_sha256"] == row["sha256"] and re.fullmatch("[a-f0-9]{64}", row["sha256"])
        assert row["cohort"] == ("primary" if key in PRIMARY else "secondary")
        assert row["timed"] == "1"
        assert row["category"] == (
            "admit" if key.endswith("ok") else "cross" if key.endswith("late") else "capacity"
        )
        extend(row, stats[key], models[key])
        classify(row, stats[key])
        assert bool(row["nonuniform"]) == (key in PRIMARY[:4])
        refs[key] = row
    assert tuple(refs) == TIMED and len(refs) == len(stats) == manifest["cases"] == 12
    assert {f.name for f in (root / "queries").iterdir()} == {key + ".rq" for key in refs}
    assert (root / "timed.tsv").read_bytes() == (root / "requests.tsv").read_bytes()
    assert digest(("\n".join(roster[6:]) + "\n").encode("ascii")) == SOURCE_REQUESTS
    equal([refs[k]["body_sha256"] for k in SECONDARY], SOURCE_ANSWERS)
    for field in ("rows", "body_bytes"):
        assert sum(int(r[field]) for r in rows) == manifest[field]
    for late in (k for k in TIMED if k.endswith("late")):
        ok = late[:-4] + "ok"
        assert refs[ok]["profile"] == refs[late]["profile"]
        assert refs[ok]["body_bytes"] == refs[late]["body_bytes"]
        assert refs[ok]["body_sha256"] != refs[late]["body_sha256"]
        for field in ("bag_sha256", "rows", "matches"):
            assert stats[ok][field] == stats[late][field]
        assert int(stats[ok]["strict_crossings"]) == 0 and int(stats[late]["strict_crossings"]) > 0
    assert refs["singleok"]["pushes"] == int(refs["singleok"]["rows"])
    assert refs["tightwide"]["saved"] > 0 and int(stats["tightwide"]["strict_crossings"]) == 0
    return refs


def layout(block):
    """Cross all five arm shifts with six pairs of opposing request rows."""
    assert block in BLOCKS
    pair, reverse = divmod(block, 2)
    q, a = pair % 6, pair % 5
    lead = (q % 2) ^ int(a in (2, 3))
    return q + 6 * reverse, a, bool(reverse) != (q >= 3), lead


def keys(refs, block):
    if block in GATES:
        return list(refs)
    q, _, _, _ = layout(block)
    return [TIMED[(q + i) % 12] for i in (0, 1, 11, 2, 10, 3, 9, 4, 8, 5, 7, 6)]


def jobs(diagnostic):
    slot = 0
    for block in GATES if diagnostic else BLOCKS:
        if diagnostic:
            ids, lead = ARMS, 0
        else:
            _, a, reverse, lead = layout(block)
            ids = "".join(ARMS[(a + i) % 5] for i in (0, 1, 4, 2, 3))
            if reverse:
                ids = ids[::-1]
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
    return match_trace(lines, order, refs, arm, diagnostic)


def match_trace(lines, order, refs, arm, diagnostic):
    if not diagnostic:
        assert not lines, lines[:2]
        return []
    rows = []
    for k in order * 2:
        patterns = json.loads(refs[k]["markers_" + arm])
        trace, lines = lines[: len(patterns)], lines[len(patterns) :]
        assert len(trace) == len(patterns) and all(re.fullmatch(p, t) for p, t in zip(patterns, trace)), (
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
