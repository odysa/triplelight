"""Fresh measured attempts replaying every original argument. No clocks."""

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import registry as reg
from registry import HERE, compact, digest, probes, report, require, study
import grid
import probe

LEDGER = 12 << 20
CORE = ("point", "window")
METRICS = ("bytes", "4096", "16384", "calls")


def register(tiny, with_grid, old):
    inputs, records = reg.reference(tiny, old)
    plan = reg.population(tiny)
    note = dict(
        kit=reg.package(HERE),
        tiny=tiny,
        control=reg.MINIATURE if tiny else reg.ORIGINAL,
        inputs=inputs,
        arms=list(CORE) + (["grid", "large"] if with_grid else []),
        advice_plan=grid.layout(plan)[1] if with_grid else None,
    )
    return note, records, plan


def validated(stack, path, expected, size):
    require(not path.is_symlink() and path.is_file(), "regular file")
    f = stack.enter_context(path.open("rb", buffering=0))
    identity = study.identity(f)
    require(identity[2] == size, "wrong length")
    require(file_digest(f, "sha256").hexdigest() == expected, "bad image digest")

    def check():
        require(study.identity(f) == study.identity_path(path) == identity, "unstable image")

    check()
    stack.callback(check)
    return f.fileno()


def acquire(out, image, regis, records, plan):
    inputs = regis["inputs"]
    with ExitStack() as stack:
        fd = validated(stack, image, inputs["coarse"], inputs["coarse_bytes"])
        side = None
        if "grid" in regis["arms"]:
            sig = bytes.fromhex(inputs["coarse"])
            path = out / "grid.bin"
            bill = grid.build(fd, plan, sig, path)
            study.put(out / "build.json", compact(bill))
            side = (validated(stack, path, bill["digest"], bill["space"]["total"]), sig)
        with (out / "ledger.jsonl").open("xb") as f:
            for row, rec in records:
                peer = rec["partner"]
                for j, item in enumerate(rec["records"]):
                    op, args = item["op"], item["args"]
                    log = dict(i=row["i"], j=j, op=op, args=args, partner=peer)
                    log["coarse"] = probes.attempt(fd, "coarse", row, peer, op, args)
                    for arm in regis["arms"]:
                        try:
                            log[arm] = probe.attempt(fd, row, peer, op, args, arm, side)
                        except Exception as exc:
                            log[arm] = dict(error=type(exc).__name__ + " " + str(exc)[:160])
                    f.write(compact(log))
                    f.flush()
                    require(f.tell() <= LEDGER, "ledger ceiling")
            os.fsync(f.fileno())


def cost(record):
    files = [record["cost"]]
    if "advice" in record:
        files.append(record["advice"])
    for meter in files:
        report.check_cost(meter)
    # A page touched in both files counts twice. Repeated pages within a
    # file count once. Physical calls and repeat bytes always count.
    total = (
        sum(f["bytes"] for f in files),
        sum(f["4096"]["distinct"] for f in files),
        sum(f["16384"]["distinct"] for f in files),
        sum(f["pread_calls"] for f in files),
    )
    require(total[0] <= 32 << 20 and total[3] <= 65536, "combined probe cap")
    return total


def scopes(op, args, n):
    yield "*"
    yield op
    if op == "pos":
        yield "pos_edge" if args[0] in (0, n - 1) else "pos_interior"
    if op.startswith(("count_", "star_", "cross_")):
        yield "window_ops"
    if op in ("select", "uniform_select") or op == "pos":
        yield "inverse_ops"


def reduce(regis, records, ledger):
    arms = regis["arms"]
    entries = iter(ledger.splitlines())
    groups = defaultdict(list)
    failures = []
    paired = [
        ["frame", "request", "mode", "op", "arm", *METRICS, "hint_bytes", "hint_pages_4096"]
    ]
    regions = Counter()
    requests = attempts = negative = 0
    for row, rec in records:
        mode, n = row["mode"], row["n"]
        for j, base in enumerate(rec["records"]):
            raw = next(entries)
            x = json.loads(raw)
            op = x["op"]
            require(
                raw + b"\n" == compact(x)
                and set(x) == {"i", "j", "op", "args", "partner", "coarse", *arms}
                and (x["i"], x["j"], op, x["args"], x["partner"])
                == (row["i"], j, base["op"], base["args"], rec["partner"]),
                "request identity",
            )
            requests += 1
            negative += op in report.NEGATIVE
            if compact(x["coarse"]) != compact(base["coarse"]):
                failures.append([row["i"], j, "coarse", "control drift"])
            ref = cost(base["seg"])
            baseline = cost(base["coarse"])
            for name in arms:
                a = x[name]
                try:
                    require("value" in a and "error" not in a, a.get("error", "missing value"))
                    require(
                        set(a).issubset({"cost", "advice", "value"})
                        and compact(a["value"]) == compact(base["oracle"]["value"]),
                        "answer",
                    )
                    require(name in ("grid", "large") or "advice" not in a, "storage leakage")
                    if mode == "I":
                        require(a == base["coarse"], "I control drift")
                    new = cost(a)
                    paid = a.get("advice")
                    if paid:
                        require(mode in "FH" and n > 512, "unexpected advice")
                    attempts += 1
                except (KeyError, ValueError, TypeError) as exc:
                    failures.append([row["i"], j, name, str(exc)[:160]])
                    continue
                paired.append(
                    [
                        row["i"],
                        j,
                        mode,
                        op,
                        name,
                        *new,
                        paid["bytes"] if paid else 0,
                        paid["4096"]["distinct"] if paid else 0,
                    ]
                )
                for m in [a["cost"]] + ([paid] if paid else []):
                    for region, amount in m["by_region"].items():
                        regions[name, mode, region] += amount
                for family in (mode, "*", "FH") if mode in "FH" else (mode, "*"):
                    for group in scopes(op, x["args"], n):
                        groups[name, family, group].append((row["i"], j, new, baseline, ref))
    require(next(entries, None) is None, "extra record")
    totals = [
        [
            "arm",
            "family",
            "op",
            "unit",
            "n",
            "seg",
            "coarse",
            "new",
            "new_vs_coarse",
            "new_vs_seg",
            "less",
            "same",
            "more",
            "max_increase",
            "worst_frame",
            "worst_request",
        ]
    ]
    for (name, family, group), lst in sorted(groups.items()):
        for k, unit in enumerate(METRICS):
            diffs = [(v[k] - b[k], i, j) for i, j, v, b, s in lst]
            n = len(lst)
            a = sum(v[k] for _, _, v, _, _ in lst)
            b = sum(v[k] for _, _, _, v, _ in lst)
            s = sum(v[k] for _, _, _, _, v in lst)
            counts = [
                sum((d > 0) - (d < 0) == sign for d, _, _ in diffs) for sign in (-1, 0, 1)
            ]
            delta, i, j = max(diffs)
            totals.append(
                [
                    name,
                    family,
                    group,
                    unit,
                    n,
                    s,
                    b,
                    a,
                    f"{a / b:.6f}",
                    f"{a / s:.6f}",
                    *counts,
                    delta,
                    i,
                    j,
                ]
            )
    bill = [["arm", "mode", "region", "bytes"]] + [[*k, v] for k, v in sorted(regions.items())]
    status = dict(
        requests=requests,
        negative=negative,
        matches=attempts,
        failures=failures,
        passed=not failures and attempts == requests * len(arms),
    )
    tables = {
        "summary.tsv": report.tsv(totals),
        "paired.tsv": report.tsv(paired),
        "regions.tsv": report.tsv(bill),
    }
    return status, tables


def seal(out, registration, records, write):
    path = out / "ledger.jsonl"
    require(path.stat().st_size <= LEDGER, "ledger limit")
    log = path.read_bytes()
    status, tables = reduce(registration, records, log)
    pins = {"ledger.jsonl": digest(log), "registration.json": digest(compact(registration))}
    require(
        (out / "registration.json").read_bytes() == compact(registration), "registration digest"
    )
    for name, raw in tables.items():
        if write:
            study.put(out / name, raw)
        require((out / name).read_bytes() == raw, "report drift " + name)
        pins[name] = digest(raw)
    if "grid" in registration["arms"]:
        build = (out / "build.json").read_bytes()
        bill = json.loads(build)
        require(
            bill["space"] == registration["advice_plan"]
            and bill["read"] == sum(bill["by_region"].values()),
            "build arithmetic",
        )
        pins["build.json"] = digest(build)
        pins["grid.bin"] = bill["digest"]
        with ExitStack() as stack:
            validated(stack, out / "grid.bin", bill["digest"], bill["space"]["total"])
    receipt = compact(dict(status=status, hashes=pins))
    if write:
        study.put(out / "receipt.json", receipt)
    require((out / "receipt.json").read_bytes() == receipt, "receipt")
    return digest(receipt), status


def run(args):
    if args.action == "audit":
        reg.schedule.read(args.out / "receipt.json", args.pin)
        saved = json.loads((args.out / "registration.json").read_bytes())
        registration, records, _ = register(
            saved["tiny"], "grid" in saved["arms"], args.control
        )
        pin, status = seal(args.out, registration, records, False)
    else:
        tiny = args.action == "tiny"
        registration, records, plan = register(tiny, tiny or args.grid, args.control)
        for root in (args.control, args.image.parent):
            require(
                not args.out.resolve().is_relative_to(root.resolve()), "keep inputs immutable"
            )
        args.out.mkdir()
        require(shutil.disk_usage(args.out).free >= 64 << 20, "workspace cap")
        study.put(args.out / "registration.json", compact(registration))
        acquire(args.out, args.image, registration, records, plan)
        pin, status = seal(args.out, registration, records, True)
    print(json.dumps(dict(receipt=pin, **status), sort_keys=True))
    return 0 if status["passed"] else 2


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("tiny", "real"):
        ap = sub.add_parser(name)
        ap.add_argument("control", type=Path, help="original points dist")
        ap.add_argument("image", type=Path, help="validated coarse image")
        ap.add_argument("out", type=Path, help="fresh destination")
        ap.add_argument("--grid", action="store_true", help="also build and charge grid")
    audit = sub.add_parser("audit")
    audit.add_argument("control", type=Path)
    audit.add_argument("out", type=Path)
    audit.add_argument("pin")
    sys.exit(run(parser.parse_args()))
