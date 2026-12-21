"""Post-hoc 1M diagnostics for SP² Q5b and Q10 on the ID worker."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from audit import policy
from prepare import digest, require
from runtime import Measured, Receipt, controls, storage
from trial import FLAGS, POLICY, TIMEOUT, build, query_args, release


def stages():
    """Cumulative build settings, both directions and both query policies per system store."""
    preset = policy()
    flags = {}
    layouts = [("main", "main", {}), ("code", "system", {})]
    for stage, keys in (("adaptive", ["TL_ADAPTIVE"]), ("sharing", ["TL_SHARED_POS", "TL_POS_CALL_BYTES"]),
                        ("terms", ["TL_TERM_PACK"]), ("runs", ["TL_BUILD_RUNS"])):
        flags.update({key: preset["build"][key] for key in keys})
        layouts.append((stage, "system", flags.copy()))
    require(flags == preset["build"], "unknown builder setting")
    for order in (1, -1):
        for stage, name, flags in layouts[::order]:
            switches = [("off", {})]
            if name == "system":
                switches.append(("on", preset["query"]))
            yield order, stage, name, flags, switches[::order]


def schedule():
    return [(f"{cycle}-{i}", q) for cycle in range(6)
            for i, q in enumerate(("q5b",) + ("q10",) * 8)]


def missing():
    """Complete the 2³ storage design with one untimed correctness pair per missing cell."""
    preset = policy()["build"]
    factors = {"A": ["TL_ADAPTIVE"], "S": ["TL_SHARED_POS", "TL_POS_CALL_BYTES"],
               "T": ["TL_TERM_PACK"]}
    for cell in ("S", "T", "ST", "AT"):
        flags = {k: preset[k] for factor in cell for k in factors[factor]}
        yield 1, cell, "system", flags, [("off", {})]


def run(args):
    folders = {"main": args.main, "system": args.system}
    boot = storage.boot_id()
    ledger = Receipt(args.scale, args.output)
    require(ledger.graph["scale"] == 1_000_000, "focus is only defined at 1M")
    versions = {key: release(key, path) for key, path in folders.items()}
    ledger.save("contract", releases=versions, policy=policy(), policy_sha256=POLICY, flags=FLAGS,
                limits=vars(ledger.args(TIMEOUT)), rayon_threads=1, sample_ms=5)
    plan = missing() if args.factorial else stages()
    tasks = schedule()[:2] if args.factorial else schedule()
    for order, stage, name, flags, switches in plan:
        folder = folders[name]
        require(storage.boot_id() == boot and release(name, folder) == versions[name], "host or binary changed")
        label = dict(engine=name, stage=stage, order=order)
        with TemporaryDirectory(dir=args.scale) as work:
            store = Path(work) / "db"
            ledger.save("layout", flags=flags, **label)
            snapshot = build(ledger, folder, store, flags, **label)
            for switch, settings in switches:
                with controls(settings):
                    limits = query_args(ledger.graph["triples"], store, settings)
                    ledger.run("ids", folder / "wdbench-ids", limits, Measured,
                               tasks, switch=switch, mode="ids", **label)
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
    parser.add_argument("--factorial", action="store_true")
    run(parser.parse_args())
