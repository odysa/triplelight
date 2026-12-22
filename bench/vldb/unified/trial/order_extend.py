"""Compare four missing cold orders and all six warm orders on one existing image."""

from argparse import ArgumentParser
from dataclasses import dataclass
from pathlib import Path
import platform
import resource
import time

import flow_meter
from matrix import save
import order_policy as plan
import order_receipts as audit
from order_run import inventory
from order_siblings import SIBLINGS, GROUP_GRANT, pipeline, producer
from resources import cache, identity
from scale_policy import boot, require


# OSP precedes OPS so the latter can bind its input to a full direct scan.
PASSES = {
    "cold": ("pso", "osp", "sop", "ops"),
    "warm": ("spo", "pos", "osp", "pso", "ops", "sop"),
}


def design():
    extra = ("order_siblings.py", "order_extend.py")
    return dict(
        schema="six-native-supplement-v1",
        programs={name: identity(Path(__file__).with_name(name)) for name in extra},
        passes={k: list(v) for k, v in PASSES.items()},
        source_orders=SIBLINGS,
        pair_grant=GROUP_GRANT,
        seconds=plan.DEADLINE,
    )


def parent_record(native, protocol):
    """Reconstruct the parent ledger, including any earlier failed scans."""
    parent = protocol["orders"]
    result = audit.replay(native, "native", parent)
    require(result == audit.strict(native / "result.json"), "changed parent")
    require("full-build" in result["successes"], "missing completed image")
    binding = audit.strict(native / "binding.json")
    return dict(
        ledger=identity(native / "result.json"),
        binding=identity(native / "binding.json"),
        complete=result["complete"],
        image=result["successes"]["full-build"]["image"],
        feeds=binding["feeds"],
        files=binding["store"]["files"],
    )


def assess(folder, order, state, parent, known):
    phase = plan.Phase("full", order)
    source = SIBLINGS.get(order, order)
    sizes = {
        source: parent["files"][source]["bytes"],
        "image": parent["image"]["bytes"],
    }
    audit.check.cache_start(
        audit.strict(folder / "cache.json"), [source, "image"], state, sizes, 4096
    )
    result = pipeline(
        folder,
        [order],
        phase.rows,
        known,
        plan.ADDRESS_BYTES,
        plan.RESERVE,
        phase.timeout,
    )
    result["scan"] = audit.ordered(folder, phase, parent["image"])
    require(not (folder / "stderr").read_bytes(), "reader warnings")
    return result


def replay(output, protocol, state, parent):
    pinned = audit.strict(output / "source.json")
    machine = protocol["orders"]["boot"]
    require(
        pinned == dict(protocol=protocol, source=parent, state=state, boot=machine)
        and protocol["design"] == design(),
        "wrong native order protocol",
    )
    known = dict(parent["feeds"])
    rows, failed = {}, {}
    for order in PASSES[state]:
        folder = output / order
        verdict = audit.strict(folder / "verdict.json")
        require(
            verdict["order"] == order and verdict["boot"] == machine,
            "order or boot changed",
        )
        if verdict["status"] != "ok":
            failed[order] = verdict["status"]
            continue
        row = assess(folder, order, state, parent, known)
        known[order] = row["feeds"][order]["sha256"]
        rows[order] = row
    return dict(
        state=state,
        successes=rows,
        failures=failed,
        complete=not failed,
        six=not failed and (state == "warm" or parent["complete"]),
    )


@dataclass(frozen=True)
class Extension:
    feed: Path
    reader: Path
    store: Path
    native: Path

    @property
    def image(self):
        return self.native / "full-build/image"

    def check(self, protocol, parent):
        old = protocol["orders"]
        require(
            old["boot"] == boot()
            and protocol["design"] == design()
            and old["page"] == resource.getpagesize() == 4096
            and platform.system() + " " + platform.machine()
            == old["platform"]
            == "Linux x86_64"
            and resource.getrlimit(resource.RLIMIT_AS)[0] == plan.ADDRESS_BYTES,
            "host or policy drift",
        )
        require(
            identity(self.reader) == old["tools"]["succinct-replay"]
            and identity(self.feed) == protocol["producer"],
            "binary drift",
        )
        require(
            inventory(self.store)["files"] == parent["files"]
            and identity(self.image) == parent["image"]
            and parent_record(self.native, protocol) == parent,
            "source changed",
        )

    def measure(self, order, state, folder):
        source = self.store / SIBLINGS.get(order, order)
        paths = [source, self.image]
        before = time.perf_counter_ns()
        start = cache(paths, state)
        start["preparation_ns"] = time.perf_counter_ns() - before
        save(folder / "cache.json", start)
        sizes = {p.name: p.stat().st_size for p in paths}
        audit.check.cache_start(start, [p.name for p in paths], state, sizes, 4096)
        command = [
            "/usr/bin/env",
            *(f"{k}={v}" for k, v in plan.READER.items()),
            self.reader,
            order,
            self.image,
            str(plan.SOURCE_ROWS),
            str(plan.GRANT),
        ]
        result = flow_meter.run(
            folder,
            {order: producer(self.feed, self.store, order)},
            command,
            plan.DEADLINE,
            reserve=plan.RESERVE,
            rss_limit=plan.ADDRESS_BYTES,
        )
        save(folder / "resources.json", result)

    def execute(self, output, protocol, state, parent):
        self.check(protocol, parent)
        output.mkdir()
        save(
            output / "source.json",
            dict(protocol=protocol, source=parent, state=state, boot=boot()),
        )
        known = dict(parent["feeds"])
        for order in PASSES[state]:
            require(boot() == protocol["orders"]["boot"], "reboot")
            folder = output / order
            folder.mkdir()
            print(state, order, "start", flush=True)
            try:
                self.measure(order, state, folder)
                row = assess(folder, order, state, parent, known)
                known[order] = row["feeds"][order]["sha256"]
                status = "ok"
            except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
                status = f"failed {type(exc).__name__}: {exc}"
            save(folder / "verdict.json", dict(boot=boot(), order=order, status=status))
            print(state, order, status, flush=True)
        self.check(protocol, parent)
        summary = replay(output, protocol, state, parent)
        save(output / "result.json", summary)
        return int(not summary["complete"])


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("state", choices=PASSES)
    parser.add_argument("protocol", type=Path)
    parser.add_argument("native", type=Path, help="parent native receipt directory")
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--execute", type=Path, nargs=3, metavar=("FEED", "READER", "STORE")
    )
    args = parser.parse_args()
    protocol = audit.strict(args.protocol)
    source = parent_record(args.native, protocol)
    if args.execute:
        study = Extension(*(p.resolve() for p in args.execute), args.native.resolve())
        return study.execute(args.output.resolve(), protocol, args.state, source)
    result = replay(args.output, protocol, args.state, source)
    require(result == audit.strict(args.output / "result.json"), "changed result")
    print(args.state, len(result["successes"]), result["failures"], result["six"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
