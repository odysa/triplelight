"""Run the two signed capacity boundaries on real fibers in both orientations."""

from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

import roles
from roles import require

REFERENCE = "baf961818d45c02eb7c96466b60e25c0d1e8c108e888bdfdab1da3fe043636c3"


def verified(folder, name, digest):
    data = (folder / name).read_bytes()
    require(sha256(data).hexdigest() == digest, name)
    return data


def execute(worker, arm, stub, command, *inputs):
    result = subprocess.run(
        [worker, arm, command, *inputs],
        env={**os.environ, **roles.FLAGS},
        capture_output=True,
        check=False,
    )
    for ext, stream in (("stdout", result.stdout), ("stderr", result.stderr)):
        stub.with_name(stub.name + "." + ext).write_bytes(stream)
    require(not result.returncode and not result.stderr, stub.name)
    return result.stdout


def measure(worker, folder, root, name, arm, recipe):
    source = folder / name
    for file, pin in recipe["files"].items():
        verified(source, file, pin)
    packet = json.loads((source / "packet.json").read_bytes())
    counts = recipe["prices"]
    stem = name + "." + arm
    image = root / (stem + ".image")
    execute(worker, arm, root / (stem + ".build"), "build", source / "rows.bin", image)
    for guard, field in (("borrowed", "old"), ("sealed", "released")):
        demand = roles.validate(packet, guard=guard)
        bound = counts[field]
        for cap in (bound, bound - 1, 2048):
            request = dict(
                demand,
                star=False,
                projection="Raw",
                policy="Meeting",
                positions=True,
                mask_words=4096,
                owner_keys=4096,
                retire=True,
                records=cap,
                guard=guard,
            )
            key = f"{stem}.{guard}.{cap}"
            path = root / (key + ".json")
            path.write_text(json.dumps(request, sort_keys=True))
            answer = json.loads(execute(worker, arm, root / key, "reach", image, path))
            result = roles.check(
                answer, request, counts["mass"], arm == "G-joint", diagonal=0
            )
            require(result == ("ok" if cap >= bound else "query-Budget"), key)
            search = answer["search"]
            require(search["peak_records"] <= cap, key)
            if result == "ok":
                require(
                    search["peak_records"] == bound
                    and search["events"] == counts["events"]
                    and search["ends"] == counts["ends"],
                    key,
                )
            print(key, result, search["peak_records"], flush=True)


def run(worker, folder, root):
    plans = json.loads(verified(folder.parent, "terminal-case-prices.json", REFERENCE))
    root.mkdir()
    for name, recipe in plans.items():
        for arm in ("G-role", "G-joint"):
            measure(worker, folder, root, name, arm, recipe)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for arg in ("worker", "fixture", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    run(args.worker.resolve(), args.fixture, args.output)
