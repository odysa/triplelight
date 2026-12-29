"""Frozen campaign manifests, sibling contracts and portable records."""

from hashlib import sha256
import json
import lzma
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "path-union-age-source-01"
TRIAL = HERE.parent / "path-union-age-trial-01"

IDENTITY = "9871116e5676fdb53c843265f4a631607056b2fe7024790cc241c83dcaf25590"
PLANS = "710b25ecdc194c0a27a58270acdf15fbae6da0de24c68d5a05d18c4a63e3fb01"
RESTORE = "40adb8372c1c8de21c0e655700b8c47db59f74165dbb209c835c0b5b790f64ad"
AUDIT = "0f70203746d6043db6d72d044f5738da2197ec205bd2b9316f1a5a54e1e43a35"
PINS = {
    "H": dict(
        kit="a54e47a5b16e484718cc20bc8139afb328e215669ec60e715d3d431a14e6468c",
        seal="e2cf8b177521ec9879008a9ac2b1f9ca2ebe54edc57af482d9893c5c43246da0",
        receipt="b1ca5f2f24e2fd0322f6ea28dbccd5d6d4e88cee5d29a2d52321eb289cd76c52",
        report="cfb6fad08110af59f348179cebf25aeeb96b1b3cdb79a37ad7e9d288baebc585",
        record="00a041f4a708039adcb8ba4b140ef38eea2e2ca719e091dc1654798a8e54023e",
        endpoint="27a4067b80bcfd4e8124f6730d316530bfd0be33a2f21d92e49d1e4b3e7f2651",
    ),
    "E": dict(
        kit="bfc51cff42e065f0c1f908351222ecb0317316e7d785af7bed3eb5eed3658927",
        seal="dd160c147fb199d614fe614a3ad2c2c47a67233e24642c4942d6b30c8834998e",
        receipt="231377bd1ce6715e08b3ccfd4cb2286367e8598de4f4fc394d261881c679b9d3",
        report="4e2753a3d11c01e0910db011a0f5b590038e0e9c83a153753ff8387e32c73787",
        record="260fe3f87657c91c6f071adb515f94712779f30a26320744f861063a82216a0a",
        endpoint="f010d6a0adb995b25046c7be318f55e6c38c1ff3710840d14e1b4c21aceb60a5",
    ),
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def pinned(path, expected):
    require(path.is_file() and not path.is_symlink(), "file type")
    raw = path.read_bytes()
    require(digest(raw) == expected, "digest mismatch for " + path.name)
    return raw


def load(trial, candidate, destination):
    # The original drivers use unqualified imports. Run one per interpreter.
    require("protocol" not in sys.modules, "use a fresh interpreter for each campaign")
    script = trial / "restore.py"
    pinned(script, RESTORE)
    runpy.run_path(str(script))["restore"](candidate, destination)
    manifest = pinned(destination / "SHA256SUMS", PINS[candidate]["kit"])
    for entry in manifest.decode().splitlines():
        checksum, name = entry.split("  ")
        pinned(destination / name, checksum)
    sys.path.insert(0, str(destination))
    import protocol
    require(protocol.TRIAL == candidate, "candidate binding")
    return protocol


def portable_bins(p, binaries):
    # Relative placeholders keep machine paths out of the portable plan.
    return {build: {api: {"path": build + "/" + label, "sha": binaries[build][api]}
                    for api, label in p.APIS.items()} for build in p.PAIR.lower()}


def decompress(blob):
    reader = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=16 << 20)
    raw = reader.decompress(blob, (4 << 20) + 1)
    require(len(raw) <= 4 << 20 and reader.eof and not reader.unused_data, "capture archive framing")
    return raw


def read(p):
    pins = PINS[p.TRIAL]
    folder = HERE / p.PAIR
    meta = p.read(pinned(folder / "record.json", pins["record"]))
    require(all(meta[k] == pins[k] for k in ("seal", "receipt", "report", "kit")), "archival pins")
    raw = decompress((folder / "readings.json.xz").read_bytes())
    require(meta["readings"] == digest(raw), "readings commitment")
    data = p.read(raw)
    require(digest(p.wire(data["acquisition"])) == meta["receipt"]
            and digest(p.wire(data["report"])) == meta["report"], "original report or receipt")
    return meta, data


def plans(p, trial, meta):
    plan = json.loads(pinned(trial / "plans.json", PLANS))
    pair = plan[p.TRIAL]
    require(meta["binaries"] == {a: plan["programs"][a] for a in p.PAIR.lower()}
            and pair["registration_sha256"] == meta["seal"]
            and pair["pins"] == {k: v["plan"] for k, v in meta["profiles"].items()}
            and pair["portable"] == {k: v["portable"] for k, v in meta["profiles"].items()},
            "trial reconstruction")


def endpoint(p, trial, report):
    folder = trial / "endpoint"
    script = folder / "audit.py"
    pinned(script, AUDIT)
    audit = runpy.run_path(str(script))
    predictions, corrected, detail = audit["costs"](p.HERE)
    check = audit["check"](report, p.TRIAL, predictions, corrected)
    require(not check["posthoc_misses"] and len(check["preregistered_misses"]) == 8,
            "endpoint forecast residuals")
    pins = PINS[p.TRIAL]
    record = dict(candidate=p.TRIAL, report_sha256=pins["report"], differences=detail, **check)
    require(p.wire(record) == pinned(folder / (p.TRIAL + ".json"), pins["endpoint"]), "endpoint diagnosis")
    return corrected


def sources(p, source, meta, receipt):
    root = json.loads(pinned(source / "identity.json", IDENTITY))
    study = root["studies"][p.TRIAL]
    history = meta["provenance"]
    require(history["base"] == root["base"] and history["incremental"] == study["incremental"]
            == root["deltas"]["G-to-" + p.TRIAL]["sha256"], "base or increment")
    require(study["version"] == meta["version"] and study["kit"] == p.manifest()
            and study["kit_sha256"] == meta["kit"] and study["profiles"] == list(p.PROFILE)
            and study["pins"] == {key: row["plan"] for key, row in meta["profiles"].items()},
            "driver or plan binding")
    require(study["registration_sha256"] == meta["seal"] and study["acquisition_sha256"] == meta["receipt"]
            and study["captures"] == receipt["captures"], "registration or receipt")
    records = history["histories"]
    require(len(records) == 5 and records[2]["sha"] == root["gabow"]["identity.json"]
            and records[2]["g_source_sha256"] == root["variants"]["G"]["source_sha256"], "Gabow baseline")
    require(set(meta["binaries"]) == set(p.PAIR.lower()), "build labels")
    for i, arm in enumerate(p.PAIR):
        variant, release = root["variants"][arm], root["releases"][arm]
        require(records[i] == dict(bytes=variant["patch_bytes"], sha=variant["patch_sha256"])
                and history["cumulative"][arm] == variant["patch_sha256"], "cumulative patch")
        require(history["sources"][arm] == dict(checked="twenty_files", sha=variant["overlay_sha256"])
                and p.sha(p.HERE / (arm + ".sha256")) == variant["overlay_sha256"], "overlay")
        require(meta["binaries"][arm.lower()] == release["binaries"]
                and records[3 + i]["sha"] == release["sha256"], "release or binary")
