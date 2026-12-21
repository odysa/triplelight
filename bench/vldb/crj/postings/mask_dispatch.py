"""Registered five-worker WD2 diagnostic. No timer, query text or answer bodies in its receipt."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

from ...wdbench.prepare import digest
from . import chunk_capture, chunk_dispatch, mask_capture, mask_envelope
from .chunk_dispatch import linked

DIRECTORY = mask_capture.DIRECTORY
REGISTRATION = DIRECTORY / "wdbench-plan.json"
ARMS = {
    **{k: mask_capture.POLICIES[k] for k in ("mask-certified", "mask-prefix", "mask-interleave", "mask-eager")},
    "stride": chunk_capture.POLICIES["stride"],
}
MEMORY = 1024
USAGE = ("ru_maxrss", "ru_minflt", "ru_majflt", "ru_inblock", "ru_oublock", "ru_nvcsw", "ru_nivcsw")


def keys():
    _, _, controls = next(linked.design())
    return controls[:-1]


def plan():
    envelope = DIRECTORY / "envelope.json"
    if json.loads(envelope.read_bytes()) != mask_envelope.report():
        raise ValueError("unreproducible preregistration")
    return dict(
        v=1, revision=mask_capture.REVISION, store_manifest_sha256=linked.MANIFEST,
        prior_receipt_sha256=digest((chunk_capture.DIRECTORY / "wdbench.jsonl").read_bytes()),
        envelope_sha256=digest(envelope.read_bytes()), policies=list(ARMS.values()), requests=keys(),
        mode="ids", worker_feature="runtime-probe", query_memory_mib=MEMORY, cache_mib=1024,
        rayon_threads=2, timeout_seconds=60, simultaneous_workers=1,
        held_out_control=ARMS["stride"], control_scope="last in this acquisition only, earlier data visible",
        process_scope="one worker from store open through EOF, sentinel included",
        process_fields=list(USAGE), primary="ten queries once, repeat excluded",
        checks=[
            "same statuses, typed bags, raw order, traversal order, query reservations and counters as prior stride",
            "eager requires no second sign-word scan on all ten inputs",
            "eager satisfies both per-case bounds from the frozen envelope",
            "each candidate satisfies 565 times work at most 679 times the cheaper fixed scan",
        ],
    )


def registered():
    expected = (json.dumps(plan(), sort_keys=True, indent=2)+"\n").encode()
    if REGISTRATION.read_bytes() != expected:
        raise ValueError("plan changed after registration")
    return digest(expected)


def one(args):
    import resource

    registered()
    linked.setup()
    pool = {c.key: c for c in linked.cohort(args.source, args.store, "original")}
    children = []

    def count_children(event, payload):
        if event == "subprocess.Popen":
            children.append(Path(payload[0]) == args.binary)

    sys.addaudithook(count_children)
    if any(resource.getrusage(resource.RUSAGE_CHILDREN)):
        raise ValueError("capture needs a fresh driver")
    schedule = [(ARMS[args.arm], MEMORY, keys())]
    linked.capture(args, pool, linked.reference()["expected_triples"], schedule, frame_order=True)
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    if children != [True]:
        raise ValueError("process metrics require one unrestarted worker")
    report = dict(platform=sys.platform, workers=1, **{k: getattr(usage, k) for k in USAGE})
    with (args.private / "worker-usage.json").open("x") as sink:
        print(json.dumps(report, sort_keys=True), file=sink)


def capture(args):
    linked.setup()
    args.private.mkdir(mode=0o700)
    start = dict(plan_sha256=registered(), worker_sha256=digest(args.binary.read_bytes()))
    with (args.private / "registration.json").open("x") as sink:
        print(json.dumps(start, sort_keys=True), file=sink)
    exits = []
    for arm in ARMS:
        cmd = [sys.executable, "-B", "-m", __spec__.name, "one", args.source, args.store, args.binary,
               args.private / arm, "--arm", arm, "--revision", args.revision]
        if args.stop_before is not None:
            if time.time() >= args.stop_before:
                raise TimeoutError("reserved window exhausted before worker launch")
            cmd.extend(("--stop-before", str(args.stop_before)))
        result = subprocess.run(cmd, check=False)
        exits.append(result.returncode)
        with (args.private / "workers.jsonl").open("a") as sink:
            print(json.dumps(dict(arm=arm, exit=result.returncode)), file=sink)
    if any(exits):
        raise ValueError("worker failed, preserve the private run directory")


def project(args):
    worker = digest(args.binary.read_bytes())
    registration = json.loads((args.private / "registration.json").read_bytes())
    if registration != dict(plan_sha256=registered(), worker_sha256=worker):
        raise ValueError("worker or plan changed")
    if linked.lines(args.private / "workers.jsonl") != [dict(arm=arm, exit=0) for arm in ARMS]:
        raise ValueError("incomplete or reordered captures")
    ledger = dict(v=1, **registration, revision=mask_capture.REVISION, logs={}, processes={}, runs=[])
    for arm, policy in ARMS.items():
        root = args.private / arm
        if json.loads((root / "origin.json").read_bytes()) != dict(
                revision=mask_capture.REVISION, worker_sha256=worker):
            raise ValueError("changed worker within panel")
        ledger["processes"][arm] = json.loads((root / "worker-usage.json").read_bytes())
        chunk_dispatch.project_arm(ledger, root, arm, policy, MEMORY, keys())
    return ledger


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("plan")
    for name in ("capture", "one"):
        run = sub.add_parser(name)
        for field in ("source", "store", "binary", "private"):
            run.add_argument(field, type=Path)
        run.add_argument("--revision", required=True, choices=[mask_capture.REVISION])
        run.add_argument("--stop-before", type=float, help="last permitted request start, Unix seconds")
        if name == "one":
            run.add_argument("--arm", required=True, choices=ARMS)
    pack = sub.add_parser("project")
    pack.add_argument("binary", type=Path)
    pack.add_argument("private", type=Path)
    args = parser.parse_args()
    if args.action == "plan":
        print(json.dumps(plan(), sort_keys=True, indent=2))
    elif args.action == "capture":
        capture(args)
    elif args.action == "one":
        one(args)
    else:
        ledger = project(args)
        runs = ledger.pop("runs")
        for row in [ledger, *runs]:
            print(json.dumps(row, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
