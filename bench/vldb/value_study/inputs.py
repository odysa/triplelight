"""Bind the local ARQ answers, fixture and releases before either timed arm."""
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from run_queries import canonical, server as server  # noqa: E402
from workload import SUITES  # noqa: E402

CAPTURED = {"bsbm-pc28500": "bsbm", "bsbm100m": "bsbm100q",
            "watdiv-sf100": "watdiv", "lubm100": "lubm"}
FIXTURES = {"bsbm": "bsbm", "bi11": "bsbm", "watdiv": "watdiv", "lubm": "lubm"}
# Only the main arm uses the control release. All other contrasts hold the
# executable fixed, including the candidate with both experiments off.
ARMS = {
    "main": (False, ""),
    "plain": (False, ""),
    "inline": (True, ""),
    "adaptive": (False, "all"),
    "adaptive-inline": (True, "all"),
    "stratified": (False, "stratified"),
    "stratified-inline": (True, "stratified"),
    "source": ("source", ""),
    "stratified-source": ("source", "stratified"),
    "source-stream": ("source", "stratified"),
    "source-bitmap": ("source", "stratified"),
    "source-auto": ("source", "stratified"),
    "source-no-range": ("source", "stratified"),
}
POLICY = {"source-stream": "sip=stream", "source-bitmap": "sip=bitmap",
          "source-auto": "sip=auto", "source-no-range": "range=off"}
# The first four builds form a 2x2 factorial. Later arms vary only
# one physical read or storage choice relative to dense-radix.
DENSE = {"TL_SOURCE_DENSE": "1"}
RADIX = {"TL_RADIX_PREFIX": "1"}
BOTH = DENSE | RADIX
BUILD = {
    "source-dense": DENSE, "source-radix": RADIX, "dense-radix": BOTH,
    "dense-radix-share": BOTH | {"TL_SHARED_POS": "share"},
    "dense-radix-transpose": BOTH | {"TL_SHARED_POS": "transpose"},
}
for bp in ("0", "400"):
    BUILD["reverse-" + bp] = BUILD["dense-radix-share"] | {
        "TL_POS_OUTPUT": "stream", "TL_POS_REVERSE_BP": bp, "TL_POS_OUTPUT_TRACE": "1",
    }
for sip in ("stream", "bitmap", "auto"):
    for stem in ("dense-radix", "dense-radix-share"):
        name = stem + "-" + sip
        BUILD[name] = BUILD[stem]
        POLICY[name] = "sip=" + sip
ARMS.update(dict.fromkeys(BUILD, ("source", "stratified")))
MODES = ("http", "owned", "ids")


def pos_magic(arm):
    if BUILD.get(arm, {}).get("TL_SHARED_POS") == "share":
        return "RDFPOS03"
    return {"": "RDFIDX05", "all": "RDFIDX06", "stratified": "RDFIDX07"}[ARMS[arm][1]]


def digest(body):
    return hashlib.sha256(body).hexdigest()


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sysctl(key):
    return subprocess.check_output(["sysctl", "-n", key], text=True).strip()


def boot():
    session = (sysctl("kern.bootsessionuuid") if sys.platform == "darwin" else
               Path("/proc/sys/kernel/random/boot_id").read_text().strip())
    return digest(session.encode())


def host():
    if sys.platform == "darwin":
        brand = sysctl("machdep.cpu.brand_string")
    else:
        brand = next((s.split(":", 1)[1].strip() for s in Path("/proc/cpuinfo").read_text().splitlines()
                      if s.startswith("model name")), platform.processor())
    return dict(boot=boot(), arch=platform.machine(), system=platform.system(),
                kernel=platform.release(), python=platform.python_version(), cpu=brand,
                cpu_count=os.cpu_count(), ram=os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"))


def clean_env(threads):
    for key in tuple(os.environ):
        if key.startswith(("TRIPLELIGHT_", "TL_", "RAYON_", "BENCH_")):
            del os.environ[key]
    os.environ.update(RAYON_NUM_THREADS=str(threads), TRIPLELIGHT_HOST="127.0.0.1",
                      NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")


def texts(suite):
    if suite in CAPTURED:
        return {p.stem: p.read_text() for p in sorted((ROOT.parent / CAPTURED[suite]).glob("*.rq"))}
    return dict(SUITES[FIXTURES[suite]][1])


def references(root, suite, queries, path):
    # ArqAnswers records each result length before the next request. Also
    # support the sp2/Sp2Reference.java single-line wire protocol.
    base = root / ("jena-" + suite)
    log = root / (suite + ".jena.log")
    sizes, unique = {}, None
    if log.exists():
        first, *rest = log.read_text().splitlines()
        if first.split()[0] != "ready":
            raise ValueError("ARQ did not load")
        unique = int(first.split()[1])
        for line in rest:
            key, status, _, size = line.split()
            if key in sizes or key not in queries:
                raise ValueError("extra or repeated reference")
            sizes[key] = status, int(size)
    result = {}
    for key, text in queries.items():
        (path / (key + ".rq")).write_text(text)
        entry = dict(query=digest(text.encode()), ordered="ORDER BY" in text.upper())
        if log.exists():
            status, n = sizes.get(key, ("missing", 0))
        elif (base / (key + ".status")).is_file():
            status, _, _, size = (base / (key + ".status")).read_text().split()
            n = int(size)
        else:
            status, n = "missing", 0
        entry["status"] = status
        if status == "ok":
            body = (base / (key + ".json")).read_bytes()
            if len(body) != n:
                raise ValueError("truncated ARQ result")
            entry.update(wire=digest(body), typed=canonical(body, entry["ordered"]))
            if entry["ordered"]:
                entry["bag"] = canonical(body, False)
        result[key] = entry
    return result, unique


def fingerprint(release, commit):
    return dict(commit=commit, server=sha(release / "triplelight"),
                embedded=sha(release / "examples" / "embedded_bench"))


def identities(path, args, queries):
    src = args.data / (args.suite + ".nt")
    refs, unique = references(args.data, args.suite, queries, path)
    lines = int(subprocess.check_output(["wc", "-l", str(src)], text=True).split()[0])
    return dict(version=4, build_env={a: BUILD.get(a, {}) for a in args.arms},
                policy={a: POLICY.get(a) for a in args.arms}, host=host(), suite=args.suite, lines=lines, source=sha(src),
                source_bytes=src.stat().st_size, distinct=unique, references=refs,
                main=fingerprint(args.main, args.base), candidate=fingerprint(args.candidate, args.head),
                threads=args.threads, build_mib=args.memory, cache_mib=6144, timeout_s=180,
                batch_timeout_s=args.timeout, modes=args.modes, warm=args.warm, trials=args.trials,
                arms=args.arms, plan={a: ARMS[a] for a in args.arms})


def save(path, entry):
    temp = path.with_suffix(".pending")
    temp.write_text(json.dumps(entry, sort_keys=True, indent=2, allow_nan=False) + "\n")
    temp.replace(path)
