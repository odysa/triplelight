"""Charge both native data feeds and every independent projected sort to the run."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import platform
import resource
import shutil
import time

import flow_meter
import matrix
from matrix import save
import order_policy as plan
import order_receipts as audit
from resources import identity, run, cache
import scale_feed
import scale_policy as scale
from scale_policy import require


def inventory(store):
    names = set(scale_feed.STORE)
    require({path.name for path in store.iterdir()} == names, "unexpected store files")
    return scale_feed.store_info({k: identity(store / k) for k in names})


def bind(primary, target, part, protocol, store):
    census = scale_feed.inspect(primary)
    host = audit.strict(primary / "host.json")
    require(
        store == host["store"] and host["boot"] == protocol["boot"], "different source"
    )
    feeds = {key: c["feed"]["sha256"] for key, c in census.items()}
    record = dict(
        protocol=protocol,
        part=part,
        boot=scale.boot(),
        store=store,
        feeds=feeds,
        census=census,
    )
    if part == "projection":
        dump = identity(primary / "source/rows.bin")
        require(host["dump"] == dump, "different projection")
        packet = target / "packet"
        packet.mkdir()
        for key in plan.PACKET:
            shutil.copyfile(primary / "packet" / key, packet / key)
        _, _, pins = matrix.packet(packet, dump)
        record.update(
            packet=pins, manifest=identity(packet / "manifest.json"), dump=dump
        )
    save(target / "binding.json", record)
    audit.provenance(record)
    return feeds


@dataclass(frozen=True)
class Study:
    suite: Path
    store: Path
    primary: Path
    root: Path

    def input(self, phase, name):
        if name in scale_feed.STORE:
            return self.store / name
        if name == "rows.bin":
            return self.primary / "source/rows.bin"
        if name == "pos.bin":
            return self.root / (phase.arm + "-sort") / name
        require(name == "image", "unknown input")
        return self.root / (phase.arm + "-build") / name

    def command(self, phase):
        binary = self.suite / "relation-trial"
        rows = self.input(phase, "rows.bin")
        pos = self.input(phase, "pos.bin")
        image = self.input(phase, "image")
        action = phase.action
        size = str(phase.rows)
        if action == "sort":
            return [self.suite / "order-feed", "pos", rows, size, pos], {}
        if action == "build":
            if not phase.streamed:
                return [binary, "D", "build", rows, image], plan.MATERIALIZED
            inputs = ["-", "@second"] if phase.full else [pos, rows]
            return [
                self.suite / "stream",
                "build",
                size,
                str(plan.SUBJECTS),
                str(plan.MIB),
                *inputs,
                image,
            ], {}
        if action in plan.ORDERS:
            return [
                self.suite / "succinct-replay",
                action,
                image,
                size,
                str(plan.GRANT),
            ], plan.READER
        if action == "verify":
            return [self.suite / "checked-stream", "verify", image, str(plan.MIB)], {}
        request = self.root / "packet/queries.json"
        return [
            binary,
            "D",
            "proof" if action == "proof" else "time",
            image,
            request,
        ], plan.MATERIALIZED

    def producers(self, phase):
        if phase.full:
            return {
                k: [self.suite / "production-feed", k, self.store] for k in phase.orders
            }
        return {
            k: [
                self.suite / "order-feed",
                k,
                self.input(phase, "rows.bin"),
                str(phase.rows),
                "-",
            ]
            for k in phase.orders
        }

    def measure(self, phase, folder, earlier):
        paths = [self.input(phase, name) for name in phase.inputs()]
        for name, suffix in (("image", "build"), ("pos.bin", "sort")):
            if name in phase.inputs():
                expected = earlier[phase.arm + "-" + suffix][
                    "image" if suffix == "build" else "file"
                ]
                require(identity(self.input(phase, name)) == expected, "changed input")
        sizes = {path.name: path.stat().st_size for path in paths}
        disk = shutil.disk_usage(folder).free
        extra = phase.space
        save(
            folder / "admission.json",
            dict(free=disk, reserve=plan.RESERVE, extra=extra),
        )
        require(disk >= plan.RESERVE + extra, "disk admission")
        start = time.perf_counter_ns()
        state = cache(paths, phase.state)
        state["preparation_ns"] = time.perf_counter_ns() - start
        save(folder / "cache.json", state)
        if phase.state != "unknown":
            audit.check.cache_start(state, phase.inputs(), phase.state, sizes, 4096)
        command, settings = self.command(phase)
        if phase.orders:
            worker = [
                "/usr/bin/env",
                *(f"{k}={v}" for k, v in settings.items()),
                *command,
            ]
            result = flow_meter.run(
                folder,
                self.producers(phase),
                worker,
                phase.timeout,
                reserve=plan.RESERVE,
                rss_limit=scale.ADDRESS_BYTES,
            )
        else:
            result = run(folder, command, settings, phase.timeout, sample=True)
        save(folder / "resources.json", result)
        if result["status"] == "ok":
            if phase.action == "build":
                save(folder / "image.json", identity(folder / "image"))
            if phase.action == "sort":
                save(folder / "file.json", identity(folder / "pos.bin"))
        return sizes

    def execute(self, part, protocol):
        machine = protocol["boot"]
        require(
            scale.boot() == machine and protocol["design"] == plan.design(),
            "unregistered",
        )
        require(plan.tools(self.suite) == protocol["tools"], "tool drift")
        require(
            resource.getrlimit(resource.RLIMIT_AS)[0] == scale.ADDRESS_BYTES,
            "wrong process limit",
        )
        require(
            resource.getpagesize() == protocol["page"] == 4096
            and platform.system() + " " + platform.machine()
            == protocol["platform"]
            == "Linux x86_64",
            "different page size or platform",
        )
        parent = self.primary.parent / "protocol.json"
        require(identity(parent) == protocol["primary"], "different parent protocol")
        self.root.mkdir()
        store = inventory(self.store)
        feeds = bind(self.primary, self.root, part, protocol, store)
        gold, _ = audit.source(self.root, part)
        earlier = {}
        for phase in plan.schedule(part):
            require(scale.boot() == machine, "reboot")
            folder = self.root / phase.name
            folder.mkdir()
            print("starting", phase.name, flush=True)
            try:
                sizes = self.measure(phase, folder, earlier)
                earlier[phase.name] = audit.assess(
                    folder, phase, sizes, feeds, earlier, gold
                )
                status = "ok"
            except (
                OSError,
                ValueError,
                KeyError,
                TypeError,
                IndexError,
                StopIteration,
            ) as exc:
                status = f"failed {type(exc).__name__}: {exc}"
            save(
                folder / "verdict.json",
                dict(status=status, spec=phase.spec(), boot=scale.boot()),
            )
            print(phase.name, status, flush=True)
        require(
            scale.boot() == machine and plan.tools(self.suite) == protocol["tools"],
            "host drift",
        )
        require(inventory(self.store) == store, "store drift")
        require(identity(parent) == protocol["primary"], "changed parent protocol")
        if part == "projection":
            require(
                identity(self.primary / "source/rows.bin")
                == audit.strict(self.root / "binding.json")["dump"],
                "projection drift",
            )
        for phase in plan.schedule(part):
            if phase.name in earlier and phase.action in ("build", "sort"):
                name, key = (
                    ("image", "image")
                    if phase.action == "build"
                    else ("pos.bin", "file")
                )
                require(
                    identity(self.input(phase, name)) == earlier[phase.name][key],
                    "output drift",
                )
        result = audit.replay(self.root, part, protocol)
        require(result["successes"] == earlier, "replay disagrees")
        save(self.root / "result.json", result)
        return int(not result["complete"])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("part", choices=("native", "projection"))
    ap.add_argument("protocol", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument(
        "--execute", nargs=3, type=Path, metavar=("SUITE", "STORE", "PRIMARY")
    )
    args = ap.parse_args()
    protocol = audit.strict(args.protocol)
    if args.execute:
        study = Study(*(p.resolve() for p in args.execute), args.output.resolve())
        return study.execute(args.part, protocol)
    data = audit.replay(args.output, args.part, protocol)
    require(data == audit.strict(args.output / "result.json"), "changed summary")
    print(
        json.dumps(
            dict(
                success=len(data["successes"]),
                failures=data["failures"],
                complete=data["complete"],
            )
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
