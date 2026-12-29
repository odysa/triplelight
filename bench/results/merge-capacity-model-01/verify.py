"""Read-only replay of both models, the registered table and all diagnostic scores."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent
ORIGINAL = ROOT / "original"
HELD = ROOT / "heldout"
RECORD = ROOT / "record"
MODEL = ROOT.parent / "merge-forecast-01" / "frozen" / "forecast.py"
DIAGNOSTICS = ROOT.parent / "merge-capacity-01" / "diagnostics.tsv"
MODEL_SHA = "05062f06ecda93133a4e00f101bd7f39d93844d777d044116e9ab15beb6af946"
DIAGNOSTICS_SHA = "62e601af6c272c26a82e461f96fb7ea08d2da4d1870205ebc7fe019ba258da03"
KIT_SHA = "0293aa4aee86941f80bd38db970529e9721510a8ef95a5f73e315a96e0ffeddb"
PLAN_SHA = "64edf5c5ee131ef8b0a48b69586dde37e67047a4b6d1fcd5c765421f1e68b452"
CLOSE_SHA = "11d3c01403e10eb0696544addfe326af06f650997ddc667b623d00d9a2c96ae0"
SCORE_SHA = "80d13e38e2ad0cd4d9321d7d013013b6443dc6187bde5ef5f2ac064441c9281d"


def require(ok, label):
    if not ok:
        raise ValueError(label)


def digest(raw):
    return sha256(raw).hexdigest()


def read(path, pin=None):
    require(
        path.resolve() == path and path.is_file() and path.stat().st_size < 262144,
        f"expected a small regular file for {path.name}",
    )
    raw = path.read_bytes()
    require(pin is None or digest(raw) == pin, f"digest mismatch for {path.name}")
    return raw


def inventory():
    manifest = ROOT / "SHA256SUMS"
    entries = []
    for path in ROOT.rglob("*"):
        require(not path.is_symlink(), "unexpected symlink")
        if path != manifest and not path.is_dir():
            entries.append((path.relative_to(ROOT).as_posix(), digest(read(path))))
    rows = "".join(f"{pin}  {name}\n" for name, pin in sorted(entries))
    require(read(manifest) == rows.encode(), "release inventory")


def hashes(raw):
    result = {}
    for line in raw.decode("ascii").splitlines():
        pin, name = line.split("  ", 1)
        require(len(pin) == 64 and name not in result, "invalid commitment")
        result[name] = pin
    return result


def commitments():
    kit = hashes(read(RECORD / "kit.sha256", KIT_SHA))
    sources = {}
    for tag, folder, manifest, table in (
        ("cliff472", ORIGINAL, "SHA256SUMS", "counts.tsv"),
        ("featureforecast471", HELD, "commitment.sha256", "predictions.tsv"),
    ):
        pin = kit["forecasts/" + tag + ".sha256"]
        files = hashes(read(folder / manifest, pin))
        for name, value in files.items():
            if folder == HELD and name in ("README.md", "tests.py"):
                continue  # Original local instructions and checks have public replacements.
            read(folder / name, value)
        require(kit["forecasts/" + table] == files[table], "inconsistent prediction commitments")
        sources[tag] = dict(manifest=pin, source=table, table=files[table])
    for name, pin in hashes(read(HELD / "protocol.sha256")).items():
        if name.startswith("queries/"):
            require(kit[name] == pin, "template drift")
    read(RECORD / "predictions.tsv", kit["forecasts/registered.tsv"])
    return sources


def replay(model):
    read(model, MODEL_SHA)
    original = runpy.run_path(str(ORIGINAL / "predict.py"))["forecast"](model)
    held = runpy.run_path(str(HELD / "forecast.py"))["render"]()
    for folder, outputs in ((ORIGINAL, original), (HELD, held)):
        for name, data in outputs.items():
            require(data == read(folder / name), "forecast changed for " + name)
    runpy.run_path(str(HELD / "checks.py"))["check"](model)
    return original["counts.tsv"], held["predictions.tsv"]


def rows(path):
    return csv.DictReader(read(path).decode("ascii").splitlines(), delimiter="\t")


def mechanisms(expected):
    """These are identities within the models. The worker did not record individual victims."""
    screen = {r["mib"]: r for r in rows(ORIGINAL / "screen.tsv")}
    require(len(screen) == 49, "screen coverage")
    for cap, slots in zip(("162", "163", "164"), (216, 217, 218), strict=True):
        item = screen[cap]
        require(int(item["slots"]) == slots, "cache share")
        for role, column in (
            ("target", "active_delta"),
            ("prior_target", "active_sum"),
            ("repeat", "active_repeat"),
        ):
            key = ("before", cap, "active", role, "pso_misses")
            require(expected[key][2] == int(item[column]), "screen differs from active prediction")
    keys = set()
    for table in (ORIGINAL / "transitions.tsv", HELD / "partition.tsv"):
        for r in rows(table):
            cap, panel = r.get("cache_mb", r.get("mib")), r.get("panel", "heldout")
            role, arm = r["role"], r["arm"]
            key = (cap, panel, role, arm)
            require(key not in keys, "duplicate handoff")
            keys.add(key)
            distinct, resident, absent, lost, extra, misses = (
                int(r[k])
                for k in ("distinct", "resident", "absent", "resident_missed", "reloads", "misses")
            )
            require(distinct == absent + resident and lost <= resident, "modeled initial state")
            require(absent + lost + extra == misses, "modeled miss partition")
            counts = expected["before", cap, panel, role, "pso_misses"]
            require(counts[("OO", "FO").index(arm)] == misses, "modeled misses")
    require(len(keys) == 36, "incomplete handoffs")


def closure(sources, products):
    for name, raw in products.items():
        if name == "scores.tsv":
            # The original TSV ends its unscored byte rows with empty fields.
            require(
                b"," not in raw and raw.replace(b"\t", b",") == read(RECORD / "scores.csv"),
                "score values or blank cells",
            )
        else:
            require(raw == read(RECORD / name), "score changed for " + name)
    files = {name: digest(raw) for name, raw in products.items()}
    payload = dict(plan=PLAN_SHA, close=CLOSE_SHA, predictions=sources, files=files)
    encoded = (json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n").encode()
    require(encoded == read(RECORD / "score.json", SCORE_SHA), "score manifest")


def verify(model, diagnostics):
    require(__debug__, "run without -O")
    sys.dont_write_bytecode = True
    inventory()
    sources = commitments()
    raw = read(diagnostics, DIAGNOSTICS_SHA)
    original, held = replay(model)
    sys.path.insert(0, str(ROOT))
    import figure
    import score
    import controls

    expected = score.predictions(original, held)
    mechanisms(expected)
    actual = score.observations(raw)
    closure(sources, score.score(expected, actual))
    exact = score.agreement(expected, actual)
    require(
        exact
        == {
            "raw": (432, 432),
            "request differences": (216, 216),
            "sums": (288, 288),
            "sum differences": (144, 144),
        },
        "score denominators",
    )
    comparison, svg = figure.comparison(expected, actual)
    require(comparison == read(ROOT / "comparison.tsv"), "miss table")
    require(svg == read(ROOT / "comparison.svg"), "miss figure")
    ElementTree.fromstring(svg)
    controls.check(score, figure, raw, expected, actual)
    print("Replayed the 49-budget screen and both frozen forecasts. Verified all 360 forecast rows.")
    print("Matched 432 raw counts and 648 derived values across both sweeps. Bytes excluded.")
    print("Reproduced score digest", SCORE_SHA)


if __name__ == "__main__":
    verify(MODEL, DIAGNOSTICS)
