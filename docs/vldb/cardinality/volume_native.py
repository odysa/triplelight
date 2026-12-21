"""Full synthetic linked-bag diagnostic on one isolated worker at a time."""
import argparse
import json
from pathlib import Path

from . import volume_cases, volume_fixtures, volume_probe
from prepare import digest


def run(folder, directory, mode):
    revision, binaries = volume_probe.verified(folder)
    directory.mkdir()
    suites = {}
    for label in volume_cases.SUITES:
        work = directory / label
        graph, cases = volume_cases.bags(label)
        raw = "".join(" ".join(row) + " .\n" for row in graph).encode()
        env = volume_probe.build(folder, work, raw)
        probes = [volume_fixtures.graph_test(graph)[0], *(q for q, _ in cases)]
        replies = volume_probe.worker_replies(mode, folder / volume_probe.MODES[mode], work, env, len(graph), probes)
        outcome = volume_fixtures.compare(replies, graph, cases)
        suites[label] = dict(source_sha256=digest(raw), **outcome)
    return dict(format="wd-path-native-v1", revision=revision, binaries=binaries, suites=suites,
                limits=volume_probe.LIMITS, mode=mode)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("native", type=Path)
    args.add_argument("scratch", type=Path)
    args.add_argument("--mode", choices=sorted(volume_probe.MODES), default="ids")
    options = args.parse_args()
    print(json.dumps(run(options.native, options.scratch, options.mode), sort_keys=True, indent=2))
