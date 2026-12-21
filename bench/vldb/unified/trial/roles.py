"""Freeze and check a full role-policy product on one immutable image."""

import argparse
from itertools import product
import json
from pathlib import Path
import platform

if __package__:
    from .resources import identity, run
else:
    from resources import identity, run

ORDERS = ("Meeting", "Paired", "Early", "Forward", "Reverse")
MODES = ("Raw", "Group", "Coalesced", "Cells", "Marks", "Stream")
FLAGS = {"TL_SUCCINCT_CUTS": "span", "TL_FIBER_GAP": "bounded", "TL_FIBER_WALK": "both"}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def validate(q):
    require(
        q["schema"] in {"ordered-positive-17-v1", "ordered-positive-product-v1"}
        and q["outer"] == "left",
        "format",
    )
    left, right, d = q["left"], q["right"], q["distance"]
    for bag in (left, right):
        if q["schema"] == "ordered-positive-17-v1":
            require(len(bag) == 17, "wrong fixed width")
        require(bag and bag == sorted(bag), "bag order")
        for x, w in bag:
            require(
                type(x) is int and 0 <= x < 2**64 and type(w) is int and w > 0, "term"
            )
    require(
        len(d) == len(left) and all(len(row) == len(right) for row in d),
        "distance matrix",
    )
    require(all(type(x) is int and x >= 0 for row in d for x in row), "distance")
    mass = [
        left[i][1] * right[j][1]
        for i, j in product(range(len(left)), range(len(right)))
        if d[i][j]
    ]
    require(len(mass) == q["pairs"] and sum(mass) == q["positive"], "mass")
    return {k: q[k] for k in ("left", "right", "predicate")}


def check(row, request, expected, joint):
    require(row["schema"] == "fiber-reach-v2", "reader version")
    require(row["positions"] == request["positions"], "navigation")
    require(row.get("reuse") == request.get("reuse"), "reuse")
    require(row.get("support") == request.get("support"), "support")
    for choice in ("retire", "defer"):
        require(row.get(choice, False) == request.get(choice, False), choice)
    require(row["arm"] == ("joint" if joint else "role") + "-fibers", "arm")
    require(all(row[k] == request[k] for k in ("policy", "projection")), "variant")
    if "failure" in row:
        require("mass" not in row, "partial answer")
        return row["failure"]
    require(row["mass"] == str(expected), "weighted answer mismatch")
    counters = row["search"]
    f, r = counters["events"]
    policy = request["policy"]
    if policy in {"Paired", "Meeting"}:
        require(f == r == counters["rounds"], "unbalanced round")
    if policy in {"Forward", "Reverse"}:
        require(f + r == counters["rounds"], "one-way rounds")
        require((r if policy == "Forward" else f) == 0, "orientation")
    require(counters["peak_records"] <= request["records"], "logical budget")
    require(
        counters["ends"] <= f + r and counters["reuse"] <= counters["pairs"], "charges"
    )
    return "ok"


def save(path, value):
    with path.open("x") as stream:
        print(json.dumps(value, separators=(",", ":"), sort_keys=True), file=stream)


def launch(args):
    q = json.loads(args.packet.read_bytes())
    bags = validate(q)
    flags = dict(
        star=False,
        mask_words=args.mask_words,
        owner_keys=args.owner_keys,
        records=args.records,
        positions=args.positions,
    )
    for key in ("retire", "defer"):
        if getattr(args, key):
            flags[key] = True
    if args.support:
        require(args.retire, "support filtering needs retirement")
        flags["support"] = args.support
    if args.reuse:
        require(args.support, "reuse requires support")
        flags["reuse"] = args.reuse
    jobs = list(product(args.policies, args.modes))
    require(jobs and len(jobs) == len(set(jobs)), "launch schedule")
    pins = {k: identity(getattr(args, k)) for k in ("image", "packet", "binary")}
    arm = "G-joint" if args.joint else "G-role"
    args.output.mkdir()
    plan = dict(
        schema="fiber-campaign-v1",
        pins=pins,
        settings=FLAGS,
        timeout=args.timeout,
        arm=arm,
        jobs=jobs,
        flags=flags,
        os=platform.system(),
        arch=platform.machine(),
    )
    save(args.output / "plan.json", plan)
    failed = False
    for slot, (policy, projection) in enumerate(jobs):
        folder = args.output / str(slot)
        folder.mkdir()
        request = dict(bags, **flags, policy=policy, projection=projection)
        command = folder / "request.json"
        save(command, request)
        meta = run(
            folder,
            [args.binary, arm, "reach", args.image, command],
            FLAGS,
            args.timeout,
        )
        save(folder / "resources.json", meta)
        status = meta["status"]
        if status == "ok":
            try:
                row = json.loads((folder / "stdout").read_bytes())
                status = check(row, request, q["positive"], args.joint)
            except (KeyError, TypeError, ValueError) as error:
                status = "invalid: " + str(error)
        failed |= status != "ok"
        save(folder / "verdict.json", status)
        print(args.output.name, policy, projection, status, flush=True)
    require(pins == {k: identity(getattr(args, k)) for k in pins}, "changed inputs")
    return int(failed)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("binary", "image", "packet", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--policies", choices=ORDERS, nargs="+", default=ORDERS)
    p.add_argument("--modes", choices=MODES, nargs="+", default=MODES)
    p.add_argument("--positions", action="store_true")
    p.add_argument("--retire", action="store_true")
    p.add_argument("--defer", action="store_true")
    p.add_argument(
        "--support", choices=("support", "last", "exhaust", "saturate", "either")
    )
    p.add_argument(
        "--reuse",
        choices=(
            "separate",
            "leader",
            "minimum",
            "raw",
            "joint",
            "epoch",
            "minseed",
            "epochseed",
            "minlate",
            "epochlate",
            "minunit",
            "epochunit",
            "minsplit",
            "epochsplit",
            "min8",
            "min64",
            "minall",
            "epoch8",
            "epoch64",
            "epochall",
        ),
    )
    p.add_argument("--joint", action="store_true")
    p.add_argument("--timeout", type=int, default=180)
    p.add_argument("--mask-words", type=int, default=2**19)
    p.add_argument("--owner-keys", type=int, default=2**20)
    p.add_argument("--records", type=int, default=2**22)
    options = p.parse_args()
    require(
        options.timeout > 0
        and min(options.records, options.mask_words, options.owner_keys) >= 0,
        "limit",
    )
    raise SystemExit(launch(options))
