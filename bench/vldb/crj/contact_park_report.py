"""Generate the exact one-exception audit and compact graph measurements."""

import argparse
from collections import defaultdict
from pathlib import Path

from contact_demo import checksum, require
from contact_memory_report import completion, profile
import contact_park as study
import contact_park_model as model
import contact_park_units as units
import contact_park_weighted as weighted
from contact_rent_yago import read
from contact_report import table

DIGESTS = {
    "units": "c3c7b27de3055332dfcbd7000de7154d0a183361aa96cb4fd111b968746ec09b",
    "weighted": "ab852c2d9f3bbc2f20a3281d173bd9d0945df9a64a1a4f412b9f9f16ac762d6c",
    "classes": "7556d0650ea95d10f17d7ee2da11e1707b3237c013fb4826bc516f9473b9fb27",
    "degree-64": "d4d3263e74b9c00304a8a2ce15c5cbb4f4c9ffdb722fcacc8e24968bd708d349",
    "degree-128": "2229bcab21a482c3b5c5f72e6f9fc896c204474f096bf0e403fc8edaaa50b810",
    "repeat-64": "2d948388ef5e4080f50e4c3903d82cd9234ba64da0e170a37e8332451ffa114b",
}


def load(root, k):
    p = root / (k + ".json.gz")
    require(checksum(p.read_bytes()) == DIGESTS[k], "wrong archive")
    return read(p)


def all_cases(cases):
    for r in cases["runs"]["control"]:
        if r["limit"] is not None:
            continue
        name, n, column, d = (r[k] for k in ("family", "n", "column", "receipt"))
        _, stats = model.replay(name, n, column, d["contact_policy"])
        yield (
            name,
            n,
            "column" if column else "row",
            d["contact_policy"],
            model.count(name, n),
            model.optimum(name, n),
            d["events"],
            d["pairs"],
            d["peak_bytes"],
            stats["peak_reverse"],
            d["contact_future_pairs"],
            d["contact_replaced_pairs"],
            *(d.get("park_" + k, 0) for k in ("count", "resumed", "negative", "skipped")),
        )


def pressure(cases):
    for layout, rows in sorted(cases["runs"].items()):
        for r in rows:
            d = r["receipt"]
            if r["limit"] is not None:
                yield (
                    layout,
                    r["family"],
                    r["limit"],
                    d["contact_policy"],
                    "refused" if d["fallback"] else "complete",
                    d["peak_bytes"],
                    d["events"],
                    d["pairs"],
                    *(d.get("park_" + k, 0) for k in ("count", "resumed", "skipped")),
                )


def matched(data):
    groups = defaultdict(dict)
    for r in data["rows"]:
        if r["mode"] == "ids" and not r["call"] and r["status"] == "ok" and r["factor_path"]:
            groups[r["name"], r["sweep"]][r["plan"]] = r["dispatch_path"][0]
    for (name, sweep), plans in sorted(groups.items()):
        if set(plans) == set(study.ARMS):
            a, b = (plans[k] for k in study.ARMS)
            yield name, sweep, a, b


def summary(data, scope):
    for s in ("row", "column"):
        pairs = [(a, b) for _, sweep, a, b in matched(data) if s == sweep]
        yield (
            scope,
            s,
            len(pairs),
            sum(b["events"] for _, b in pairs),
            sum(a["pairs"] for a, _ in pairs),
            sum(b["pairs"] for _, b in pairs),
            sum(a["pairs"] > b["pairs"] for a, b in pairs),
            sum(a["peak_bytes"] < b["peak_bytes"] for a, b in pairs),
            sum(a["peak_bytes"] > b["peak_bytes"] for a, b in pairs),
            *(
                sum(b["park_" + k] for _, b in pairs)
                for k in ("tentative", "released", "expired", "count", "resumed", "skipped")
            ),
        )


def work(labels, degree):
    for scope, data in (("classes", labels), ("128", degree)):
        for name, s, a, b in matched(data):
            if scope == "classes" and not b["park_count"]:
                continue
            yield (
                scope,
                name,
                s,
                b["events"],
                a["pairs"],
                b["pairs"],
                a["peak_bytes"],
                b["peak_bytes"],
                b["park_bytes"],
                b["park_count"],
                b["park_peak"],
                b["park_resumed"],
                b["park_negative"],
                b["park_skipped"],
            )


def aligned(reference, sample):
    """Compare every non-clock dispatch field across limits and the separate repeat."""

    def runs(data):
        return {
            (r["name"], r["plan"], r["sweep"], r["mode"], r["call"]): [
                {k: v for k, v in d.items() if not k.endswith("_ns")} for d in r["dispatch_path"]
            ]
            for r in data["rows"]
            if r["status"] == "ok"
        }

    expected = runs(reference)
    for key, actual in runs(sample).items():
        require(expected.get(key) == actual, "different degree work")


def render(root):
    cases = load(root, "units")
    tests = units.verify(cases)
    query = load(root, "weighted")
    paid = weighted.verify(query)
    labels = load(root, "classes")
    study.verify(labels, None)
    degrees = {}
    for name, cap, panel in (
        (64, 64, study.PANEL),
        (128, 128, study.PANEL),
        ("R64", 64, study.REVERSED),
    ):
        data = load(root, "repeat-64" if name == "R64" else f"degree-{cap}")
        study.verify(data, cap, panel=panel)
        for k in ("source", "tree", "compiler", "binaries", "db"):
            require(labels["meta"][k] == data["meta"][k], "different worker or native graph")
        degrees[name] = data
    for key in (64, "R64"):
        aligned(degrees[128], degrees[key])
    print("# Suspending one unresolved row in a reachability column\n")
    print(f"All captures come from `{study.SOURCE}`.\n")
    table(["Archive", "SHA-256"], [(name + ".json.gz", h) for name, h in DIGESTS.items()])
    print("\n## Full deterministic controls\n")
    print(
        f"Independent replay passed {tests['complete']} complete runs and {tests['refused']} interrupted ones."
    )
    print("The ordinary hash directory is shown below. Charge is the peak path reservation in")
    print("bytes. Live counts reverse discoveries in tapes still needed by the logical model.")
    print("Future and Replaced refer to prepaid cells. Due means a suspended obligation.")
    print("Resumed counts visits when due. Negative is a subset of those. Skipped means")
    print("the exhausted forward row supplied the exact subtotal before that column was due.\n")
    table(
        "Family n Sweep Plan Count OPT Events Visits Charge Live Future Replaced Due Resumed Negative Skipped".split(),
        all_cases(cases),
    )
    print("\n## Weighted SPARQL\n")
    print("Tiny counts prior reference fixtures and Events sums those payments.")
    print("Shared counts the extra four-bucket controls. Due sums their obligations.\n")
    table(
        "Plan Tiny Events Shared Due".split(),
        [(k, *(v[f] for f in ("tiny", "events", "shared", "parked"))) for k, v in paid.items()],
    )
    print()
    table(
        "Plan Case Count Events Visits Charge Future Replaced".split(),
        [
            (
                k,
                row["case"],
                row["stats"]["count"],
                *(
                    row["dispatch"][f]
                    for f in (
                        "events",
                        "pairs",
                        "peak_bytes",
                        "contact_future_pairs",
                        "contact_replaced_pairs",
                    )
                ),
            )
            for k, plan in query["plans"].items()
            for row in plan["deadline"]
        ],
    )
    print("\n## Compact YAGO\n")
    print("Every attempt on both APIs contributes to the following denominators.")
    print("A success requires the reference integer and datatype.")
    print(
        "R64 reverses the policy order. Successful degree calls reproduce all 128 MiB dispatch fields except clocks.\n"
    )
    table(
        "Scope Plan OK Invocations Memory Timeouts".split(),
        [
            (scope, p, *completion([r for r in data["rows"] if r["plan"] == p]))
            for scope, data in [("classes", labels), *degrees.items()]
            for p in study.ARMS
        ],
    )
    print("\n### Matched active labels\n")
    print("Take the first embedded attempt only. Mixed and Park count explicit visits.")
    print("Fewer counts labels where Park saved visits. Higher and Lower count changes")
    print("in the peak charge. Tentative, Released and Expired track unresolved cells")
    print("before suspension. A tentative candidate may never become due.\n")
    table(
        "Scope Sweep Matched Events Mixed Park Fewer Higher Lower Tentative Released Expired Due Resumed Skipped".split(),
        (r for scope, d in [("classes", labels), *degrees.items()] for r in summary(d, scope)),
    )
    print("\nAll class labels with a suspended obligation and every 128 MiB degree product follow.")
    print("Bytes are the charged peaks followed by the additional scheduler allocation.")
    print("Peak is the greatest concurrent obligation count.\n")
    table(
        "Scope Label Sweep Events Mixed Park Mixed-B Park-B Extra-B Due Peak Resumed Negative Skipped".split(),
        work(labels, degrees[128]),
    )
    print("\n### Degree panel diagnostics\n")
    print("RSS is the per-worker child maximum in bytes. Charge is the largest admitted")
    print("path reservation in bytes, including interrupted attempts. Rate counts verified")
    print("answers per wall second over all attempts. Nearest-rank quantiles in milliseconds")
    print(
        "use only matched successful calls and include first requests. Cache state was uncontrolled.\n"
    )
    table(
        "MiB Mode Sweep Plan OK Attempts Memory Timeouts RSS Charge Matched Rate p50 p95 p99".split(),
        ((scope, *r[1:]) for scope, d in degrees.items() for r in profile(d, study.ARMS)),
    )
    print("\n## All synthetic pressure attempts\n")
    print("For each plan use each observed peak and one byte below it, including the")
    print("other plan's two limits. Visits count fully settled cells. An interrupted")
    print("prefix cannot publish a count and may leave outstanding obligations.\n")
    table(
        "Directory Family Cap Plan Status Charge Events Visits Due Resumed Skipped".split(),
        pressure(cases),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    render(parser.parse_args().root)
