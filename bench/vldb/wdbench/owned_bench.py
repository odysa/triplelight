#!/usr/bin/env python3
"""Collect a single WDBench interface. Verify all returned RDF bags outside the clocks."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import platform
import time
from types import SimpleNamespace

from owned_protocol import ARMS, BINARY, CACHE, CGROUP, Design, STORE, SUITES, encoded, require, revision
from prepare import cases, digest
from run import Budget, check_body, compare
from worker import Worker, session
from cgroup_v2 import Leaf, fields
from layout_trials import evict

BOOT = Path("/proc/sys/kernel/random/boot_id")


def written(path):
    """Sum device write counters. An unavailable io controller has no measured value."""
    try:
        devices = path.read_text().splitlines()
    except (FileNotFoundError, PermissionError):
        return None
    total = 0
    for line in devices:
        values = dict(token.split("=", 1) for token in line.split()[1:])
        if "wbytes" not in values:
            return None
        total += int(values["wbytes"])
    return total


def memory(process):
    if process is None:
        return None, None
    try:
        lines = (Path("/proc") / str(process.pid) / "status").read_text().splitlines()
    except (FileNotFoundError, ProcessLookupError):
        return None, None
    values = {}
    for line in lines:
        if line.startswith(("VmHWM:", "VmRSS:")):
            name, value, units = line.split()
            require(units == "kB", "unexpected proc memory units")
            values[name] = int(value) * 1024
    return values.get("VmHWM:"), values.get("VmRSS:")


class ObservedLeaf(Leaf):
    """Extend the shared observations outside the existing exchange timer."""
    def snapshot(self, process=None):
        values = super().snapshot(process)
        peak, current = memory(process)
        return dict(values, hwm_bytes=peak, rss_bytes=current, write_bytes=written(self.path / "io.stat"),
                    cpu_usec=fields(self.path / "cpu.stat")["usage_usec"])

    @staticmethod
    def change(before, after):
        values = Leaf.change(before, after)
        for key in ("cpu_usec", "write_bytes"):
            a, b = before[key], values.pop(key)
            values[key + "_delta"] = b - a if a is not None and b is not None and b >= a else None
        return values


class ObservedBudget(Budget):
    def create(self):
        leaf = super().create()
        return ObservedLeaf(leaf.path, leaf.controls)


class ObservedWorker(Worker):
    def start(self):
        begin = time.perf_counter_ns()
        super().start()
        self.setup = time.perf_counter_ns() - begin

    def ask(self, query):
        previous = self.starts
        sample, body = super().ask(query)
        if self.starts != previous:
            sample["startup_ns"] = self.setup
        return sample, body


def controls(args):
    require(platform.system() == "Linux" and os.environ.get("RAYON_NUM_THREADS") == "4", "worker thread count or OS")
    require(not any(k.startswith(("TL_", "TRIPLELIGHT_")) for k in os.environ), "inherited engine settings")
    require(not (args.store / "CURRENT").exists() and digest((args.store / "MANIFEST").read_bytes()) == STORE,
            "wrong immutable base")
    require(args.binary.name == BINARY[args.mode] and digest(args.binary.read_bytes()) == args.binary_sha256,
            "worker identity")
    return dict(revision=revision(args.revision), driver=revision(args.driver), binary_sha256=args.binary_sha256,
                boot_sha256=digest(BOOT.read_bytes()), kernel=platform.release(), machine=platform.machine())


def assignments(source, design):
    lookup = {q.key: q for q in cases(source, "gate" if design.suite == "gate" else "full")}
    selected = [lookup[k] for k in design.keys()]
    hashes = {q.key: digest(q.query) for q in selected}
    return design.contract(hashes), selected, design.questions(hashes)


def request(worker, case, reference, limit):
    record, body = worker.ask(case.query)
    if body is not None:
        count = record.get("id_rows", record.get("owned_rows"))
        record.update(check_body(body, case.variables, limit, count))
        record["bytes"] = len(body)
    origins, expected = reference
    return dict(record, case=case.key, origins=origins, reference=compare(record, expected))


def collect(args, budget, manifest, selected, answers, out):
    counts = Counter()
    for index, arm in enumerate(manifest["schedule"]):
        folder = args.output / f"worker-{index}"
        folder.mkdir()
        options = SimpleNamespace(output=folder, store=args.store, cgroup=budget,
                                  **manifest["limits"], **ARMS[arm])
        if manifest["suite"] in CACHE:
            residency = []
            for _ in range(3):
                residency.append(evict(args.store))
                if not residency[-1]:
                    break
            (folder / "residency.json").write_bytes(encoded(residency))
        with session(manifest["mode"], args.binary, options, worker_type=ObservedWorker) as worker:
            for case in selected:
                for repeat in range(manifest["repeats"]):
                    sample = request(worker, case, answers[case.key], options.max_rows)
                    sample.update(index=index, arm=arm, repeat=repeat)
                    print(json.dumps(sample, separators=(",", ":")), file=out, flush=True)
                    counts[sample["status"]] += 1
        print(index, arm, dict(counts), flush=True)


def run(args):
    design = Design(args.suite, args.mode, args.policy)
    contract, selected, answers = assignments(args.source, design)
    machine = controls(args)
    budget = ObservedBudget(args.cgroup_parent, CGROUP["memory.max"] >> 20)
    require(budget.controls == CGROUP, "worker controls")
    args.output.mkdir()
    manifest = dict(contract, **machine, started_ns=time.time_ns())
    (args.output / "manifest.json").write_bytes(encoded(manifest))
    with (args.output / "samples.jsonl").open("x") as out:
        start = time.perf_counter_ns()
        collect(args, budget, manifest, selected, answers, out)
        elapsed = time.perf_counter_ns() - start
    end = time.time_ns()
    require(controls(args) == machine, "changed boot, kernel or artifact")
    hashes = {str(p.relative_to(args.output)): digest(p.read_bytes())
              for p in sorted(args.output.rglob("*")) if p.is_file()}
    (args.output / "complete.json").write_bytes(encoded(dict(sha256=hashes, ended_ns=end, elapsed_ns=elapsed)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "store", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--mode", required=True, choices=BINARY)
    parser.add_argument("--suite", required=True, choices=SUITES)
    parser.add_argument("--policy", required=True, choices=(*ARMS, "mirror"))
    parser.add_argument("--revision", required=True, help="engine source commit")
    parser.add_argument("--driver", required=True, help="collector source commit")
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--binary-sha256", required=True)
    parser.add_argument("--cgroup-parent", type=Path, required=True)
    args = parser.parse_args(argv)
    args.binary = args.binary.resolve(strict=True)
    run(args)


if __name__ == "__main__":
    main()
