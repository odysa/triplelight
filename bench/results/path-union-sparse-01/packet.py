"""Authenticate the two sparse registrations, immutable offline solvers and answer packets."""

from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
DATA = HERE / "evidence"
sys.path[:0] = [str(DATA / "independent"), str(DATA / "producer")]

import check as reference
import captures as captures

# The pinned duplicate generator must resolve beside the independent oracle.
import suite
import protocol
import report as report
from truth import digest, file_hash, need, parse, wire

FINAL = {
    "01": "d71abe212b00a608ce2eed8dd64be927fbed666ee3ece2b36c1d7c62bd3b0e6a",
    "02": "a36372885a7bbba1906089dd7ef1e8643df8872a0b0a3b03a36007ec445a3eff",
}
KITS = {
    "producer": "ce9ba6cc7b07bc768f0e9496de3e0adddff402cc1d348e5ffa36902e0e64f099",
    "independent": "17bb8e7864bd6a40ed8116777e083bbad1f90be680c253dc38aaee293c213dac",
}
PATCH = "4f31daf7f354229c852ee4994a7923cf1d2b93248f67baf3a9171c47c3d8a935"
SOURCE = "56aed4f22553ad77f81120b6d0099081433c3abaaa80aa86405f8151cc0dfbe3"
INDEX = {
    "01": "cc002e3da348570745a3bcd12c185a1f450ae0ab69218e184f4b2d81afe794db",
    "02": "a9e1a7df72ac4d5791843468f311eb6fde60a5b90e8016ce44784c43d0c39918",
}
OBSERVATIONS = "32e89482b06a90d688e2cf6e940116b4889cc4dfa4091cc6dcbe825c5a026608"


def pinned(path, expected):
    need(
        path.is_file() and not path.is_symlink() and file_hash(path) == expected,
        "unverified " + path.name,
    )
    return path


def listing(path, expected):
    manifest = {}
    for line in pinned(path, expected).read_text("ascii").splitlines():
        h, k = line.split("  ", 1)
        need(re.fullmatch("[a-f0-9]{64}", h) and k not in manifest, "manifest entry")
        need(
            str(Path(k)) == k and not Path(k).is_absolute() and ".." not in Path(k).parts, "manifest path"
        )
        manifest[k] = h
    return manifest


def verify_kit():
    need(Path(suite.__file__).resolve() == DATA / "independent/suite.py", "wrong suite")
    for name, h in KITS.items():
        kit = DATA / name
        for key, code in listing(kit / "SHA256SUMS", h).items():
            pinned(kit / key, code)
    producer = DATA / "producer"
    pinned(producer / "SOURCE.sha256", SOURCE)
    need((producer / "PATCH.sha256").read_text("ascii") == PATCH + "  treatment.diff\n", "patch")
    return reference.verify_kit(protocol.manifest(), KITS["producer"], producer)


def anchors(root, key):
    final = listing(root / f"VERIFIED{key}", FINAL[key])
    pre = listing(root / f"PRE{key}", final[f"PRE{key}"])
    packet = root / f"truth{key}"
    seals = listing(packet / "SHA256SUMS", final[f"truth{key}/SHA256SUMS"])
    need(
        tuple(seals) == tuple(name + ".json.gz" for name in reference.roster(key == "02")),
        "archive roster",
    )
    for name, h in seals.items():
        pinned(packet / name, h)
    main = root / f"matrix{key}" / "report.json"
    recorded = reference.one(pinned(main, final[f"matrix{key}/report.json"]))
    need(
        recorded["uniform_recorded_host"] is True
        and recorded["seal"] == pre[f"matrix{key}/registration.json"],
        "study report",
    )
    return pre, final, recorded


def provenance(key, bindings):
    pre, final, recorded = anchors(DATA, key)
    other = key == "02"
    index = reference.registration_index(DATA / f"matrix{key}" / "registration.json", INDEX[key], other)
    need(index["kit"] == KITS["producer"], "kit")
    preflight = reference.preflight(adversary=other)
    preflight.update(bindings=bindings, kit=index["kit"])
    import model

    graph_checks = (str(model.report()) + "\n").encode()
    name = "02" if other else ""
    for version in ("3.12", "3.14"):
        need(pre[f"preflight{name}-python{version}.json"] == digest(wire(preflight)), "graph or witness")
        need(
            pre[f"preflight{name}-bounds-python{version}.json"]
            == digest(wire(reference.challenges.budget())),
            "bounds",
        )
        need(pre[f"preflight{name}-model-python{version}.txt"] == digest(graph_checks), "model")
        for method in ("bound", "free"):
            need(
                final[f"replay{name}-{method}-python{version}.json"] == final[f"truth{key}.json"],
                "replay mismatch",
            )
            need(final[f"replay{name}-{method}-python{version}.err"] == digest(b""), "replay stderr")
    # The two incomplete invocations have empty stdout and an error commitment.
    need(
        final[f"replay{name}-python3.12.json"] == digest(b"")
        and final[f"replay{name}-python3.12.err"] != digest(b""),
        "replay incident",
    )
    return index, recorded["profiles"], final[f"truth{key}.json"]


def receipt(key, name):
    raw = reference.compressed(DATA / f"truth{key}" / (name + ".json.gz"))
    packet = parse(raw)
    need(raw == wire(packet), "noncanonical answers")
    return packet


def stable_hash(obj):
    # The historical geometric mean comes from the platform math library.
    # Preserve every integer, block ratio and count, and eight places on means.
    def stable(x):
        if isinstance(x, dict):
            return {k: format(v, ".8f") if k == "gm" else stable(v) for k, v in x.items()}
        if isinstance(x, list):
            return list(map(stable, x))
        return x

    return digest(wire(stable(obj)))


def observations():
    data = reference.compressed(DATA / "measurements.json.gz", 1 << 20)
    need(digest(data) == OBSERVATIONS, "clock digest")
    return parse(data)
