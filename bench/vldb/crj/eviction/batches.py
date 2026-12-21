"""Reproduce aggregate dynamic intervals and work on the frozen ten batches.

The capture files remain private. Each published row is tied to its original
demand, trace, and bounded certificate body by digest. No query is timed.
"""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from ..oracle.graph import LimitExceeded
from ..prefixes.flow import Checked
from .capture import CAP, read, receipts
from .intervals import bounds
from .materialize import Cache
from .offline import calendar
from .schedule import serve


SLOTS = (64, 96, 128, 192, 256, 512)
RUNS = (128, 256)
POLICIES = ("flush", "near")
SMALL = 2000
WINDOW = 6
RESULT = Path(__file__).resolve().parents[3] / "results/crj-eviction"


def _window(rows, certs, h, offset):
    sample = rows[offset:offset + WINDOW]
    try:
        opt = calendar(sample, certs, h)
    except LimitExceeded:
        opt = "limit"
    estimate = bounds(sample, certs, h)
    if opt != "limit":
        if (estimate is None) != (opt is None):
            raise ArithmeticError("window feasibility mismatch")
        if opt is not None and not estimate.lower <= opt <= estimate.upper:
            raise ArithmeticError("window optimum outside price bounds")
    return dict(start=offset, calendar=opt,
                estimate=None if estimate is None else asdict(estimate))


def ranges(rows, certs, solver=None):
    """Whole-stream feasibility and fixed contiguous starting-empty windows."""
    needs = [min(x + y for x, y in certs[p].points) for p in rows]
    starts = sorted({0, max(0, (len(rows) - WINDOW) // 2), max(0, len(rows) - WINDOW)})
    samples = []
    for h in SLOTS:
        first = next((i for i, size in enumerate(needs) if size > h), None)
        whole = None
        if first is None:
            if len(rows) <= SMALL:
                whole = asdict(bounds(rows, certs, h, solver=solver))
            else:
                # Basic fallback for huge streams. The largest mandatory
                # single service is a lower bound and cold starts an upper.
                whole = dict(lower=max(needs, default=0), upper=sum(needs), cuts=0, branches=0)

        samples.append(dict(slots=h, blocked=sum(m > h for m in needs), first=first,
                            whole=whole, windows=[_window(rows, certs, h, i) for i in starts]))
    return dict(min_slots_floor=min(CAP + 1, max(needs, default=0)), capacities=samples)


def _online(rows, certs, truth, k, policy, independent, modes):
    # The receiver of each test sees exactly one verdict or an undecided
    # response, including on traces where a complete answer is impossible.
    position = 0

    def probe(s, t, x, y):
        if x < 0 or y < 0 or x + y > k or rows[position] != (s, t):
            raise ArithmeticError("test outside clipped request domain")
        if certs[s, t].decided(x, y):
            return truth[position]
        return None

    caches = [Cache(k, probe, lambda *_: None, mode, independent=independent) for mode in modes]

    def resize(side, root, length):
        for cache in caches:
            cache.resize(side, root, length)

    def test(s, t, x, y):
        nonlocal position
        if modes == ("bypass",):
            result = caches[0].test(s, t, x, y)
            if result is None and probe(s, t, x, y) is not None:
                raise ArithmeticError("invalid failure on a decided virtual cell")
        else:
            result = probe(s, t, x, y)
            for cache in caches:
                if cache.test(s, t, x, y) != result:
                    raise ArithmeticError("deferred physical verdict differs from virtual")
        if result is not None:
            position += 1
        return result

    result, virtual = serve(rows, k, policy, test, resize)
    if position != virtual.served or result != (None if virtual.refused else truth):
        raise ArithmeticError("wrong ordered answer")
    traffic = {}
    for mode, cache in zip(modes, caches, strict=True):
        if cache.traffic.events > virtual.events or cache.traffic.peak > k:
            raise ArithmeticError("prefix cache overspent")
        traffic[mode] = asdict(cache.traffic)
    return dict(virtual=asdict(virtual), **traffic)


def schedules(rows, certs, truth, independent):
    samples = []
    for k in RUNS:
        for policy in POLICIES:
            strict = _online(rows, certs, truth, k, policy, independent, ("defer", "retain"))
            changed = _online(rows, certs, truth, k, policy, independent, ("bypass",))
            samples.append(dict(slots=k, policy=policy, strict=strict, changed=changed))
    return samples


def _metadata(header):
    _, samples = receipts(header["build"])
    original = samples[header["id"], header["strategy"]]
    for key in ("demand_sha256", "trace_sha256", "pairs"):
        if original[key] != header[key]:
            raise ValueError("unrecognized private demand digest")
    if header["capacity"] != CAP or not (
        0 < header["events_replayed"] <= header["events_inspected"]
        and header["events_replayed"] <= samples[header["id"], "paired"]["events"]
    ):
        raise ValueError("invalid bounded coverage")


def measure(private, kind, solver):
    for path in sorted(private.glob("*.jsonl.gz")):
        header, rows, certs, truth = read(path)
        _metadata(header)
        if kind == "ranges":
            data = ranges(rows, certs, solver=solver)
        else:
            data = schedules(rows, certs, truth, header["strategy"] == "paired")
        result = dict(capture=header, **{kind: data})
        print(json.dumps(result, sort_keys=True, separators=(",", ":")), flush=True)
        del rows, certs, truth


def _check_cost(run, capacity, cost, feasible, n):
    stats = run["virtual"]
    if stats["refused"] != (stats["served"] < n) or stats["served"] > n:
        raise ValueError("inconsistent completion")
    if feasible and stats["refused"]:
        raise ValueError("refusal despite capacity promise")
    for mode, traffic in run.items():
        if not (0 <= traffic["peak"] <= capacity and
                0 <= traffic["backtracks"] <= traffic["events"] <= stats["events"]):
            raise ValueError("work or capacity mismatch")
        if mode != "virtual" and traffic["frontier"] > capacity + 1:
            raise ValueError("failure antichain exceeds cap")
        if mode in ("defer", "retain") and traffic["wider_answers"]:
            raise ValueError("unexpected wide proof in clipped mode")
        if not stats["refused"] and (cost is None or traffic["events"] < cost["lower"]):
            raise ValueError("claimed completion violates dynamic bound")


def verify(root=RESULT):
    """Check public coverage, provenance, reported bounds and refused prefixes."""
    seen = set()
    index = {}
    for kind in ("ranges", "schedules"):
        for line in (root / f"{kind}.jsonl").read_text().splitlines():
            record = json.loads(line)
            header = record["capture"]
            _metadata(header)
            key = header["id"], header["strategy"]
            if (kind, key) in seen:
                raise ValueError("duplicate batch")
            seen.add((kind, key))
            data = record[kind]
            if kind == "ranges":
                index[key] = header, data
                if tuple(r["slots"] for r in data["capacities"]) != SLOTS:
                    raise ValueError("missing offline capacity")
                for row in data["capacities"]:
                    if (row["whole"] is None) != (row["first"] is not None):
                        raise ValueError("wrong obstruction")
                    if bool(row["blocked"]) != (row["slots"] < data["min_slots_floor"]):
                        raise ValueError("wrong minimum capacity")
                    for window in row["windows"]:
                        opt, interval = window["calendar"], window["estimate"]
                        if opt != "limit" and (opt is None) != (interval is None):
                            raise ValueError("wrong window feasibility")
                        if type(opt) is int and not interval["lower"] <= opt <= interval["upper"]:
                            raise ValueError("window excludes exact optimum")
            else:
                expected, prices = index[key]
                if expected != header:
                    raise ValueError("the replay used different certificates")
                by_slot = {r["slots"]: r["whole"] for r in prices["capacities"]}
                if [(r["slots"], r["policy"]) for r in data] != [(k, p) for k in RUNS for p in POLICIES]:
                    raise ValueError("missing policy or online capacity")
                for row in data:
                    k = row["slots"]
                    promise = k // 2 if row["policy"] == "flush" else k
                    for path in ("strict", "changed"):
                        _check_cost(row[path], k, by_slot[k], by_slot[promise] is not None, header["pairs"])
    expected = {key for build in ("original", "expanded") for key in receipts(build)[1]}
    if seen != {(kind, key) for kind in ("ranges", "schedules") for key in expected}:
        raise ValueError("coverage differs from frozen batches")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("ranges", "schedules", "verify"))
    parser.add_argument("private", type=Path, nargs="?")
    parser.add_argument("--flow", type=Path)
    args = parser.parse_args()
    if args.kind == "verify":
        verify()
        return
    if not args.private or not args.private.is_dir():
        parser.error("private certificate directory required")
    measure(args.private, args.kind, Checked(args.flow) if args.flow else None)


if __name__ == "__main__":
    main()
