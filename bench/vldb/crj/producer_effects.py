"""Check each contribution, including losses, after running replay_campaign."""
import json
from pathlib import Path
from statistics import geometric_mean
import sys
from tempfile import TemporaryDirectory

from check_trials import inspect
from replay_campaign import unpack
from trials import require


def metrics(folder, output, key):
    unpack(folder / key, output / key)
    manifest, rows = inspect(output / key)
    require(all(r["status"] == "ok" for arm in rows.values() for r in arm), "incomplete producer case")
    result = {}
    for arm, samples in rows.items():
        if arm in ("main", "disabled", "meeting"):
            continue
        field = "support_stats" if key.startswith("supports") else "closed_stats"
        require(all(len(r[field]) == 1 for r in samples), "missing or duplicate dispatch")
        result[arm] = {r["id"]: {k: v for k, v in r[field][0].items() if k != "elapsed_ns"}
                       for r in samples}
        require(len(result[arm]) == len(manifest["query_sha256"]), "incomplete arm")
    return result


def validate(result, support):
    if support:
        scalar, bits = result["support-scalar"], result["support-bits"]
        require(result["integrated"] == bits, "wrong integrated supports")
        for key, a in scalar.items():
            b = bits[key]
            require(a["complete"] and b["complete"] and (a["width"], b["width"]) == (1, 64),
                    "wrong mask mode")
            require(all(a[k] == b[k] for k in ("seeds", "output")), "changed support")
            require(all(a[k] >= b[k] for k in ("edges", "lists", "probes")), "extra support work")
        fields = ("edges", "lists", "probes", "output")
    else:
        domain, vertices, parts = [result["closed-" + k] for k in ("domain", "vertices", "components")]
        require(result["integrated"] == parts, "wrong integrated component filtering")
        for key, a in domain.items():
            b, c = vertices[key], parts[key]
            for arm, record in zip(("domain", "vertices", "components"), (a, b, c)):
                require(not record["fallback"] and record["strategy"] == "closed-" + arm, "inactive filter")
            require(a["rows"] == b["rows"] == c["rows"] == c["prefixes"], "unsound pruning")
            require(all(a[k] >= b[k] >= c[k] for k in ("vertices", "edges", "prefixes")), "extra prefixes")
        fields = ("vertices", "edges", "prefixes", "rows", "domain_seeks", "scc_seeks", "support_seeks")
    return {a: {k: sum(x[k] for x in samples.values()) for k in fields} for a, samples in result.items()}


def compare(values, a, b):
    base, treatment = values[a], values[b]
    require(base.keys() == treatment.keys() and base, "unpaired cases")
    ratios = {k: base[k] / treatment[k] for k in base}
    return dict(geomean=round(geometric_mean(ratios.values()), 6),
                wins=sum(r > 1 for r in ratios.values()), ties=sum(r == 1 for r in ratios.values()),
                losses={k: round(r, 6) for k, r in ratios.items() if r < 1},
                largest_gain=max(ratios, key=ratios.get))


def report(root, out):
    summary = json.loads((root / "summary.json").read_bytes())
    results = {}
    for name in ("supports", "closed"):
        support = name == "supports"
        observations = [metrics(root, out, f"{name}-{mode}-diagnostic") for mode in ("ids", "http")]
        require(observations[0] == observations[1], "different internal work across interfaces")
        series = (["main", "meeting", "support-scalar", "support-bits"] if support else
                  ["main", "meeting", "closed-domain", "closed-vertices", "closed-components"])
        stats = results[name] = dict(work=validate(observations[0], support))
        pairs = [*zip(series, series[1:]), ("main", series[-1]), ("main", "integrated"), ("main", "disabled")]
        for mode in ("ids", "http"):
            timed = summary[f"{name}-{mode}-timed"]
            require(all(list(arm["status"]) == ["ok"] for arm in timed["arms"].values()),
                    "incomplete timed run")
            stats[mode] = {a + "/" + b: compare(timed["query_ms_or_status"], a, b) for a, b in pairs}
    return results


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(report(Path(sys.argv[1]), Path(tmp)), indent=2))
