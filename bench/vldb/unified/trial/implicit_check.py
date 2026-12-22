"""Check charged implicit headers at every width transition on a two-hop product."""

import argparse
import json
import os
from pathlib import Path
import struct
import subprocess

import roles


def require(ok, context):
    if not ok:
        raise ValueError(str(context))


def invariant(row):
    # Hash-ordered Meeting probes may differ across processes. Use the
    # Forward and Reverse schedules so every other field is paired exactly.
    copy = json.loads(json.dumps(row))
    for key in ("ns", "open_ns", "guard"):
        del copy[key]
    copy.pop("terminal", None)
    del copy["prepare"]["ns"]
    del copy["selection"]["cursor_extra"]
    del copy["selection"]["extra_peak"]
    del copy["rank_mask"]["aligned"]
    return copy


def check(binary, root, guards=("small", "implicit")):
    root.mkdir()
    env = dict(
        os.environ,
        TL_SUCCINCT_CUTS="span",
        TL_FIBER_GAP="bounded",
        TL_FIBER_WALK="both",
    )
    for n in (7, 16, 17, 31, 32, 33, 63, 64, 65, 127, 128, 129):
        source = root / f"{n}.triples"
        left, right = list(range(1, n + 1)), list(range(500, 500 + n))
        triples = (
            [(i, 0, i) for i in left + right]
            + [(i, 0, 300) for i in left]
            + [(300, 0, i) for i in right]
        )
        source.write_bytes(b"".join(struct.pack("<QQQ", *t) for t in sorted(triples)))
        for arm in ("G-role", "G-joint"):
            image = root / f"{n}.{arm}"
            with image.with_suffix(".build." + arm).open("xb") as out:
                subprocess.run(
                    [binary, arm, "build", source, image],
                    env=env,
                    stdout=out,
                    check=True,
                )
            for policy in ("Forward", "Reverse"):
                common = None
                for guard in guards:
                    key = f"{image.name}.{policy}.{guard}"
                    request = root / (key + ".json")
                    job = dict(
                        predicate=0,
                        left=[[i, 1] for i in reversed(left)],
                        right=[[i, 2] for i in reversed(right)],
                        star=False,
                        projection="Marks",
                        policy=policy,
                        positions=True,
                        mask_words=4096,
                        owner_keys=4096,
                        retire=True,
                        records=100000,
                        guard=guard,
                    )
                    request.write_text(json.dumps(job, sort_keys=True))
                    raw = subprocess.check_output(
                        [binary, arm, "reach", image, request], env=env
                    )
                    request.with_suffix(".answer").write_bytes(raw)
                    row = json.loads(raw)
                    roles.check_mask(row, guard)
                    roles.check_lookup(row, guard)
                    roles.check_terminal(row, guard)
                    require(
                        row["mass"] == str(2 * n * n)
                        and row["rank_mask"]["largest_axis"] == n
                        and row["guard"] == guard,
                        key,
                    )
                    paired = invariant(row)
                    if common is not None:
                        require(common == paired, key)
                    else:
                        common = paired
                    print(
                        key, row["mass"], row["selection"]["cursor_extra"], flush=True
                    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker", type=Path)
    parser.add_argument("output", type=Path)
    pair_args = parser.add_mutually_exclusive_group()
    pair_args.add_argument(
        "--borrowed",
        action="store_true",
        help="pair the implicit guard with a deadline borrowed from its live row",
    )
    pair_args.add_argument(
        "--sealed",
        action="store_true",
        help="pair the inline and detachable traversal bodies on the same worker",
    )
    args = parser.parse_args()
    pair = ("implicit", "borrowed") if args.borrowed else ("small", "implicit")
    if args.sealed:
        pair = ("borrowed", "sealed")
    check(args.worker.resolve(), args.output, pair)
