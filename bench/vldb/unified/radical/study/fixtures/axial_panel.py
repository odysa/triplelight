"""Recheck the four training corpora using all five axial policies."""
import argparse
import itertools
import json
from pathlib import Path
import platform
import resource
import shutil
import struct
import sys
import tempfile

from axial_wire import require, verify

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "head_pairs"))
import audit
import campaign

PIN = "eb7c0abff55192e4e0f967a8fbcdae5b07be26ea"
PRIOR = "05e0a94a3f3f17a637f91a9026eff842540464154e08542abac252eac82763b0"
LEDGER = HERE.parent.parent / "results/staircase/point-transfer.jsonl"
SOURCES = ("pilot-ontology", "pilot-citations", "pilot-compact", "pilot-expanded")
RULES = ("literal", "posting", "single", "universal", "scheduled")
PAGES = ("plain", "canonical", "common", "scheduled")
ORDERS = ("spo", "sop", "pso", "pos", "osp", "ops")


def metadata(binary):
    return dict(
        schema="axial-training-1", source=PIN, worker=binary,
        scripts={name: audit.digest(HERE / name) for name in (
            "axial_panel.py", "axial_wire.py", "head_pairs/audit.py", "head_pairs/campaign.py",
        )},
        inputs={name: audit.PANELS[name][0] for name in SOURCES},
        prior=PRIOR, timeout=campaign.TIMEOUT, cap=campaign.MAXFILE,
    )


def original():
    require(audit.digest(LEDGER) == PRIOR, "prior ledger")
    meta, *items, _ = map(json.loads, LEDGER.read_text().splitlines())
    require(meta["meta"]["inputs"] == metadata("")["inputs"], "prior inputs")
    return {entry["graph"]: entry["cases"] for entry in items}


def guard(directory):
    remaining = shutil.disk_usage(directory).free
    require(remaining > audit.RESERVE + campaign.MAXFILE, "free space")
    return remaining


def trial(args, name, rule, temp, entry):
    source = campaign.physical(args.sources, name)
    path = temp / "image"
    require(audit.digest(source) == audit.PANELS[name][0], "source")
    entry["free"] = guard(temp)
    for stage, params in (("build", [rule, source, path]), ("open", [path]),
                          ("check", [source, path])):
        guard(temp)
        if stage != "build" and not path.exists():
            entry[stage] = {"error": "no image"}
            continue
        try:
            entry[stage] = campaign.command([args.worker, stage, *params])
        except (OSError, ValueError) as error:
            entry[stage] = {"error": clean(error)}
        if stage == "build" and path.exists():
            entry["bytes"] = path.stat().st_size
            entry["image"] = audit.digest(path)
    if path.exists():
        require(audit.digest(path) == entry["image"], "changed image")
        if "error" not in entry["build"]:
            entry["independent"] = verify(path.read_bytes(), source)
    require(audit.digest(source) == audit.PANELS[name][0], "source after check")
    factor = 1 if platform.system() == "Darwin" else 1024
    entry["driver_rss"] = factor * resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


def clean(error):
    return type(error).__name__ if isinstance(error, OSError) else str(error)


def successful(e, prior):
    for step in ("build", "open", "check"):
        part = e[step]
        require("error" not in part, f"refused {step}")
        require(0 < part["peak"] < audit.RSS, "RSS")
    require(0 < e["driver_rss"] < audit.RSS, "driver RSS")
    require(e["free"] > audit.RESERVE + campaign.MAXFILE, "floor")
    require(0 < e["bytes"] <= campaign.MAXFILE and len(e["image"]) == 64, "image")
    oracle = e["independent"]
    geometry = oracle["geometry"]
    n = geometry["rows"]
    require(n == prior["native"]["bill"]["rows"], "row count")
    for stage in ("build", "open", "check"):
        for key in ("geometry", "size"):
            require(e[stage]["counters"][key] == oracle[key], f"{key} disagrees")
    c = e["build"]["counters"]["construction"]
    require([c[key] for key in PAGES] == oracle["modes"], "modes")
    require(sum(oracle["modes"]) == geometry["pages"], "page counts")
    require(sum(oracle["roles"]) <= n, "header count")
    require(c["actual_saved"] == oracle["saving"], "storage objective")
    require(sum(oracle["size"].values()) == e["bytes"], "wire budget")
    if e["rule"] != "scheduled":
        require(c["scheduled"] == 0, "descriptor reorder")
    require(c["actual_saved"] >= c["single_saved"], "single axis bound")
    if e["rule"] == "scheduled":
        require(c["actual_saved"] >= c["pair_saved"], "pair bound")
    checks = e["check"]["counters"]
    for i in range(6):
        scan, tail, probe = (checks[f"{key}{i}"] for key in ("order", "tail", "probe"))
        require(scan["rows"] == scan["decoded"] == n, "full output")
        require(probe["rows"] == tail["rows"] == tail["decoded"] > 0, "longest tail")
        require(all(x["read_bytes"] > 0 for x in (scan, tail, probe)), "read accounting")
        require(probe["decoded"] >= 3 + 2*probe["rows"], "intersection")
        if not geometry["sparse"] and not c["scheduled"]:
            require(tail["buffered"] == 0 and tail["sorted"] == 0, "direct tail")


def run(args):
    require(shutil.disk_usage(args.ledger.parent).free > 16 << 30, "start space")
    latest = original()
    header = metadata(audit.digest(args.worker))
    with args.ledger.open("x") as out:
        def save(event):
            print(json.dumps(event, separators=(",", ":")), file=out, flush=True)

        save(dict(start=campaign.now(), meta=header))
        for name, rule in itertools.product(SOURCES, RULES):
            entry = dict(graph=name, rule=rule, start=campaign.now())
            try:
                with tempfile.TemporaryDirectory(dir=args.ledger.parent) as root:
                    trial(args, name, rule, Path(root), entry)
                    successful(entry, latest[name])
            except (OSError, ValueError, KeyError, IndexError, struct.error) as error:
                entry["error"] = clean(error)
            save(entry)
        save(dict(stop=campaign.now(), worker=audit.digest(args.worker)))


def stats(entry, key, field):
    return sum(entry["check"]["counters"][f"{key}{i}"][field] for i in range(6))


def summarize(path):
    prior = original()
    header, *entries, end = map(json.loads, path.read_text().splitlines())
    require(header["meta"] == metadata(end["worker"]), "source identity")
    print("graph rule rows bytes prior_bytes build_rss open_rss check_rss saved single pair scheduled "
          "scans prior_scans sorted buffered tails probes")
    passed = 0
    for (name, rule), e in zip(itertools.product(SOURCES, RULES), entries, strict=True):
        require((e["graph"], e["rule"]) == (name, rule), "order")
        if "error" in e:
            print(name, rule, "refusal", e["error"])
            continue
        reference = prior[name]
        successful(e, reference)
        c = e["build"]["counters"]["construction"]
        print(name, rule, e["independent"]["geometry"]["rows"], e["bytes"],
              reference["native"]["bill"]["bytes"],
              *(e[k]["peak"] for k in ("build", "open", "check")),
              c["actual_saved"], c["single_saved"], c["pair_saved"], c["scheduled"],
              stats(e, "order", "read_bytes"), sum(reference[o]["bill"]["reads"] for o in ORDERS),
              stats(e, "order", "sorted"), stats(e, "order", "buffered"),
              stats(e, "tail", "read_bytes"), stats(e, "probe", "read_bytes"))
        passed += 1
    print("cases", len(entries), "passed", passed, "refused", len(entries) - passed)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("ledger", type=Path)
    ap.add_argument("--worker", type=Path)
    ap.add_argument("--sources", type=Path)
    args = ap.parse_args()
    if bool(args.worker) != bool(args.sources):
        ap.error("supply --worker and --sources together")
    if args.worker:
        run(args)
    summarize(args.ledger)


if __name__ == "__main__":
    main()
