"""Measure native comparisons on a single pinned source and boot."""

from argparse import ArgumentParser
from dataclasses import dataclass
from pathlib import Path
import platform
import resource
from struct import error as StructureError
import time
from subprocess import TimeoutExpired

import bridge_check as audit
import bridge_grammar as grammar
import bridge_points as points
import bridge_limits as limits
import bridge_plan as plan
from flow_checks import cache_start
import flow_meter
from matrix import save
import order_policy as prior
from order_receipts import strict
from order_run import inventory
from order_siblings import producer
from resources import cache, identity
import scale_feed
from scale_policy import require, boot


def evidence(primary):
    records = scale_feed.inspect(primary)
    host = strict(primary / "host.json")
    return dict(
        boot=host["boot"],
        store=host["store"],
        census={k: v["census"] for k, v in records.items()},
        feeds={k: v["feed"]["sha256"] for k, v in records.items()},
        inputs={k: identity(primary / "feed" / k / "stdout") for k in records},
    )


def anchors(output, arm, protocol):
    if arm == "A":
        return protocol["source"]["feeds"]
    result = replay(output, "A", protocol)
    require(
        set(result["feeds"]) == set(plan.ORDERS),
        "first obtain independent hashes in all six orders",
    )
    return result["feeds"]


def replay(output, arm, protocol):
    require(protocol["design"] == plan.design(), "changed drivers")
    root = output / arm
    require(strict(root / "protocol.json") == protocol, "protocol drift")
    result = audit.replay(root, arm, protocol["source"], anchors(output, arm, protocol))
    require(strict(root / "result.json") == result, "inconsistent summary")
    return result


@dataclass(frozen=True)
class Study:
    suite: Path
    store: Path
    primary: Path

    def check(self, protocol):
        source = protocol["source"]
        require(
            platform.system() == "Linux"
            and platform.machine() == "x86_64"
            and resource.getpagesize() == 4096
            and resource.getrlimit(resource.RLIMIT_AS)[0] == prior.ADDRESS_BYTES
            and boot() == source["boot"]
            and protocol["design"] == plan.design(),
            "changed boot, platform, limits or program",
        )
        require(
            protocol["tools"]
            == {
                k: identity(self.suite / k)
                for group in plan.TOOLS.values()
                for k in group
            }
            and inventory(self.store) == source["store"]
            and dict(evidence(self.primary), limits=source["limits"]) == source,
            "pinned source or binary changed",
        )

    def measure(self, folder, phase, source, image):
        if phase.action == "build" and phase.arm in ("D", "F", "P"):
            limits.measure(phase.arm, self.suite, self.primary / "feed", source, folder)
            limits.check(phase.arm, source, folder)
        paths = [image if k == "image" else self.store / k for k in phase.inputs]
        start = time.perf_counter_ns()
        pages = cache(paths, phase.state)
        pages["preparation_ns"] = time.perf_counter_ns() - start
        save(folder / "cache.json", pages)
        sizes = {p.name: p.stat().st_size for p in paths}
        cache_start(pages, phase.inputs, phase.state, sizes, 4096)
        feeds = {
            k: producer(self.suite / "production-feed", self.store, k)
            for k in phase.orders
        }
        command = phase.worker(self.suite, image, self.primary / "feed", source)
        usage = flow_meter.run(
            folder,
            feeds,
            command,
            prior.DEADLINE,
            reserve=prior.RESERVE,
            rss_limit=prior.ADDRESS_BYTES,
        )
        save(folder / "resources.json", usage)
        if phase.action == "build" and usage["status"] == "ok":
            save(folder / "image.json", identity(image))
            if phase.arm in ("F", "P"):
                save(
                    folder / "columns.json",
                    grammar.inspect(
                        image,
                        points.count if phase.arm == "P" else grammar.grammar_count,
                    ),
                )

    def attempt(self, output, arm, protocol):
        source = protocol["source"]
        known = dict(anchors(output, arm, protocol))
        root = output / arm
        root.mkdir()
        image = root / "cold-build/image"
        save(root / "protocol.json", protocol)
        build = None
        for phase in plan.schedule(arm, source["store"]["rows"]):
            require(boot() == source["boot"], "reboot")
            folder = root / phase.name
            folder.mkdir()
            print(arm, phase.name, "start", flush=True)
            try:
                if phase.action != "build" and arm != "A":
                    require(build is not None, "no accepted construction")
                self.measure(folder, phase, source, image)
                row = audit.assess(folder, phase, source, known, build)
                if phase.action == "build":
                    build = row
                if arm == "A":
                    known[phase.action] = row["scan"]["sha256"]
                status = "ok"
            except (
                OSError,
                KeyError,
                ValueError,
                IndexError,
                TypeError,
                StructureError,
                TimeoutExpired,
                OverflowError,
            ) as exc:
                status = f"failed {type(exc).__name__}: {exc}"
            save(
                folder / "verdict.json",
                dict(phase=phase.name, boot=boot(), status=status),
            )
            print(arm, phase.name, status, flush=True)
        if build:
            save(root / "final.json", identity(image))
        result = audit.replay(root, arm, source, anchors(output, arm, protocol))
        save(root / "result.json", result)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=plan.BUILD)
    parser.add_argument("protocol", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--execute", type=Path, nargs=3, metavar=("SUITE", "STORE", "PRIMARY")
    )
    args = parser.parse_args()
    protocol = strict(args.protocol)
    output = args.output.resolve()
    if args.execute:
        study = Study(*(p.resolve() for p in args.execute))
        study.check(protocol)
        study.attempt(output, args.arm, protocol)
        study.check(protocol)
    result = replay(output, args.arm, protocol)
    print(args.arm, len(result["successes"]), result["failures"], result["unsupported"])
    return int(not result["complete"])


if __name__ == "__main__":
    raise SystemExit(main())
