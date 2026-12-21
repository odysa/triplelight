"""Serial factorial builds on one executable. Decode and verify after all loads of a graph."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
import time
import traceback

from geometry import graph
from layout_reader import inspect
from retain import FROZEN, RELEASES, Guard, digest, executable, ingest, policy, registered, require, save
from collect import boot
from local_meter import RESERVE, STOP
from protocol import PUBLISHED


SWITCHES = {
    "A": ("TL_ADAPTIVE",),
    "S": ("TL_SHARED_POS", "TL_POS_CALL_BYTES"),
    "T": ("TL_TERM_PACK",),
    "R": ("TL_BUILD_RUNS",),
}
MATRIX = tuple("".join(k for i, k in enumerate(SWITCHES) if bits & (1 << i)) or "base" for bits in range(16))
EXTRA = tuple(base + suffix for base in ("TR", "ATR") for suffix in ("-scatter", "-free", "-zero"))
ADMIT = RESERVE + (1 << 30)


class BuildGuard(Guard):
    """For one native builder and a small deduplicated local verification cache."""

    def __init__(self, root):
        super().__init__(root, continuing=True)
        require(self.metrics["free_min"] >= ADMIT, "insufficient native loader workspace")


def flags(name):
    require(name in MATRIX + EXTRA, "unknown layout")
    base, _, other = name.partition("-")
    settings = policy()["build"]
    result = {key: settings[key] for k, keys in SWITCHES.items() if k in base for key in keys}
    if other:
        result["TL_SHARED_POS"] = "transpose" if other == "scatter" else "share"
        if other == "zero":
            result["TL_POS_CALL_BYTES"] = "0"
    return result


def order(scale):
    arms = sorted(MATRIX, key=lambda k: sha256(("YAGO/6/" + k).encode()).digest()) + list(EXTRA)
    return arms if scale == "compact" else arms[::-1]


def contract():
    return dict(format="yago-layout-v1", release=RELEASES["candidate"], targets=FROZEN, admission=ADMIT,
                stop=STOP, controls={k: flags(k) for k in MATRIX + EXTRA})


def freeze(db, cache, snapshot):
    """Retain private immutable links only until this graph's independent verification finishes."""
    for name, item in snapshot.items():
        dest = cache / item["sha256"]
        if not dest.exists():
            os.link(db / name, dest)
        require(digest(dest) == item["sha256"], "file changed during capture")


def verify(cache, words, target, events):
    verified = {}
    for event in events:
        if event["status"] != "ok":
            continue
        snapshot = event["metrics"]["snapshot"]
        with TemporaryDirectory(dir=cache) as directory:
            db = Path(directory)
            for name, item in snapshot.items():
                os.link(cache / item["sha256"], db / name)
            inspect(db, snapshot, words, target, verified)
    return verified


def stage(args, binary, scale, cache, start_boot):
    logs = args.output / scale
    logs.mkdir()
    nt = args.panel / f"{scale}.nt"
    info = registered(scale)[0]
    records = []
    for name in order(scale):
        receipt = logs / name
        receipt.mkdir()
        metrics = {}
        event = dict(arm=name, metrics=metrics, start_ns=time.time_ns())
        try:
            require(boot() == start_boot and digest(nt) == info["nt"], "changed graph or boot")
            with TemporaryDirectory(dir=cache) as directory:
                db = ingest(binary, nt, Path(directory), receipt, flags(name), metrics, meter=BuildGuard)
                freeze(db, cache, metrics["snapshot"])
            event["status"] = "ok"
        except Exception as exc:
            (receipt / "build.error").write_text(traceback.format_exc())
            event["status"] = type(exc).__name__
        event["end_ns"] = time.time_ns()
        log = receipt / "build.log"
        if log.exists():
            event["build_log_sha256"] = digest(log)
        records.append(event)
        save(receipt / "metrics.json", event)
        print(scale, name, event["status"], metrics.get("store", {}).get("logical"), flush=True)
    words, target = graph(args.panel, scale, args.packets)
    verified = verify(cache, words, target, records)
    primary = args.terms / scale
    exports = {name: json.loads((primary / f"{name}.json").read_bytes()) for name in ("native", "receipt")}
    for file in ("MANIFEST", "dictionary.unified"):
        expected = exports["receipt"]["snapshot"][file]["sha256"]
        require(digest(primary / "terms" / file) == expected, "different retained terms")
    return dict(builds=records, target=target, files=verified, export=exports)


def run(args):
    binary = executable(args.release, RELEASES["candidate"])
    args.output.mkdir(mode=0o700)
    data = dict(contract(), platform=platform.platform(), binary=digest(binary), boot=boot(),
                start_ns=time.time_ns(), panels={}, source=digest(Path(__file__)),
                http_panel=digest(PUBLISHED / "summary.json"))
    for scale in FROZEN:
        with TemporaryDirectory(dir=args.output) as directory:
            panel = stage(args, binary, scale, Path(directory), data["boot"])
            save(args.output / scale / "panel.json", panel)
            data["panels"][scale] = panel
    require(digest(binary) == data["binary"] and boot() == data["boot"], "changed build inputs")
    data["end_ns"] = time.time_ns()
    save(args.output / "ledger.json", data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("panel", "packets", "release", "terms", "output"):
        parser.add_argument(name, type=lambda path: Path(path).resolve())
    run(parser.parse_args())
