"""Serial, same-boot SP²Bench diagnostic. Preserve warmups and every assigned status."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from prepare import CASES, digest, require
from runtime import Guarded, Measured, Receipt, controls, options, storage
from worker import worker_env


PINS = {"main": "3264a0346427baeb207b65ff92efc4a4353affb6",
        "system": "55fd50c1e349afde8d337f4d089cff0f5493d42e"}
POLICY = "92c30ff07eb84c1937552f11475d077c91842e78e1bb545f41e8b95729da1640"
BINS = {"ids": "wdbench-ids", "owned": "wdbench-owned", "http": "triplelight"}
FLAGS = ["--build-external", "--orders=4", "--parallel-load=1", "--build-memory-mb=128"]
TIMEOUT = 3


def release(name, folder, *, pin=None, http_only=False):
    revision = (folder / "revision").read_text().strip()
    require(revision == (PINS[name] if pin is None else pin), "unexpected release revision")
    manifest = [line.split() for line in (folder / "checksums").read_text().splitlines()]
    files = {}
    names = [BINS["http"]] if http_only else list(BINS.values())
    for item in ("revision", *names):
        value = digest(folder / item)
        require([h for h, f in manifest if f == item] == [value], "release checksum mismatch")
        files[item] = value
    return dict(revision=revision, files=files)


def probe(root, name):
    folder = root / name
    meta = json.loads((folder / "probe.json").read_text())
    binary = folder / "target/release/sp2-ask"
    require(meta["revision"] == PINS[name] and meta["binary"] == digest(binary)
            and meta["helper"] == digest(Path(__file__).with_name("ask.rs")), "wrong Boolean worker")
    return binary, meta


def blocks(ask=False):
    for number, label in enumerate(("main", "system", "system", "main")):
        step = 1 if number < 2 else -1
        schedule = [(phase, query) for phase in ("prime", "repeat") for query in CASES[::step]]
        if ask:
            yield number, label, ["ask"], [(p, q) for p, q in schedule if q.startswith("q12")]
        else:
            yield number, label, list(BINS)[::step], schedule


def query_args(count, store, flags):
    mapping = {"crj": "TL_CRJ", "frame": "TL_CRJ_FRAME", "factor": "TL_CRJ_FACTOR",
               "sweep": "TL_CRJ_SWEEP", "repr_intersect": "TL_REPR_INTERSECT",
               "factor_count": "TL_FACTOR_COUNT"}
    args = options(count, TIMEOUT, store=store, **{k: flags.get(v) for k, v in mapping.items()})
    actual = {k: v for k, v in worker_env(args).items() if k.startswith(("TL_", "TRIPLELIGHT_"))}
    require(actual == flags, "unexpected query controls")
    return args


def build(ledger, folder, store, flags, **label):
    binary = folder / "triplelight"
    with controls(flags):
        command = [binary, "build-disk", ledger.scale / "graph.nt", store, *FLAGS]
        timing = storage.measure_build(label["engine"], command, store, 5)
    files = storage.store_files(store, 4)
    for name, stamp in files.items():
        with (store / name).open("rb") as handle:
            stamp["magic"] = handle.read(8).hex()
    ledger.save("build", files=files, allocated_bytes=storage.allocated_bytes(store), **timing, **label)
    with controls({}):
        check = storage.measure(label["engine"], [binary, "verify", store])
    ledger.save("verify", **check, **label)
    return {key: value["sha256"] for key, value in files.items()}


def run(args):
    folders = {"main": args.main, "system": args.system}
    versions = {key: release(key, path) for key, path in folders.items()}
    path = Path(__file__).with_name("policy.json")
    require(digest(path) == POLICY, "policy changed")
    policy = json.loads(path.read_text())
    boot = storage.boot_id()
    ledger = Receipt(args.scale, args.output)
    limits = ledger.args(TIMEOUT)
    guarded = ledger.graph["scale"] == 1_000_000
    if guarded:
        limits.scratch_limit = 64 << 20
    ledger.save("contract", releases=versions, policy=policy, policy_sha256=POLICY, flags=FLAGS,
                limits=vars(limits), rayon_threads=1, sample_ms=5)
    if args.ask:
        ledger.save("probes", probes={name: probe(args.ask, name)[1] for name in PINS})
    for block, name, modes, schedule in blocks(bool(args.ask)):
        folder = folders[name]
        settings = policy if name == "system" else {"build": {}, "query": {}}
        label = dict(block=block, engine=name)
        require(storage.boot_id() == boot and release(name, folder) == versions[name], "system changed")
        with TemporaryDirectory(dir=args.scale) as work:
            store = Path(work) / "db"
            try:
                snapshot = build(ledger, folder, store, settings["build"], **label)
            except (OSError, RuntimeError) as error:
                ledger.save("build_failure", reason=type(error).__name__, **label)
                for mode in modes:
                    for phase, q in schedule:
                        ledger.save("attempt", **label, mode=mode, phase=phase, query=q, status="build_failure")
                continue
            with controls(settings["query"]):
                limits_for_worker = query_args(ledger.graph["triples"], store, settings["query"])
                if guarded:
                    limits_for_worker.scratch_limit = limits.scratch_limit
                for mode in modes:
                    binary = probe(args.ask, name)[0] if args.ask else folder / BINS[mode]
                    ledger.run(mode, binary, limits_for_worker, Guarded if guarded else Measured,
                               schedule, mode=mode, **label)
            final = storage.store_files(store, 4)
            require(snapshot == {k: v["sha256"] for k, v in final.items()}, "store changed")
            ledger.save("unchanged", **label)
    require(storage.boot_id() == boot and digest(args.scale / "graph.nt") == ledger.graph["nt"]["sha256"],
            "boot or input changed")
    ledger.save("complete", epoch_ns=time.time_ns())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("main", "system", "scale", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--ask", type=Path, help="run the standalone native ASK panel instead")
    run(parser.parse_args())
