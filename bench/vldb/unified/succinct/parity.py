"""Compare A12 and A17 with their original settings and pinned training graphs.

Audit stored profiles without Git by default. --data and --output rebuild both
drivers from history. Pass --driver to test another binary against the same
byte-level baseline with no historical Git objects required.
"""

import argparse
import csv
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile

from evidence import DUMPS, RESULTS, SYNTHETIC, assemble, read, require, stem

FIXTURES = (*SYNTHETIC, *DUMPS)
ARMS = ("default", "priced-256", "signed-64", "priced-4096")
PINNED = RESULTS / "parity-a12-a17"
COST = ("image", "payload", "navigation", "replicas", "framing")


def expected():
    with (PINNED / "digests.csv").open() as fp:
        rows = list(csv.reader(fp))
    digests = {(name, arm): value for name, arm, value in rows}
    wanted = {(stem(graph), arm) for graph in FIXTURES for arm in ARMS}
    require(len(rows) == len(wanted) and set(digests) == wanted, "parity manifest coverage")
    require(all(len(bytes.fromhex(value)) == 32 for value in digests.values()), "bad SHA-256")
    return digests


def audit(folder, labels):
    digests = expected()
    for graph in FIXTURES:
        name = stem(graph)
        for arm in ARMS:
            records = [read(folder / f"{label}-{name}-{arm}.build")[0] for label in labels]
            baseline = "a5" if arm == "default" else f"a12-{arm}"
            original, _ = read(RESULTS / baseline / f"{name}.csv")
            for meta in records:
                require(all(meta[k] == original[k] for k in COST), (graph, arm, meta))
        meta, rows = read(folder / f"{name}.csv")
        original, control = read(RESULTS / "a12-priced-256" / f"{name}.csv")
        require(all(meta[k] == original[k] for k in COST), (graph, meta))
        require(len(rows) == 24 and rows.keys() == control.keys(), graph)
        for op, result in rows.items():
            require(all(result[k] == control[op][k] for k in ("calls", "matched")), (graph, op))
    print(f"Checked {len(digests)} image profiles and {len(FIXTURES) * 24} operation counts.")


def settings(arm):
    if arm == "default":
        return {}
    policy, budget = arm.split("-")
    return dict(TL_SUCCINCT_BUILD="fused", TL_SUCCINCT_SEEK="pair",
                TL_SUCCINCT_SLICES=policy, TL_SUCCINCT_LEAVES=budget)


def replay(data, output, driver):
    digests = expected()
    sources = {}
    for name, (n, digest) in DUMPS.items():
        path = data / f"l4-pilot-{name}/rows.bin"
        require(sha256(path.read_bytes()).hexdigest() == digest, path)
        sources[name] = [f"@{path}", str(n), "512"]
    output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as temp:
        scratch = Path(temp)
        runners = {}
        if driver:
            runners["candidate"] = driver.resolve()
        else:
            for label, version in (("a12", "a12-priced-256"), ("a17", "a17-off")):
                stage = scratch / label
                stage.mkdir()
                runners[label] = assemble(stage, version, "uniform")
        candidate = runners["candidate" if driver else "a17"]
        image = scratch / "image"
        for graph in FIXTURES:
            params = sources.get(graph, [graph, "1000000", "128"])
            name = stem(graph)
            for arm in ARMS:
                for label, binary in runners.items():
                    path = output / f"{label}-{name}-{arm}.build"
                    with path.open("xb") as out:
                        subprocess.run([binary, *params, "build", image],
                                       env=settings(arm), stdout=out, check=True)
                    require(sha256(image.read_bytes()).hexdigest() == digests[name, arm], path)
                    require(image.stat().st_size == int(read(path)[0]["image"]), path)
                    image.unlink()
            with (output / f"{name}.csv").open("xb") as out:
                subprocess.run([candidate, *params], env=settings("priced-256"), stdout=out, check=True)
    print(f"SHA-256 matches across {len(runners) * len(digests)} source/graph/setting images.")
    audit(output, runners)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--driver", type=Path)
    args = parser.parse_args()
    audit(PINNED, ("a12", "a17"))
    if args.data or args.output or args.driver:
        if not (args.data and args.output):
            parser.error("replay needs both --data and --output")
        replay(args.data, args.output, args.driver)
