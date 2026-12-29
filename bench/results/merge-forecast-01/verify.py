"""Read-only replay of the frozen PSO forecast and both measured sweeps."""
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree
import io
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parent
FROZEN = ROOT / "frozen"
RECORD = ROOT / "record"
COUNTERS = ROOT.parent / "merge-crossover-01" / "counters.tsv"
FORECAST_SHA = "b1f83e30431f674a063fcebb973c1fb7f2451e499529885d6e7eb9529d7712dd"
COUNTERS_SHA = "1495a4aed3474271513788733509f988610855e7a3eebb5872fdf805279913ae"
SCORED_SHA = "9f024d8937ab240a398dcf720a239d4c462a1e4c7ea0bbe810fb8c83911c1ed0"
LOCAL_SHA = "0718b95104f8f1052c19d0d690ba7aacbbbd5fac2b159adefd85a7b9d72f8a01"
JOIN_SHA = "8357ff71ac478e26e8ef4dfcf5f22a5db325db614342e6388418f5ecd3fc1300"


def require(value, label):
    if not value:
        raise ValueError(label)


def digest(data):
    return sha256(data).hexdigest()


def read(path, pin=None):
    require(path.resolve() == path and path.is_file() and path.stat().st_size <= 262144,
            "expected small regular file: "+path.name)
    raw = path.read_bytes()
    require(pin is None or digest(raw) == pin, "digest mismatch: "+path.name)
    return raw


def inventory(root, pin=None):
    manifest = root / "SHA256SUMS"
    hashes = []
    for path in root.rglob("*"):
        require(not path.is_symlink(), "symlink in release")
        if path != manifest and not path.is_dir():
            hashes.append((path.relative_to(root).as_posix(), digest(read(path))))
    expected = "".join(f"{val}  {label}\n" for label, val in sorted(hashes))
    require(read(manifest, pin) == expected.encode(), "inventory mismatch")


def seals():
    # local.json preserves original hash order and replaces private pathnames with labels.
    local = json.loads(read(RECORD / "local.json", LOCAL_SHA))
    rows = {e["label"]: e["sha256"] for e in local["registration"]}
    require(len(rows) == 14 and rows["forecast_manifest"] == FORECAST_SHA, "registration")
    for name, text in local["preflight_text"].items():
        require(rows[name] == digest(text.encode()), "preflight log")
    read(FROZEN / "predictions.tsv", rows["predictions"])
    placement = json.loads(read(RECORD / "placement.json", rows["placement"]))
    joined = json.loads(read(RECORD / "capacities.json", JOIN_SHA))
    require(joined["counters_sha256"] == COUNTERS_SHA and joined["rows"] == 450, "join")
    require([job["cache_mb"] for job in joined["inputs"]] == [256, 128, 384], "plan order")
    for job in joined["inputs"]:
        require(rows["plan_"+str(job["cache_mb"])] == job["pin"], "plan identity")
    inputs = {e["label"]: e["sha256"] for e in local["inputs"]}
    require(inputs["counters"] == COUNTERS_SHA and local["scored_sha256"] == SCORED_SHA,
            "counter or scorer digest")

    # The two Python versions produced identical reports and empty stderr.
    # The inputs and registration hashes are retained commitments only.
    lines = []
    for ext in ("json", "err"):
        for name in ("all", "diag128", "diag256", "diag384"):
            value = digest(read(RECORD / (name+".json")) if ext == "json" else b"")
            for version in ("3.12", "3.14"):
                lines.append(f"{value}  {name}-{version}.{ext}\n")
    lines.extend((local["original_inputs_sha256"]+"  inputs\n",
                  local["original_registration_sha256"]+"  registration.sha256\n"))
    require(read(RECORD / "SCORED", SCORED_SHA) == "".join(lines).encode(), "score closure")
    return placement, inputs


def diagnostics(actual, mib, header):
    """Invert the capacity join to its exact per-capacity diagnostic table."""
    panels = {"active": ("prior", "target", "repeat"), "bypass": ("prior", "target", "repeat"),
              "prewarm": ("warm", "prior", "target", "repeat"), "fresh": ("target", "repeat")}
    lines = ["\t".join(header)]
    for phase in ("before", "after"):
        for panel, roles in panels.items():
            for role in roles:
                for metric in ("pso_hits", "pso_misses", "pso_reads", "pso_bytes", "pso_evictions"):
                    key = (str(mib), phase, panel, role, metric)
                    lines.append("\t".join(map(str, (*key[1:], mib, *actual[key][:4]))))
    return ("\n".join(lines)+"\n").encode()


def exact_counts(predicted, observed):
    # Independently reconstruct every contrast as a dot product in OO, OF, FF, FO order.
    matrix = ((-1, 0, 0, 1), (0, -1, 1, 0), (-1, 1, 0, 0),
              (0, 0, 1, -1), (1, -1, 1, -1), (-1, 0, 1, 0))
    raw = derived = 0
    for key, (oo, of, ff, fo, *rest) in observed.items():
        cap, phase, panel, role, metric = key
        if metric == "pso_bytes":
            continue
        values = (oo, of, ff, fo)
        if role == "prior_target":
            prior = observed[cap, phase, panel, "prior", metric]
            target = observed[cap, phase, panel, "target", metric]
            require(values == tuple(prior[i]+target[i] for i in range(4)), "sum arithmetic")
            derived += 4
        else:
            raw += 4
        effects = tuple(sum(x*y for x, y in zip(values, line, strict=True)) for line in matrix)
        derived += len(effects)
        require((*effects, 0) == tuple(rest), "contrast or cross-sweep mismatch")
        require(values+effects == predicted[cap, panel, role, metric], "prediction mismatch")
    require((raw, derived) == (1152, 2448), "incomplete scores")
    return raw, derived


def check_score(values, name):
    report = (json.dumps(values, sort_keys=True, indent=2)+"\n").encode()
    require(report == read(RECORD / (name+".json")), "different original score: "+name)
    require(values["excluded_metric"] == "pso_bytes" and values["n_errors"] == 0, "score mismatch")


def main():
    sys.dont_write_bytecode = True
    inventory(ROOT)
    inventory(FROZEN, FORECAST_SHA)
    placement, inputs = seals()
    counters = read(COUNTERS, COUNTERS_SHA)
    sys.path[:0] = [str(FROZEN), str(ROOT)]
    import forecast
    import score
    import figure
    import tests

    suite = unittest.defaultTestLoader.loadTestsFromModule(tests)
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output).run(suite)
    require(result.testsRun == 7 and result.wasSuccessful(), output.getvalue())
    for name, data in forecast.render(placement).items():
        require(read(FROZEN / name) == data, "forecast artifact changed: "+name)

    predicted = score.frozen()
    actual = score.parse(counters, predicted)
    check_score(score.score(counters), "all")
    for mib in (128, 256, 384):
        name = f"diag{mib}"
        table = diagnostics(actual, mib, score.DIAGNOSTIC)
        require(digest(table) == inputs[name], "diagnostic identity: "+name)
        check_score(score.score(table, mib), name)
    raw, derived = exact_counts(predicted, actual)
    tsv, svg = figure.comparison(predicted, actual)
    ElementTree.fromstring(svg)
    require(tsv == read(ROOT / "comparison.tsv") and svg == read(ROOT / "comparison.svg"),
            "comparison table or figure changed")
    print(f"Exact agreement on {raw:,} raw PSO counts and {derived:,} derived values.")
    print("Verified both diagnostic sweeps at 128, 256 and 384 MiB. Bytes and timing excluded.")


if __name__ == "__main__":
    main()
