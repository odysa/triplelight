"""Pin the software and controls used to restore the two independent experiments."""

from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
PINS = "d9d7bce7c91e9001c7ee740704c7e909c46f447d466403b12541340a7ba59e89"
ARQ = "25f35e0b1b28a0673b04957def9126469a1f03104af76977e338553a333b8f1e"


def require(ok, name):
    if not ok:
        raise ValueError(name)


def digest(data):
    return sha256(data).hexdigest()


def pinned(path, expected):
    require(path.is_file() and not path.is_symlink(), "file type " + path.name)
    raw = path.read_bytes()
    require(digest(raw) == expected, "hash of " + path.name)
    return raw


def paths(cli):
    cli.add_argument("pair", choices=("EJ", "EM"))
    cli.add_argument("--results", type=Path, default=HERE.parent, help="parent of sibling packets")
    cli.add_argument("--kits", type=Path, help="optional pre-restored EJ and EM root")


def bind(args, tmp):
    require("protocol" not in sys.modules, "isolated driver required")
    pair = args.pair
    pins = json.loads(pinned(HERE / "pins.json", PINS))
    results = args.results.resolve()
    packets = {}
    for short, files in pins["files"].items():
        root = packets[short] = results / ("path-union-" + short)
        for name, expected in files.items():
            pinned(root / name, expected)
    trial, strict = packets["probes-trial-01"], packets["strict-01"]
    identity = json.loads((trial / "identity.json").read_bytes())
    plan = identity["studies"][pair] | pins["sessions"][pair]
    kit_root = args.kits
    if kit_root is None:
        kit_root = tmp / "kits"
        runpy.run_path(str(trial / "restore.py"))["restore"](results, kit_root)
    kit = (kit_root / pair).resolve()
    manifest = pinned(kit / "SHA256SUMS", plan["kit"])
    names = {"SHA256SUMS"}
    for line in manifest.decode().splitlines():
        expected, name = line.split("  ")
        pinned(kit / name, expected)
        names.add(name)
    require({f.relative_to(kit).as_posix() for f in kit.rglob("*") if not f.is_dir()} == names,
            "unexpected driver file")

    # Check the imports from each sibling before using the archived replay code.
    age = packets["age-01"]
    sys.path[:0] = [str(kit), str(age), str(strict), str(packets["https-01"])]
    import protocol as p
    import capture
    import reference
    import replay
    import extract
    import metrics
    import validate
    import analysis
    require(p.HERE == kit and replay.p is p and capture.HERE == age and reference.HERE == strict
            and Path(validate.__file__).parent == packets["https-01"], "driver routing")
    return SimpleNamespace(pair=pair, plan=plan, pins=plan, p=p, identity=identity, packets=packets,
                           kit=kit, reference=reference, replay=replay, extractor=extract,
                           measures=vars(metrics), metrics=metrics, validate=validate, analysis=analysis,
                           arq=json.loads((strict / "summary.json").read_bytes())["profiles"])


def portable(p, bins):
    from binding_io import portable as layout
    return layout(p, bins)


def check_source(b, meta):
    hist = meta["provenance"]
    require(hist["base"] == b.identity["base"] and hist["incremental"] == b.plan["incremental"],
            "paired patch")
    require(set(hist["sources"]) == set(hist["cumulative"]) == set(b.pair)
            and len(hist["histories"]) == 2, "paired source identities")
    for arm, row in zip(b.pair, hist["histories"], strict=True):
        variant = b.identity["variants"][arm]
        require(row["sha"] == hist["cumulative"][arm] == variant["patch_sha256"]
                and row["bytes"] == variant["patch_bytes"], "cumulative diff")
        require(hist["sources"][arm]["sha"] == b.p.sha(b.kit / (arm + ".sha256"))
                == variant["overlay_sha256"], "source inventory")
        require(meta["binaries"][arm.lower()] == b.identity["releases"][arm]["binaries"],
                "executable digests")
    require(all(meta[k] == b.plan[k] for k in ("kit", "seal", "receipt", "report", "version")),
            "campaign commitments")
    for field in ("plan", "portable"):
        require({k: v[field] for k, v in meta["profiles"].items()} == b.plan[field], field)
    for profile, spec in meta["profiles"].items():
        reference = b.arq[profile]["mapped" if profile == b.plan["profile"] else "direct"]
        require(all(spec[k] == reference[k] for k in ("graph", "cases", "triples")), "strict fixture")


def read(b):
    folder = HERE / b.pair
    meta = b.p.read(pinned(folder / "record.json", b.plan["record"]))
    check_source(b, meta)
    data = b.reference.archive(folder / "readings.json.xz", meta["readings"])
    require(digest(b.p.wire(data["report"])) == meta["report"]
            and digest(b.p.wire(data["acquisition"])) == meta["receipt"], "acquisition integrity")
    return meta, data
