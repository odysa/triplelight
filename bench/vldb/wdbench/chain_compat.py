"""Compare old and factored component protocols on four deterministic small graphs."""

import argparse
from collections import Counter
from pathlib import Path
import subprocess
import tempfile

from component_driver import environment, exchange, reap
from component_plan import ARMS, MODES, STARTUP, digest, encoded, fixtures, print_json, require, stamp
from component_report import inspect, typed_fixture
from worker import deadline

FIXTURES = ("gap-small", "first-small", "duplicate-small", "direct-small")


def answers(binary, folder, case):
    graph = folder / "fixture.nt"
    raw = case.graph()
    graph.write_bytes(raw)
    child = subprocess.Popen([binary, "component-fixture-v1", graph], env=environment(),
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    replies = []
    complete = False
    try:
        with deadline(STARTUP):
            require(child.stdout.readline(256) == ("ready %d\n" % raw.count(b"\n")).encode(), "wrong graph")
        for delivery in MODES:
            for mode in ARMS:
                answer = exchange(child, delivery, mode, case.text(), {"x", "leaf", "z"})
                replies.append((delivery, mode, answer))
        complete = True
    finally:
        result = reap(child, not complete)
    require(result["exit"] == 0, "unclean exit")
    return replies


def compare(old, new):
    report = []
    failures = Counter()
    with tempfile.TemporaryDirectory() as tmp:
        for f in fixtures():
            if f.label not in FIXTURES:
                continue
            expected = typed_fixture(f)
            pair = [answers(exe, Path(tmp), f) for exe in (old, new)]
            for side, responses in enumerate(pair):
                for _, mode, answer in responses:
                    normalized = dict(answer, typed=list(answer["typed"]) if answer["typed"] else None)
                    failures.update(inspect(normalized, mode))
                    if normalized["typed"] != expected:
                        failures[f"incorrect_bag_{side}"] += 1
            for a, b in zip(*pair, strict=True):
                if encoded(a) != encoded(b):
                    failures["frame_difference"] += 1
            report.append(dict(label=f.label, assignments=len(pair[0]), legacy=stamp(pair[0]), current=stamp(pair[1])))
    require(len(report) == len(FIXTURES), "missing fixture")
    return dict(format="component-compat-v1", binaries=[digest(p.read_bytes()) for p in (old, new)],
                results=report, issues=failures)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("legacy", type=Path)
    cli.add_argument("current", type=Path)
    args = cli.parse_args()
    receipt = compare(args.legacy, args.current)
    print_json(receipt)
    require(not receipt["issues"], "component regression")
