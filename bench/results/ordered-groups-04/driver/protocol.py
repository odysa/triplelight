"""Immutable workload, ordering and on-disk evidence shared with offline replay."""

import csv
import gzip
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
PANEL = KIT.parent / "answers"
FINGERPRINT = {
    "count": "bfbf15ba6171ebd547ee430d737d368861d5bc22a9c20a4579d276feb26cc2ab",
    "visible": "6fcee24fe71184fb1ce8caea39eeccc027ada5fffba5686fd7ff29c76177ff28",
}
PATCH = {
    "count": ("counts.patch.gz", "ab146241a100978a618fced036f99f8311f4f4660d5bb76da482e92f2f7d7fa8"),
    "visible": ("visible.patch.gz", "66b7ddb9e35be25bfc40dbb1f6e74d36e90382cc409210e86ee424f3430e9f5a"),
}
SCALES, APIS = ("small", "large"), ("ids", "http")
ARMS = {"count": "WFMU", "visible": "VFMU"}
CAMPAIGNS = {f"{study}-{rep}": study for study in ARMS for rep in "ab"}
GROUP = dict(W=None, F="1", M="mask", U="counts", V="visible")
INTENT = {study: json.loads((KIT / f"{study}.json").read_text()) for study in ARMS}
assert all(
    INTENT[k]["study"] == k and INTENT[k]["arms"] == {a: GROUP[a] for a in arms}
    for k, arms in ARMS.items()
)
TAGS = ["BRIDGE190", "GROUP253", "ORDERED223", "LATE190", "BASE187", "IRI_RANK214"]
MIN_FREE = 1_500_000_000
MANIFESTS = {
    "small": "ae592eca864a1aa22100ced9f15bbebc0645d3cc5dc306c0fc0bb9e92e5216ff",
    "large": "0e84cf8b7b506f0efafac263680f9cf74953362d079194921a94f476ce0faac2",
}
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


def fingerprint(files, study):
    actual = digest(canonical(files).encode())
    assert actual == FINGERPRINT[study], ("source differs from measured revision", actual)
    patch, expected = PATCH[study]
    assert digest(gzip.decompress((KIT / patch).read_bytes())) == expected
    return actual


def snapshot(run):
    answers = (
        "fixtures.py",
        "truth.py",
        "cargo.tsv",
        "generate.py",
        "grade.py",
        "CountReplay.java",
        "arq-classpath.sha256",
    )
    driver = ["driver.py", "protocol.py", "receipts.py"]
    for study, (patch, _) in PATCH.items():
        driver.extend((f"{study}.json", patch))
    panel = {name: sha(PANEL / name) for name in answers}
    kit = {name: sha(KIT / name) for name in driver}
    for name in ("scores.py", "audit.py"):
        kit[name] = sha(KIT.parent / name)
    inputs = {s: {p: inventory(run / s / p) for p in ("data", "store", "jena")} for s in SCALES}
    for scale in SCALES:
        assert set(inputs[scale]["store"]) == {"MANIFEST", "dictionary.unified", "osp", "pos", "pso", "spo"}
    return dict(kit=kit, panel=panel, inputs=inputs)


def settings(arm, diagnostic):
    env = dict(
        PATH="/bin:/usr/bin",
        LANG="C",
        RAYON_NUM_THREADS="1",
        BENCH_CACHE_MIB="128",
        TL_BRIDGE="bits-few",
        TL_ORDERED_PROJECT="1",
    )
    if GROUP[arm] is not None:
        env["TL_GROUP_PROJECT"] = GROUP[arm]
    if diagnostic:
        env.update(TL_BRIDGE_TRACE="1", TL_ORDERED_PROJECT_TRACE="1")
    return env


def cases(root):
    data = root / "data"
    parsed = json.loads((data / "manifest.json").read_text())
    assert parsed["scale"] == root.name
    assert sha(data / "manifest.json") == MANIFESTS[root.name]
    assert parsed["expected_sha256"] == sha(data / "expected.tsv")
    assert parsed["diagnostics_sha256"] == sha(data / "diagnostics.tsv")
    assert parsed["graph_sha256"] == sha(data / "graph.nt")
    assert parsed["requests_sha256"] == sha(data / "requests.tsv")
    requests = [line.split("\t", 1) for line in (data / "requests.tsv").read_text().splitlines()]
    with (data / "expected.tsv").open(newline="") as f:
        expected = list(csv.DictReader(f, delimiter="\t"))
    refs = {}
    for (k, q), r in zip(requests, expected, strict=True):
        assert re.fullmatch(r"[A-Za-z0-9_-]+", k) and k == r["name"] and k not in refs
        assert (data / "queries" / (k + ".rq")).read_bytes() == (q + "\n").encode()
        assert 0 <= int(r["rows"]) and 0 < int(r["body_bytes"]) <= 64 << 20
        assert re.fullmatch("[a-f0-9]{64}", r["body_sha256"])
        # The blocked and grouped forms project identical ordered rows.
        # V should emit the same support as U on the corresponding grouped form.
        source = k[:-1] + "g" if r["ordering"] == "blocked" else k
        r["support_key"] = source
        counted = next(it for it in expected if it["name"] == source)
        assert counted["body_sha256"] == r["body_sha256"]
        assert "GROUP253 counts " in counted["markers_U"]
        r["markers_V"] = counted["markers_U"].replace("GROUP253 counts ", "GROUP253 visible ")
        for arm in GROUP:
            patterns = json.loads(r["markers_" + arm])
            assert isinstance(patterns, list) and patterns
            for line in patterns:
                re.compile(line)
        refs[k] = r
    assert len(refs) == parsed["cases"] == 27
    assert {f.name for f in (data / "queries").iterdir()} == {k + ".rq" for k in refs}
    assert sum(int(r["rows"]) for r in expected) == parsed["rows"]
    assert sum(int(r["body_bytes"]) for r in expected) == parsed["body_bytes"]
    with (data / "diagnostics.tsv").open(newline="") as f:
        checks = {r["name"]: r for r in csv.DictReader(f, delimiter="\t")}
    assert len(checks) == len(refs)
    for profile, mask in {(r["profile"], r["mask"]) for r in expected}:
        pair = [r for r in expected if (r["profile"], r["mask"]) == (profile, mask)]
        assert len(pair) == 3 and {r["ordering"] for r in pair} == {"grouped", "blocked", "resolved"}
        assert len({r["body_sha256"] for r in pair if r["ordering"] != "resolved"}) == 1
        assert len({checks[r["name"]]["bag_sha256"] for r in pair}) == 1
        assert len({r["rows"] for r in pair}) == 1
    assert any(r["category"] == "mixed" and r["profile"] != "cargo" for r in refs.values())
    return refs


def keys(refs, block):
    if block < 0:
        return list(refs)
    groups = []
    for cargo in (False, True):
        pool = sorted(
            (k for k, r in refs.items() if (r["profile"] == "cargo") == cargo),
            key=lambda k: digest(("count302|" + k).encode()),
        )
        j = block // 2
        i = (j % len(pool) if pool else 0) if cargo else j * len(pool) // 4
        groups.extend(pool[i:] + pool[:i])
    return groups


def jobs(diagnostic, study):
    for b in [-1] if diagnostic else range(8):
        j = max(0, b // 2)
        for scale in SCALES[:: (-1 if b >= 0 and (b + j) % 2 else 1)]:
            # The visible study replaces W in the registered rows with V.
            row = "WFMU" if diagnostic else ("WFUM", "FMWU", "MUFW", "UWMF")[j]
            ids = row.replace("W", ARMS[study][0])
            if b >= 0 and b % 2:
                ids = ids[::-1]
            http_first = not diagnostic and ((j in (1, 2)) != (scale == "large"))
            for api in APIS[:: (-1 if http_first else 1)]:
                order = ids[::-1] if api == "http" and not diagnostic else ids
                for pos, arm in enumerate(order):
                    yield dict(
                        tag=f"{scale}-{b + 1:02d}-{api}-{arm}",
                        scale=scale,
                        api=api,
                        arm=arm,
                        block=b,
                        position=pos,
                    )


def read_trace(path, order, refs, arm, diagnostic):
    lines = [line for line in path.read_text().splitlines() if any(tag in line for tag in TAGS)]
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
        fields = dict(pairs)
        assert len(fields) == len(pairs)
        return fields

    decoded = json.loads(encoded, object_pairs_hook=unique)
    assert sorted(decoded["head"]["vars"]) == ["o", "p", "s"]

    def triple(row):
        assert set(row) == {"s", "p", "o"}
        assert all(x["type"] == "uri" and set(x) == {"type", "value"} for x in row.values())
        return " ".join("<" + row[k]["value"] + ">" for k in "spo") + " ."

    assert sorted(expected) == sorted(map(triple, decoded["results"]["bindings"]))
