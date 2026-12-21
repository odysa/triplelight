"""Post-hoc sensitivity to server order and dispersed latency spikes on expanded YAGO."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
import time
import traceback

from analyze import contrast, measure, service
from audit import archive, from_run, replay, segment, unpack, verify_resources
from collect import boot, capture, emit
from local_engines import executable, load
from local_meter import Guard, files
from protocol import FROZEN, PUBLISHED, RELEASES, digest, policy, registered, require
from peers import sha
from yago_cases import encoded

SCALE, SUBJECT = "expanded", "candidate"
A, B = "default", "auto"
ORDER = [A, B, B, A, B, A, A, B]


def contract():
    return dict(format="yago-http-sensitivity-v1", scale=SCALE, subject=SUBJECT, order=ORDER,
                panel=FROZEN[SCALE], revision=RELEASES[SUBJECT], policy=policy())


def subset():
    data, specs, texts = registered(SCALE)
    active = {k: s for k, s in specs.items() if k.startswith("id-") or k in ("graph", "predicates")}
    require(len(active) == 108, "unexpected positive packet size")
    return data, active, texts


def collect(args):
    data, specs, texts = subset()
    graph = args.panel / f"{SCALE}.nt"
    require(digest(graph) == data["nt"], "different graph")
    binary = digest(executable(args.candidate, RELEASES[SUBJECT]))
    root = args.output
    root.mkdir(mode=0o700)
    (root / "bodies").mkdir()
    plan = dict(contract(), binary=binary, boot=boot(), start_ns=time.time_ns(), source=digest(Path(__file__)))
    with (root / "raw.jsonl").open("x") as stream, TemporaryDirectory(dir=root) as directory:
        emit(stream, event="header", **plan)
        work = Path(directory)
        (work / "tmp").mkdir()
        metrics, blocked = {}, None
        try:
            with Guard(work) as guard:
                metrics["scratch"] = guard.metrics
                load(args, SUBJECT, graph, work, root, metrics, guard)
                metrics["store"] = files(work / "db")
                guard.check()
        except Exception as exc:
            blocked = type(exc).__name__
            (root / "build.error").write_text(traceback.format_exc())
        emit(stream, event="build", metrics=metrics, blocked=blocked, epoch_ns=time.time_ns())
        for i, arm in enumerate(ORDER):
            require(boot() == plan["boot"], "changed boot")
            logs = root / str(i)
            logs.mkdir()
            reason, guard = blocked, None
            if not reason:
                try:
                    guard = Guard(work, continuing=True)
                except ValueError:
                    reason = "scratch"
            if guard:
                with guard:
                    capture(args, SUBJECT, work, logs, stream, SCALE, guard, specs, texts, arm, reason)
            else:
                capture(args, SUBJECT, work, logs, stream, SCALE, None, specs, texts, arm, reason)
            emit(stream, event="meter", arm=arm, subject=SUBJECT, scale=SCALE, scratch=guard.metrics if guard else None)
        require(digest(graph) == data["nt"] and digest(executable(args.candidate, plan["revision"])) == binary
                and boot() == plan["boot"], "campaign inputs changed")
        emit(stream, event="complete", boot=plan["boot"], end_ns=time.time_ns())


def analyze(data):
    original = json.loads((PUBLISHED / "summary.json").read_bytes())
    _, specs, _ = subset()
    states, cache, servers = Counter(), {}, []
    observations = {A: defaultdict(list), B: defaultdict(list)}
    with replay(data) as (header, take):
        require(all(header[k] == v for k, v in contract().items()) and sha(header["binary"])
                and sha(header["source"]) and sha(header["boot"]), "sensitivity protocol")
        build = take("build")
        good = build["blocked"] is None
        verify_resources(build["metrics"], SUBJECT, good)
        expected = original["graphs"][SCALE]["builds"][SUBJECT]["metrics"]["snapshot"]
        require(not good or build["metrics"]["snapshot"] == expected, "snapshot differs from main experiment")
        for arm in ORDER:
            tag = dict(scale=SCALE, subject=SUBJECT, arm=arm)
            rows, finish = segment(take, tag, good, build, specs, data["bodies"], cache)
            result = measure(rows, finish, data["bodies"], specs)
            states.update(result["states"])
            medians = {k: v for k, v in result["medians_ns"].items() if k.startswith("id-")}
            warm = [r for r in rows if r["label"] in medians and r["phase"].startswith("warm-")]
            for row in warm:
                observations[arm][row["label"]].append(row["ns"])
            servers.append(dict(arm=arm, states=result["states"], stats=finish["stats"],
                                slow=sum(r["ns"] > 10_000_000 for r in warm), warm=service(warm), medians_ns=medians))
    pairs = []
    for i in range(0, len(servers), 2):
        matched = {s["arm"]: s["medians_ns"] for s in servers[i:i + 2]}
        pairs.append(contrast(matched[A], matched[B], specs)["matched"])
    # Require 3 exact eligible observations on every process for this arm.
    pooled = {a: {k: median(values) for k, values in rows.items() if len(values) == 3 * ORDER.count(a)}
              for a, rows in observations.items()}
    return dict(states=states, servers=servers, pairs=pairs, pooled=contrast(pooled[A], pooled[B], specs),
                same_binary=header["binary"] == original["header"]["tools"][SUBJECT]["sha256"],
                same_boot=header["boot"] == original["header"]["boot"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    run = sub.add_parser("run")
    for name in ("panel", "candidate", "output"):
        run.add_argument(name, type=lambda path: Path(path).resolve())
    check = sub.add_parser("check")
    check.add_argument("source", type=Path)
    check.add_argument("report", type=Path)
    check.add_argument("--pack", type=Path)
    args = parser.parse_args()
    if args.mode == "run":
        collect(args)
        return
    data = from_run(args.source) if args.pack else unpack(args.source)
    report = analyze(data)
    if args.pack:
        archive(data, args.pack)
        with args.report.open("xb") as stream:
            stream.write(encoded(report))
    else:
        require(encoded(report) == args.report.read_bytes(), "sensitivity report changed")
    print(report["states"], report["pooled"]["matched"])


if __name__ == "__main__":
    main()
