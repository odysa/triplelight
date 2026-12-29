"""Bind each independent HTTPS crossover to its exact driver, plans, sources and strict references."""

from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
PAIRS = ("KG", "GH", "GE")
PINS = "bbb761645514955719b4dee5913e411539d2282fcfe8b5ea2a1231ee0cdd320c"
RESTORE = "1c7ecf0c0b6220ef7a1725047a7d12f8a737d290a95b0605dfc137ca0e27da60"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def pinned(path, expected):
    require(path.is_file() and not path.is_symlink(), "file type for " + path.name)
    raw = path.read_bytes()
    require(digest(raw) == expected, "digest of " + path.name)
    return raw


def paths(parser):
    parser.add_argument("pair", choices=PAIRS)
    parser.add_argument("--results", type=Path, default=HERE.parent, help="parent of all sibling packets")
    parser.add_argument("--kits", type=Path, help="optional existing root with KG, GH and GE drivers")


def bind(args, tmp):
    pair = args.pair
    require("protocol" not in sys.modules, "one driver per interpreter")
    pins = json.loads(pinned(HERE / "pins.json", PINS))
    results = args.results.resolve()
    packets = {}
    for short, files in pins["files"].items():
        root = packets[short] = results / ("path-union-" + short)
        for name, expected in files.items():
            pinned(root / name, expected)
    strict, age = packets["strict-01"], packets["age-01"]
    plan = json.loads((strict / "planned.json").read_bytes())[pair]
    kit_root = args.kits
    if kit_root is None:
        script = results / "path-union-https-trial-01/restore.py"
        pinned(script, RESTORE)
        kit_root = tmp / "kits"
        runpy.run_path(str(script))["restore"](results, kit_root)
    kit = (kit_root / pair).resolve()
    manifest = pinned(kit / "SHA256SUMS", plan["kit"])
    for entry in manifest.decode().splitlines():
        h, name = entry.split("  ")
        pinned(kit / name, h)
    # Isolate the original worker, answer and metrics modules in this interpreter.
    sys.path[:0] = [str(kit), str(age), str(strict)]
    import protocol as p
    import capture
    import reference
    import replay
    import extract
    require(p.HERE == kit and capture.HERE == age and reference.HERE == strict and replay.p is p,
            "wrong analysis modules")
    metrics_root = packets["gabow-01"] if pair == "KG" else age
    funcs = runpy.run_path(str(metrics_root / "metrics.py"))
    return SimpleNamespace(pair=pair, pins=pins["sessions"][pair], plan=plan, kit=kit, packets=packets,
                           p=p, replay=replay, reference=reference, extractor=extract, measures=funcs,
                           arq=json.loads((strict / "summary.json").read_bytes())["profiles"])


def portable(p, bins):
    return {build: {api: dict(path=build + "/" + program, sha=hashes[api])
                    for api, program in p.APIS.items()} for build, hashes in bins.items()}


def check_source(b, meta):
    history = meta["provenance"]
    root = b.packets["gabow-01"] if b.pair == "KG" else b.packets["age-01"] / b.pair
    initial = json.loads((root / "record.json").read_bytes())
    require(initial["seal"] == b.plan["old_registration"] and initial["kit"] == b.plan["old_kit"],
            "predecessor identity")
    require(all(initial[k] == meta[k] for k in ("binaries", "provenance", "version")),
            "executable or source changed")
    source = "gabow-source-01" if b.pair == "KG" else "age-source-01"
    identity = json.loads((b.packets[source] / "identity.json").read_bytes())
    require(history["base"] == identity["base"], "source revision")
    for i, arm in enumerate(b.pair):
        current = identity["variants"][arm]
        require(history["cumulative"][arm] == current["patch_sha256"]
                and history["sources"][arm]["sha"] == current["overlay_sha256"]
                and b.p.sha(b.kit / (arm + ".sha256")) == current["overlay_sha256"], "source binding")
        if b.pair != "KG":
            release = identity["releases"][arm]
            require(meta["binaries"][arm.lower()] == release["binaries"]
                    and history["histories"][3 + i]["sha"] == release["sha256"], "build binding")
    require(meta["seal"] == b.plan["predicted_registration"] and meta["kit"] == b.plan["kit"]
            and meta["receipt"] == b.pins["receipt"] and meta["report"] == b.pins["report"], "study pins")
    registration = json.loads((b.packets["https-trial-01"] / "registrations.json").read_bytes())[b.pair]
    require(all(meta[k] == registration[k] for k in ("report", "receipt", "seal"))
            and registration["plan"] == b.plan["predicted_pins"]
            and registration["portable"] == {k: v["portable"] for k, v in meta["profiles"].items()},
            "recovered registration")
    for profile, spec in meta["profiles"].items():
        require(spec["plan"] == b.plan["predicted_pins"][profile], "predicted plan")
        variant = "mapped" if profile == b.plan["profile"] else "direct"
        reference = b.arq[profile][variant]
        require(all(spec[k] == reference[k] for k in ("graph", "cases", "triples")), "strict fixture")


def read(b):
    folder = HERE / b.pair
    meta = b.p.read(pinned(folder / "record.json", b.pins["record"]))
    check_source(b, meta)
    data = b.reference.archive(folder / "readings.json.xz", meta["readings"])
    require(digest(b.p.wire(data["report"])) == meta["report"]
            and digest(b.p.wire(data["acquisition"])) == meta["receipt"], "archive commitments")
    return meta, data
