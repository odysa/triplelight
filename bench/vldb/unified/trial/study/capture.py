"""Archive the ordered relation pilots and the paired positive process matrix."""

import argparse
import json
import lzma
from pathlib import Path
import re

from resources import identity

GRAPHS = ("compact", "expanded")
BASICS = ("native", "A", "B", "C", "D", "E", "F", "one", "cyclic", "six")


def text(path):
    value = path.read_bytes().decode("utf-8")
    if "/Users/" in value or "/private/tmp/" in value:
        raise ValueError("unexpected local path")
    return value


def log(path):
    body = text(path)
    if "/var/folders/" not in body:
        return body
    # Pilot scratch directory diagnostic includes a temporary path and PID.
    return re.sub(r"/var/folders/\S+", "<scratch>", body)


def current(folder):
    runs = {}
    for f in sorted(folder.iterdir()):
        if f.name == "design.json":
            continue
        receipt = text(f / "receipt.json")
        phases = []
        for g in sorted(f.iterdir()):
            if g.name in {"receipt.json", "image"}:
                continue
            if g.name != str(len(phases)):
                raise ValueError("unrecognized phase")
            phases.append(dict(stdout=text(g / "stdout"), stderr=log(g / "stderr")))
        runs[f.name] = dict(
            receipt=receipt,
            phases=phases,
            image=identity(f / "image") if (f / "image").exists() else None,
        )
    return dict(design=text(folder / "design.json"), runs=runs)


def pilots(root, early, graph):
    folder = root / graph
    runs = {}
    for arm in BASICS:
        prefix = folder / arm
        source = folder / "attached" if arm == "native" else prefix / "probes"
        run = dict(
            mixed=text(source),
            mixed_log=log(source.with_suffix(".error")),
            positive=text(early / f"{graph}-{arm}"),
            positive_log=log(early / f"{graph}-{arm}.err"),
        )
        if arm != "native":
            run.update(
                build=text(prefix / "build"),
                build_log=log(prefix / "build.error"),
                image=identity(prefix / "image"),
            )
        runs[arm] = run
    return dict(
        binary=identity(root / "bin"),
        queries=text(folder / "queries.json"),
        expected=text(folder / "expected.json"),
        runs=runs,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ["pilot", "positive", "matrix", "dest"]:
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    for graph in GRAPHS:
        doc = dict(
            schema="unified-yago-1",
            graph=graph,
            pilot=pilots(args.pilot, args.positive, graph),
            matrix=current(args.matrix / graph),
            revision=text(args.matrix / "revision").strip(),
            binary=identity(args.matrix / "bin"),
        )
        body = json.dumps(doc, separators=(",", ":"), sort_keys=True).encode()
        output = args.dest / (graph + ".json.xz")
        with output.open("xb") as f:
            f.write(lzma.compress(body, preset=4))
        print(output.name, identity(output))


if __name__ == "__main__":
    main()
