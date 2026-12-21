"""Collect physical vector trials on the four pre-registered seed fixtures."""

from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path

from . import role_alias_physical as seed, role_seed_alias, role_vector_native as forecast
from .role_costs import require
from .role_prices import digest
from .role_support_native import fixed, without


RECEIPTS = seed.RECEIPTS.with_name("vector-alias-results.json.gz")
CHECKSUM = "353c8cc467041f7fb899f0bd23750644d5df6a39acc7cedd3d774b10f9bdbc21"
HEADER = dict(schema="role-vector-supplement-v1", plan=seed.CONTROL, forecast=forecast.SEALED,
              revision=forecast.SOURCE, binary=forecast.BINARY)


def agenda():
    ledger = forecast.ledger()["aliases"]

    def schedule(name, case):
        for arm in role_seed_alias.ARMS:
            rates = forecast.combine(case["prices"][arm], ledger[arm+"-"+name])
            for mode, (info, prices) in rates.items():
                for method in forecast.METHODS:
                    for offset in (0, -1):
                        request = dict(case["request"], **role_seed_alias.OPTIONS, reuse=method,
                                       projection=mode, records=prices[method]["peak"] + offset)
                        yield arm, method, offset, request, info, prices
    return schedule


def controls():
    seed.verify(seed.RECEIPTS)
    old = {}
    with gzip.open(seed.RECEIPTS) as archive:
        next(archive)
        for line in archive:
            receipt = json.loads(line)
            name, arm = receipt["case"], receipt["arm"]
            if "image" in receipt:
                old[name, arm] = receipt["image"]
            else:
                q = receipt["request"]
                if q["reuse"] in ("minlate", "epochlate"):
                    key = name, arm, q["projection"], q["reuse"], q["records"]
                    require(key not in old, "duplicate old trial")
                    old[key] = seed.output(receipt, name, arm)
    require(len(old) == 8 + 48*2*2, "missing Late controls")
    return old


def comparable(row):
    return without(fixed(row), "vector", "tables", "reuse")


def check_prefix(actual, control, info):
    """At most one key per cursor. Recover the direct part from the prior Late trial."""
    current, old = actual["tables"], control["tables"]
    n = old["inserted"]
    require(n <= 2 and (not info["canonical"] or not info["exceptions"]),
            "fixture has mixed key types")
    e = n if info["exceptions"] else 0
    direct = old["peak_bytes"] - 24*n
    occupied, discovery = 8*n + 16*e, 8*n + 24*e
    capacity = 3*direct + discovery
    require(direct >= 0 and old["peak_capacity_bytes"] == 3*old["peak_bytes"] and
            current == dict(old, peak_bytes=direct+occupied, peak_capacity_bytes=capacity),
            "unexpected prefix table or direct charge")
    require(actual["vector"] == dict(discovery_bytes=occupied, discovery_capacity=discovery,
                                     transient_discovery=discovery, transient=capacity,
                                     grows=n, copied_words=0, shifted_words=0,
                                     lifts=0, lifted_keys=0), "unexpected prefix movements")


def compare(actual, control, request, info, prices, short):
    method = request["reuse"]
    parent = forecast.METHODS[method][1]+"late"
    price = prices[method]
    seed.check(actual, request, info, price, short, method)
    require(comparable(actual) == comparable(control) and
            actual["search"] == control["search"] and actual["residual"] == control["residual"],
            "changed traversal at fixed cap")
    check_prefix(actual, control, info)
    if short:
        return Counter(refused=1, before_reverse=int(actual["search"]["starts"] == [1, 0]))
    require(price["transient_low"] == price["transient_high"], "ambiguous tiny transient")
    return forecast.vector(actual, price, prices[parent]) + Counter(
        exact=1, aliases=info["aliases"], decreases=actual["tables"]["decreased"])


def verify(archive):
    if archive == RECEIPTS:
        require(digest(archive.read_bytes()) == CHECKSUM, "receipt digest")
    schedule, prior = agenda(), controls()
    result = {}
    with gzip.open(archive) as stream:
        packets = (json.loads(line) for line in stream)
        require(next(packets) == HEADER, "vector registration changed")
        for name, case in seed.registration()["cases"].items():
            summary = Counter()
            for arm in role_seed_alias.ARMS:
                receipt = next(packets)
                build = seed.output(receipt, name, arm)
                require(build["engine"] == arm+"-fibers" and
                        build["input_rows"] == len(case["triples"]) and
                        receipt["image"] == prior[name, arm], "changed image")
            for arm, method, offset, request, info, prices in schedule(name, case):
                receipt = next(packets)
                row = seed.output(receipt, name, arm)
                require(receipt["request"] == request, "different request")
                tag = forecast.METHODS[method][1]+"late"
                old = prior[name, arm, request["projection"], tag, request["records"]]
                summary.update(compare(row, old, request, info, prices, bool(offset)))
            require(summary["exact"] == summary["refused"] == 72, "incomplete vector graph")
            result[name] = summary
        require(next(packets, None) is None, "unexpected trial")
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--collect", type=Path, help="new local run on this release worker")
    parser.add_argument("archive", type=Path, nargs="?", default=RECEIPTS)
    args = parser.parse_args()
    if args.collect:
        seed.run_trials(args.collect.resolve(), args.archive, HEADER, agenda())
    print(json.dumps(verify(args.archive), indent=2, sort_keys=True))
