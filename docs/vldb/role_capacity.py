"""Verify the exact peak and one-record-short controls without the native harness."""

from collections import Counter
from itertools import product
import json
from pathlib import Path
import sys

from .role_costs import require
from .role_prices import digest
from .role_support import DIRECTIONS, LEDGER, ORDER, PAIRED, PRICES
from .role_support_native import BINARY, fixed, read
from .role_support_stress import KINDS


def check_output(folder):
    meta = read(folder / "resources.json")
    require(meta["exit_code"] == 0 and meta["status"] == "ok", "client failure")
    return read(folder / "stdout")


def profile(folder, inputs, pins, variants, binary, discovery=False):
    plan = read(folder / "plan.json")
    kind = "discovery" if discovery else "support"
    require(plan["schema"] == "role-capacity-v1" and plan["kind"] == kind and
            plan["pins"]["release"]["sha256"] == binary, "different release")
    for filename in ("packet.json", "rows.bin", "prices.json"):
        require(digest((inputs / filename).read_bytes()) == pins[filename] ==
                plan["pins"][filename]["sha256"], "altered evidence")
    prices = read(inputs / "prices.json")
    if not discovery:
        prices = {"role": prices}
    request = read(inputs / "packet.json")
    bags = {k: request[k] for k in ("left", "right", "predicate")}
    expected = {}
    sizes = {}
    for arm, cases in prices.items():
        report = check_output(folder / arm)
        require(report["engine"] == arm + "-fibers" and report["input_rows"] == request["rows"],
                "inconsistent build")
        image = read(folder / arm / "image.json")
        sizes[arm] = report["size"]
        require(image["bytes"] == sizes[arm]["total"], "different image")
        file = folder / (arm + ".img")
        if file.exists():
            require(digest(file.read_bytes()) == image["sha256"], "changed image")
        rows = {(x["policy"], x["projection"]): x for x in cases}
        require(len(rows) == len(cases) and rows.keys() == set(product((*DIRECTIONS, *PAIRED), ORDER)),
                "incomplete predictions")
        for (policy, mode), value in rows.items():
            for method in variants:
                expected[arm, policy, mode, method] = value
    expected_keys = set(product(expected, (False, True)))
    require(plan["jobs"] == len(expected_keys), "unexpected count")
    summary = Counter()
    reference = {}
    tables = {}
    for i in range(plan["jobs"]):
        path = folder / str(i)
        req = read(path / "request.json")
        result = check_output(path)
        arm = result["arm"].removesuffix("-fibers")
        policy, mode = req["policy"], req["projection"]
        method = req.get("support", "base")
        if discovery:
            method = "baseline" if req["reuse"] == "separate" else req["reuse"]
        key = arm, policy, mode, method
        row = expected[key]
        limit = req["records"]
        short = limit < row[method]
        require((key, short) in expected_keys and limit == row[method]-int(short),
                "unregistered cap or duplicate")
        expected_keys.remove((key, short))
        options = dict(bags, records=limit, policy=policy, projection=mode,
                       positions=True, retire=True, star=False, mask_words=2**19, owner_keys=2**20)
        if discovery:
            options["reuse"] = "separate" if method == "baseline" else method
            options["support"] = "support" if policy in DIRECTIONS else "either"
        elif method != "base":
            options["support"] = method
        require(req == options and result["size"] == sizes[arm] and not result["defer"]
                and all(result.get(k) == req.get(k) for k in
                        ("support", "policy", "projection", "retire", "positions", "reuse")),
                "different control")
        search = result["search"]
        verdict = read(path / "verdict.json")
        require(search["peak_records"] <= limit, "cap exceeded")
        if short:
            require(result["failure"] == "query-Budget" and "mass" not in result
                    and verdict == "refused", "incorrect short result")
            summary["refused"] += 1
            continue
        require(result["mass"] == str(row["mass"]) == str(request["positive"])
                and "failure" not in result and verdict == "exact"
                and search["events"] == [row["forward"], row["reverse"]]
                and search["rounds"] == max(search["events"])
                and search["reuse"] == row["reuse"] and search["meetings"] == row["meetings"]
                and search["peak_records"] == limit, "incorrect peak or answer")
        if discovery:
            table = result["tables"]
            require(table["peak_bytes"] <= table["peak_capacity_bytes"], "impossible table fill")
            if policy == "Meeting" and method not in ("baseline", "leader"):
                require(table["decreased"] == row["decreases"], "missed a minimum")
            tables["/".join(key)] = table
        else:
            require(search["starts"] == [row["f_starts"], row["r_starts"]], "different starts")
        comparable = fixed(result)
        comparable.pop("tables", None)
        comparable.pop("reuse", None)
        require(reference.setdefault(key[:3], comparable) == comparable, "physical work changed")
        summary["exact"] += 1
    require(not expected_keys and read(folder / "counts.json") == summary, "missing verdicts")
    return summary, tables


def audit(results, generated):
    pins = read(LEDGER.with_name("support-stress.json"))
    return {name: profile(results / name, generated / name, pins[name], PRICES, BINARY)[0]
            for name in KINDS}


if __name__ == "__main__":
    print(json.dumps(audit(*map(Path, sys.argv[1:])), sort_keys=True, indent=2))
