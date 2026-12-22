"""Recover one missing full typed bag with a separately capped, source-pinned HDT adapter."""

import argparse
from pathlib import Path
import shutil

from ..anchors import packet, runner, verification
from ..cardinality import acquire, java, report, volume_io, volume_checked
from ..cardinality.capture import canonical
from . import scope, wire
from .partition import require
from audit_pack import parse
from factor_diagnostic import encoded, write
from prepare import digest

OUTPUT = java.RESULTS / "wd-product-bags"
PLAN = OUTPUT / "bindings-plan.json"
PIN = "a44a432c461e0b611b945db7cb219a7c5eb2f5af71151593ebf06a85c43afbc9"
ORIGINAL = "c498f1472528aec48928c660029f8a5d0c917cc32adc2281c18101d886924a9f"
LIMITS = dict(
    verification.LIMITS, rows=wire.ROWS, output_per_query=wire.WIRE, initial_free_bytes=16 << 30
)


def choose(checkout):
    """Preserve all sixteen earlier controls. Add two empty and two wide product controls."""
    roster, controls, _ = packet.choose(checkout)
    jobs, _ = scope.selected(checkout)
    known = report.anchors()[0]
    sized = volume_checked.counts(include_repeat=True, include_secondary=True)

    def ordered(test):
        return sorted(
            (k for k in jobs if k in known and k not in controls and test(known[k][1][0])),
            key=lambda k: (known[k][1][0], digest(jobs[k].query), k),
        )

    empty = ordered(lambda n: n == 0)
    wide = ordered(lambda n: 2048 < n <= 65536)
    require(len(empty) == 2 and len(wide) >= 2, "missing additional controls")
    for k in [*empty, wide[0], wide[-1]]:
        controls[k] = known[k][1]
    primary = {k: sized[k] for k in jobs if k not in known and 0 < sized.get(k, 0) <= wire.ROWS}
    require(len(primary) == 1 and len(controls) == 20, "target drift")
    roster.update(jobs)
    return {k: roster[k] for k in [*controls, *primary]}, controls, primary


def transform():
    """Change only the two response ceilings without editing the measured source."""
    base = runner.files()[-1].read_bytes()
    require(digest(base) == ORIGINAL, "different source adapter")
    for old, new in (
        (b"++rows > 2048", f"++rows > {wire.ROWS}".encode()),
        (b"wire.length() > 8_388_608", f"wire.length() > {wire.WIRE}".encode()),
    ):
        require(base.count(old) == 1, "ambiguous limit")
        base = base.replace(old, new)
    return base


def compile_runner(tool, folder):
    runtime = java.compile_java(tool, folder)
    *dependencies, original = runner.files()
    source = folder / original.name
    with source.open("xb") as output:
        output.write(transform())
    java.execute(
        folder,
        "compile_bindings",
        [
            "javac",
            "-J-XX:ActiveProcessorCount=1",
            "-J-XX:+UseSerialGC",
            "--release",
            "17",
            "-cp",
            runtime[-1],
            "-d",
            folder / "classes",
            *dependencies,
            source,
        ],
    )
    require(runtime.count("-Xmx768m") == 1, "changed compilation protocol")
    return ["-Xmx1280m" if arg == "-Xmx768m" else arg for arg in runtime]


def register(checkout, tool, folder):
    jobs, controls, primary = choose(checkout)
    prior = acquire.registration()
    require(volume_io.version() == prior["jdk"], "different Java runtime")
    runtime = compile_runner(tool, folder)
    sources = {
        str(p.relative_to(java.BENCH)): digest(p.read_bytes())
        for p in [*java.source_files(), *runner.files()]
    }
    graph, jars = java.dependencies()
    require(
        graph == prior["graph"] and digest(canonical(jars)) == prior["jars_sha256"],
        "changed dependencies",
    )
    return (
        dict(
            format="wd-product-bags-v1",
            packet=packet.describe(jobs, controls, primary),
            syntax=runner.syntax(folder, runtime, jobs),
            graph=graph,
            java=sources,
            transformed=digest(transform()),
            dependencies=prior["jars_sha256"],
            jdk=prior["jdk"],
            limits=LIMITS,
        ),
        runtime,
        jobs,
    )


def check(raw):
    require(digest(raw) == PIN and PLAN.read_bytes() == raw, "changed reference plan")
    data = parse(raw)
    require(
        data["transformed"] == digest(transform()) and data["limits"] == LIMITS, "changed permitted work"
    )
    return data


def summarize(checkout, folder):
    jobs, controls, primary = choose(checkout)
    plan = check(PLAN.read_bytes())
    require(plan["packet"] == packet.describe(jobs, controls, primary), "reordered inputs")
    require(digest((folder / "syntax.out").read_bytes()) == plan["syntax"], "changed syntax")
    require(
        digest((folder / "HdtBindings.java").read_bytes()) == plan["transformed"], "different Java source"
    )
    raw = (folder / "typed.out").read_bytes()
    graph, entries = wire.decode(raw, [sorted(job.variables) for job in jobs.values()])
    require(
        graph["subjects"] == plan["graph"]["expected_subjects"]
        and graph["triples"] == plan["graph"]["expected_triples"],
        "changed mapped graph",
    )
    return dict(
        plan=PIN, graph=graph, raw=digest(raw), **verification.grade(jobs, controls, primary, entries)
    )


def accepted(checkout, record):
    jobs, controls, primary = choose(checkout)
    plan = check(PLAN.read_bytes())
    require(
        record["plan"] == PIN
        and record["assigned"] == len(jobs)
        and record["checked"] == len(controls)
        and not record["conflicts"]
        and packet.describe(jobs, controls, primary) == plan["packet"],
        "typed gate closed",
    )
    answer = {}
    for (k, n), target in zip(primary.items(), record["targets"], strict=True):
        if target["status"] in ("typed", "renamed"):
            require(target["rows"] == n, "wrong length")
            answer[k] = target
    return answer


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("register", "acquire", "review"))
    for field in ("checkout", "private", "output"):
        parser.add_argument(field, type=Path)
    for field in ("tool", "store", "index"):
        parser.add_argument("--" + field, type=Path)
    parser.add_argument("--stop")
    args = parser.parse_args()
    if args.mode != "review":
        args.private.mkdir(mode=0o700)
        plan, runtime, jobs = register(args.checkout, args.tool, args.private)
        if args.mode == "register":
            write(args.output, plan)
            raise SystemExit(0)
        check(encoded(plan))
        require(shutil.disk_usage(args.private).free > LIMITS["initial_free_bytes"], "headroom")
        verification.acquire_once(args, runtime, jobs)
    record = summarize(args.checkout, args.private)
    write(args.output, record)
    print("Accepted projected multisets", len(accepted(args.checkout, record)))
