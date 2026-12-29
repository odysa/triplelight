"""Check the eight-mode source and launch lineage. No builds, dataset, installation or network."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import launch
    import provenance
    from provenance import digest, pinned, require
finally:
    sys.path.pop(0)


def local():
    entries = {}
    wanted = {"README.md", "lineage.json", "campaign.json", "verify.py", "tests.py", "launch.py", "provenance.py"}
    for row in (HERE / "SHA256SUMS").read_text("ascii").splitlines():
        value, path = row.split("  ", 1)
        require(path in wanted and path not in entries, "invalid local manifest")
        entries[path] = pinned(HERE / path, value)
    require(entries.keys() == wanted, "incomplete local manifest")
    return json.loads(entries["lineage.json"]), json.loads(entries["campaign.json"])


def qa(path):
    """Inspect aggregate outcomes only, never grade a suite by its launcher exit status."""
    raw = pinned(path / "SHA256SUMS", "4c7d24f6030e92f2f6481f509603175c930d23de5a4b2a8cd0dd926a8bd721a3")
    results = {}
    for entry in raw.decode("ascii").splitlines():
        h, file = entry.split("  ", 1)
        results[file] = pinned(path / file, h)
    exits = [v for name, v in results.items() if name.endswith(".rc")]
    require(len(exits) == 21 and set(exits) == {b"0\n"}, "local qualification exit")
    flags = []
    for variant in ("base", "both", "cuts", "fold", "group"):
        rows = json.loads(results[f"w3c-{variant}.json"])
        flags.append(sorted((r["suite"], r["test"], r["type"], r["outcome"]) for r in rows))
        disk = "scalar" if variant == "base" else variant
        log = results[f"disk-{disk}.log"]
        require(re.search(rb"test result: ok\. 157 passed; 0 failed; 3 ignored;", log), "disk tests")
    require(flags.count(flags[0]) == 5 and len(flags[0]) == 353, "W3C outcome drift")
    require([r[:2] for r in flags[0] if r[-1] != "pass"] == [("cast", "cast-decimal")], "W3C loss")
    return dict(files=len(results), stages_zero=len(exits), modes=len(flags), disk_per_mode=[157, 0, 3],
                w3c_per_mode=Counter(r[-1] for r in flags[0]), w3c_failure="cast/cast-decimal",
                manifest=digest(raw))


def check(args):
    lineage, recipe = local()
    inputs = provenance.previous(args.prior, args.base, args.repository)
    provenance.source_checks(inputs, lineage, args)
    study, tables = launch.tables(args.acquisition, recipe)
    launch.validated_source(study, inputs[2], recipe)
    records = launch.projection(study, tables)
    require(digest(launch.canonical(records)) == recipe["assignment_sha256"], "launch assignment binding")
    if args.collector:
        launch.package_check(recipe, args.collector)
    if args.capture:
        launch.capture_check(args.capture, study, records)
    if args.qa:
        require(qa(args.qa) == lineage["checks"]["local"], "experiment QA report")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--acquisition", type=Path, default=provenance.ACQUISITION,
                        help="public eight-mode acquisition packet")
    parser.add_argument("--prior", type=Path, default=provenance.PRIOR, help="slim-wd-queries-01/source")
    parser.add_argument("--base", type=Path, default=provenance.BASE, help="slim-directories-01/source")
    parser.add_argument("--guard-tree", type=Path, help="verify 13 files in a checkout of the guarded revision")
    parser.add_argument("--repository", type=Path, help="local Git repository with the two original bases")
    parser.add_argument("--experiment", type=Path, help="private experimental source kit including KIT")
    parser.add_argument("--guard-diff", type=Path, help="independently supplied later diff")
    parser.add_argument("--collector", type=Path, help="sealed release of the original protocol")
    parser.add_argument("--capture", type=Path, help="original restricted acquisition records")
    parser.add_argument("--qa", type=Path, help="archived local qualification directory")
    args = parser.parse_args()
    if (args.experiment or args.guard_diff) and not args.repository:
        parser.error("--experiment and --guard-diff require --repository")
    check(args)
    print("Verified source inventories, six executable hashes, 128 services and 512 worker assignments.")
    extra = [k.replace("_", "-") for k in ("repository", "experiment", "guard_tree", "guard_diff",
                                            "collector", "capture", "qa") if getattr(args, k)]
    if extra:
        print("Also checked " + ", ".join(extra) + ".")


if __name__ == "__main__":
    main()
