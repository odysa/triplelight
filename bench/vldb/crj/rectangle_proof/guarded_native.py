"""Compare generated small G-role workloads against an external frozen G15 worker."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from struct import pack
import subprocess

from .guarded_cases import profiles
from .guarded_checks import jobs, stress
from .guarded_graph import scalar
from .guarded_scan import Control


FLAGS = {"TL_SUCCINCT_CUTS": "span", "TL_FIBER_GAP": "bounded", "TL_FIBER_WALK": "both"}


def _actual(row):
    search, plan = row["search"], row["selection"]
    result = dict(count=int(row["mass"]), diagonal=int(search["diagonal"]),
                  events=2*search["rounds"], calls=search["pairs"],
                  starts0=search["starts"][0], starts1=search["starts"][1],
                  reused=search["reuse"], meetings=search["meetings"], ends=search["ends"])
    result.update({k: plan[k] for k in ("left", "right", "comparisons", "cells", "collisions")})
    if row["guard"] == "combined":
        fold = row["fold"]
        if fold["overflow_fallback"]:
            raise ArithmeticError("unexpected overflow")
        result.update({"fold_"+k: fold[k] for k in ("checks", "credited", "slots", "rows",
                                                    "capacity", "hits")})
        result.update(tested=fold["tested"], rejected=fold["rejected"])
    if search["events"] != [search["rounds"]]*2 or plan["fallback"]:
        raise ArithmeticError("unexpected guard plan")
    return result


def _serialize(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":")).encode()


def _command(program, args, out):
    result = subprocess.run([program, "G-role", *args], env={**os.environ, **FLAGS},
                            capture_output=True, timeout=60, check=False)
    out.write_bytes(result.stdout)
    out.with_suffix(".err").write_bytes(result.stderr)
    result.check_returncode()
    return json.loads(result.stdout)


def _cases():
    for name, data in stress():
        yield name, data, jobs()
    for n in (127, 384):
        for name, data in profiles(n).items():
            yield f"{name}-{n}", data, [dict(star=False, meeting=True, projection="Marks")]


def replay(program, directory, cases=None):
    directory.mkdir()
    failures = []
    digest = sha256()
    runs = rows = 0
    for name, data, settings in (_cases() if cases is None else cases):
        folder = directory/name
        folder.mkdir()
        g, a, b = data
        p = max(g.nodes)+1
        raw = b"".join(pack("<QQQ", x, p, y) for x, targets in sorted(g._edges[0].items())
                       for y in targets)
        source, image = folder/"rows.bin", folder/"image"
        source.write_bytes(raw)
        _command(program, ["build", source, image], folder/"build.out")
        rows += 1
        digest.update(sha256(raw).digest())
        for job in settings:
            for arm in ("selected", "combined"):
                model = Control(*data, **job, combined=arm == "combined")
                expected = model.run()
                if expected["count"] != scalar(*data, job["star"]):
                    raise ArithmeticError("control disagrees with closure")
                request = dict(left=a, right=b, predicate=p, guard=arm, star=job["star"],
                               retire=True, positions=True, projection=job["projection"],
                               policy="Meeting" if job["meeting"] else "Paired",
                               mask_words=2**19, owner_keys=2**20, records=2**22)
                req = folder/f"{runs}.json"
                req.write_bytes(_serialize(request))
                row = _actual(_command(program, ["reach", image, req], folder/f"{runs}.out"))
                digest.update(_serialize([name, request, row]))
                mismatch = {k: (expected[k], v) for k, v in row.items() if v != expected[k]}
                if mismatch:
                    failures.append(dict(name=name, **job, arm=arm, mismatch=mismatch))
                runs += 1
    print(json.dumps(dict(sha256=sha256(program.read_bytes()).hexdigest(),
                          payload=digest.hexdigest(), controls=runs, graphs=rows,
                          failures=failures), indent=2, sort_keys=True))
    if failures:
        raise ArithmeticError(f"{len(failures)} control disagreements")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker", type=Path)
    parser.add_argument("scratch", type=Path)
    suite = parser.add_mutually_exclusive_group()
    suite.add_argument("--bridge", action="store_true")
    suite.add_argument("--window", action="store_true")
    args = parser.parse_args()
    cases = None
    if args.bridge:
        from .guarded_bridge_cases import native
        cases = native()
    if args.window:
        from .guarded_window_cases import native
        cases = native()
    replay(args.worker.resolve(), args.scratch, cases)
