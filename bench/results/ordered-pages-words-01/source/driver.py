"""Fresh POSIX sessions for one panel. Each phase is separate and writes to a new location."""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks
import design
import pages
import verify
import worker
from pages import require


def boot():
    if sys.platform == "darwin":
        raw = subprocess.check_output(
            ["/usr/sbin/sysctl", "-n", "kern.bootsessionuuid"]
        )
    elif sys.platform == "linux":
        raw = Path("/proc/sys/kernel/random/boot_id").read_bytes()
    else:
        raise ValueError("only Darwin and Linux have supported wait4 receipt units")
    return pages.digest(raw.strip())


def metadata(args, records):
    bins = {
        name: pages.file_hash(args.bin / name)
        for name in ("embedded_bench", "triplelight")
    }
    expected = checks.store_manifest(args.results)
    require(
        worker.store_files(args.store) == expected,
        "store differs from the measured image",
    )
    return dict(
        design=verify.plan(records[0].panel),
        binaries=bins,
        store=expected,
        kit=pages.file_hash(pages.HERE / "SHA256SUMS"),
        boot=boot(),
        system=sys.platform,
        python=sys.version.split()[0],
        graph=pages.GRAPH,
    )


def run_child(args, diagnostic, i, out, timeout):
    cmd = [
        sys.executable,
        "-IBS",
        "-Werror",
        Path(__file__).resolve(),
        "capture",
        args.root,
        "--results",
        args.results,
        "--bin",
        args.bin,
        "--store",
        args.store,
        "--stage",
        "diagnostic" if diagnostic else "timed",
        "--slot",
        str(i),
    ]
    with (out / f"wrapper-{i:03d}.err").open("xb") as err:
        proc = subprocess.Popen(
            cmd, stdout=err, stderr=subprocess.STDOUT, start_new_session=True
        )
        try:
            return proc.wait(timeout=timeout)
        except BaseException:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
            raise


def capture(args, records, plan):
    diagnostic = args.stage == "diagnostic"
    folder = args.root / args.stage
    require(
        checks.load(folder / "phase.json")["plan"]
        == pages.file_hash(args.root / "plan.json"),
        "wrong plan",
    )
    slot = list(design.schedule(diagnostic))[args.slot]
    name = "embedded_bench" if slot.api == "ids" else "triplelight"
    require(pages.file_hash(args.bin / name) == plan["binaries"][name], "binary drift")
    worker.acquire(
        folder / f"{args.slot:03d}",
        slot,
        checks.selection(records, slot),
        args.root / "data/queries",
        args.bin,
        (args.store, plan["store"]),
    )


def run(args, records, plan):
    diagnostic = args.action == "diagnose"
    stage = "diagnostic" if diagnostic else "timed"
    out = args.root / stage
    require(metadata(args, records) == plan, "enrollment changed")
    checks.query_inputs(args.root, records)
    gate = None
    if not diagnostic:
        checks.phase(args.root, records, True)
        gate = pages.file_hash(args.root / "diagnostic/index.json")
    out.mkdir()
    worker.dump(
        out / "phase.json",
        dict(plan=pages.file_hash(args.root / "plan.json"), gate=gate),
    )
    errors = []
    try:
        with (out / "dispatch.jsonl").open("xb", buffering=0) as stream:
            for i, slot in enumerate(design.schedule(diagnostic)):
                require(boot() == plan["boot"], "boot changed")
                require(
                    shutil.disk_usage(out).free >= 8_000_000_000,
                    "insufficient free space",
                )
                timeout = min(1800, args.until - time.time())
                require(timeout > 0, "dispatch deadline")
                begin = time.monotonic_ns()
                rc = run_child(args, diagnostic, i, out, timeout)
                stream.write(
                    worker.record(
                        dict(
                            begin=begin,
                            end=time.monotonic_ns(),
                            slot=slot._asdict(),
                            exit=rc,
                        )
                    )
                )
                if rc:
                    errors.append(dict(position=i, exit=rc))
        require(metadata(args, records) == plan, "end-of-phase drift")
        checks.query_inputs(args.root, records)
    except BaseException as exc:
        errors.append(dict(stopped=repr(exc)))
        raise
    finally:
        worker.dump(out / "errors.json", errors)
        worker.dump(out / "index.json", checks.inventory(out))
    calls, _, refused = checks.phase(args.root, records, diagnostic)
    print(f"Verified {len(calls)} calls in {stage}. Producer-only packets {refused}.")
    print("Phase SHA-256", pages.file_hash(out / "index.json"))


def arguments():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "action", choices=("register", "diagnose", "timed", "replay", "capture")
    )
    p.add_argument("root", type=Path)
    p.add_argument("--results", type=Path, default=pages.RESULTS)
    p.add_argument("--panel", choices=pages.PANELS)
    p.add_argument("--bin", type=Path)
    p.add_argument("--store", type=Path)
    p.add_argument("--graph", type=Path)
    p.add_argument(
        "--until", type=int, help="absolute dispatch deadline in Unix seconds"
    )
    p.add_argument("--output", type=Path, help="fresh report folder for replay")
    p.add_argument("--stage", choices=("diagnostic", "timed"), help=argparse.SUPPRESS)
    p.add_argument("--slot", type=int, help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.action != "replay" and (not args.bin or not args.store):
        p.error("supply --bin and --store")
    if args.action == "register" and (not args.graph or not args.panel):
        p.error("supply --graph and --panel")
    if args.action in ("diagnose", "timed") and not args.until:
        p.error("supply --until in Unix seconds")
    if args.action == "capture" and (args.stage is None or args.slot is None):
        p.error("capture is an internal operation")
    return args


def main():
    os.umask(0o077)
    args = arguments()
    verify.manifests()
    panels = pages.build(args.results)
    if args.action == "register":
        import graph

        graph.verify(args.graph, args.results, panels)
        records = panels[args.panel]
        item = metadata(args, records)
        args.root.mkdir()
        pages.export(args.root / "data", records)
        worker.dump(args.root / "plan.json", item)
        print("Plan SHA-256", pages.file_hash(args.root / "plan.json"))
        return
    plan = checks.load(args.root / "plan.json")
    records = panels[plan["design"]["panel"]]
    require(
        verify.plan(records[0].panel) == plan["design"], "different request schedule"
    )
    if args.action == "capture":
        capture(args, records, plan)
    elif args.action == "replay":
        checks.query_inputs(args.root, records)
        unconfirmed = []
        diagnostic, _, refused = checks.phase(
            args.root, records, True, unconfirmed=unconfirmed
        )
        calls, resources, _ = checks.phase(args.root, records, False)
        print(
            f"Verified {len(diagnostic)} traced and {len(calls)} timed calls, {refused} producer-only packets."
        )
        if args.output:
            import summarize

            summarize.write(args.output, calls, resources)
            worker.dump(args.output / "unconfirmed.json", unconfirmed)
    else:
        run(args, records, plan)


if __name__ == "__main__":
    main()
