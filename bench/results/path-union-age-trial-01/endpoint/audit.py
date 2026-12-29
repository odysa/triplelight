"""Post-observation endpoint-only sensitivity analysis. Never change a registered prediction."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import sys

PINS = {
    "suite.py": "b4d8a60f5cba6d58018964477555b62782ff12d0d81c6a4f9c5c75fc818411e5",
    "nested.py": "22d536d3773b4ea8aebbe2aa0cb07ab7a3d840b94a5ab0b722461445aa043206",
    "predictions.json": "6d9398d25f1f79fdf877d96a4d0d56a15aca59e883d5362293dcf779729f901e",
}
REPORTS = {
    "H": "cfb6fad08110af59f348179cebf25aeeb96b1b3cdb79a37ad7e9d288baebc585",
    "E": "4e2753a3d11c01e0910db011a0f5b590038e0e9c83a153753ff8387e32c73787",
}
FIELDS = ("fill_seeks", "edge_seeks", "order_seeks", "depth_peak", "active_peak")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pinned(path, expected):
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, path.name)
    return raw


def trial(columns, swapped):
    """Four monotone sorted iterators. None explicitly represents a consumed iterator."""
    order = (1, 0) if swapped else (0, 1)
    streams = {k: iter(sorted(v)) for k, v in columns.items()}
    at = dict.fromkeys(columns, 0)
    probes = []

    def minimum(axis, bound):
        found = []
        for arm in order:
            key = axis, arm
            v = at[key]
            if v is not None and v < bound:
                v = next((x for x in streams[key] if x >= bound), None)
                at[key] = v
                probes.append([axis + "pq"[arm], bound, v])
            if v is not None:
                if v == bound:
                    return v
                found.append(v)
        return min(found, default=None)

    emitted = []
    target = 1
    while (s := minimum("s", target)) is not None:
        o = minimum("o", s)
        if o is None:
            break
        if s == o:
            emitted.append(s)
        target = o + int(s == o)
    truth = (columns["s", 0] | columns["s", 1]) & (columns["o", 0] | columns["o", 1])
    require(sorted(truth) == emitted, "endpoint intersection")
    return probes, emitted


def costs(kit):
    kit = Path(kit).resolve()
    data = {name: pinned(kit / name, digest) for name, digest in PINS.items()}
    forecasts = json.loads(data["predictions.json"])
    sys.path.insert(0, str(kit))
    try:
        import nested
        import suite
    finally:
        sys.path.pop(0)
    for module in (nested, suite):
        pinned(Path(module.__file__), PINS[module.__name__ + ".py"])

    totals, detail = {}, {}
    for key, arcs, _, _ in nested.relations():
        labels = {k: set() for k in itertools.product("so", range(2))}
        for (x, p), values in arcs.items():
            labels["s", p].add(x)
            labels["o", p].update(values)
        # Preserve local term adjacency. Initial target 1 falls below all local terms.
        ranks = {x: j for j, x in enumerate(sorted(set.union(*labels.values())), 2)}
        cols = {k: {ranks[x] for x in vals} for k, vals in labels.items()}
        for swapped in (False, True):
            name = key + ("_swapped" if swapped else "")
            probes, ids = trial(cols, swapped)
            totals[name] = len(probes)
            original, = {v["fill_seeks"] for v in forecasts[name].values()}
            if original != len(probes):
                require(ids[-1] + 1 == len(ranks) + 2, "registered EOF coincidence")
                detail[name] = dict(frozen=original, replay=len(probes), calls=probes)
    require(totals.keys() == forecasts.keys() and len(totals) == 42, "case coverage")
    require(
        {k: (v["frozen"], v["replay"]) for k, v in detail.items()}
        == {"shortcut": (9, 10), "shortcut_swapped": (10, 11)},
        "unexpected forecast pattern",
    )
    return forecasts, totals, detail


def check(report, candidate, forecasts, totals):
    require(candidate in REPORTS, "candidate")
    require(report["valid"] is True, "invalid source report")
    rows = report["results"]["nested"]["diagnostic"]
    expected = set(itertools.product(("ids", "http"), "G" + candidate, forecasts))
    mismatches = []
    misses = []
    for item in rows:
        arm, name = item["arm"], item["case"]
        key = item["api"], arm, name
        require(key in expected, key)
        expected.remove(key)
        event = item["event"]
        require(
            item["status"] == "ok" and item["verdict"] == "match"
            and item["phase"] == "diagnostic" and event["mode"] == "sparse"
            and event["status"] == "accepted" and event["domain_complete"] == 1
            and all(type(event[k]) is int and event[k] >= 0 for k in FIELDS),
            key,
        )
        pred = forecasts[name][arm]
        explanation = item["interpretation"]
        delta = {k: event[k] - pred[k] for k in FIELDS}
        require(explanation["prediction"] == pred, "altered forecast")
        require(explanation["observed_minus_predicted"] == delta, "altered residual")
        require(explanation["matches_model"] is (not any(delta.values())), "model flag")
        if any(delta.values()):
            mismatches.append([*key, {k: v for k, v in delta.items() if v}])
        delta["fill_seeks"] = event["fill_seeks"] - totals[name]
        if any(delta.values()):
            misses.append([*key, {k: v for k, v in delta.items() if v}])
    require(not expected and len(rows) == 168, "missing diagnoses")
    return dict(cells=len(rows), preregistered_misses=sorted(mismatches), posthoc_misses=sorted(misses))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", choices=REPORTS)
    parser.add_argument("kit", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    sha = REPORTS[args.candidate]
    preds, totals, detail = costs(args.kit)
    results = check(json.loads(pinned(args.report, sha)), args.candidate, preds, totals)
    record = dict(candidate=args.candidate, report_sha256=sha, differences=detail, **results)
    print(json.dumps(record, sort_keys=True, separators=(",", ":")))
    if results["posthoc_misses"] or len(results["preregistered_misses"]) != 8:
        raise SystemExit(3)


if __name__ == "__main__":
    main()
