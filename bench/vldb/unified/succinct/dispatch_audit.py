"""Check archived directional trace rotations against their measured image dispatch."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
import re
import subprocess

from evidence import HERE, RESULTS, require
from reverse_panel import FRONTIERS, STUDIES

ARCHIVE = RESULTS / "dispatch-scope.json"
PRIOR = "frontier/a17-unbalanced"
FAILED = "local-a52-first"
FIXED = "local-a52"
CORRECTIONS = {PRIOR: "frontier/a17-forward", FAILED: FIXED}
PANEL = {
    **{study.replace("frontier-", "frontier/") if study in FRONTIERS else "reverse/" + study:
       rev for study, rev in STUDIES.items()},
    PRIOR: "04f6251642d122d2a805ac09d031be31dd80a277",
    "forest-a40": "7b13ad09616857302ff339cfc8579df35701d76f",
    "forest-a41": "9db4586020f59c62cf977f9e444a23d8e26bd450",
    "paired-a42": "c8cfa7d0689b954c94e45c5376529ffb4568ca4b",
    "fork-a43": "60d51df436071adb79d433d354a574980afd4b6d",
    "fork-join-a44": "fc1bc4a5209e1ee3dac17bfebaffd14d11bfdc41",
    "ternary-a47": "1073723a9ad85f0fba910793d0fccaaebcad3001",
    "closure-a49": "2adb4a2201e94213d18885ef1ab7bfce24675443",
    FAILED: "8b2b7ade9c102227ee79a08ac4446df1a95cad01",
    FIXED: "22da57d641f190a742b4e96d5984d65e8b7e004e",
}
RELEASES = (
    "9287b89f9f46516b38837c8d79a8c000eb352552",
    "910b9a4d9fbfe7f63a8e42db109502fe0fda54fd",
    "103f27da2816ec3bd54441cc8f83dd2a4fdb4235",
)
FILES = ("reverse_bench.rs", "frontier.rs")


def historical(rev, path):
    root = HERE.parents[3]
    name = path.relative_to(root).as_posix()
    return subprocess.check_output(["git", "show", f"{rev}:{name}"], cwd=root)


def digest(data):
    return sha256(data).hexdigest()


def declared(driver, study):
    """Extract the actual arm vector from each historical driver dialect."""
    if study.startswith("reverse/"):
        require("self.expanded" not in driver and "Leaves16" not in driver, study)
        return []
    if study.startswith(("frontier/a8", "frontier/a9", "frontier/a12", "frontier/a13")):
        require("Strategy::Leaves16,Strategy::Leaves64,Strategy::Leaves256" in driver, study)
        return ["Leaves16", "Leaves64", "Leaves256"]
    if study == "frontier/a15-forward":
        require("arms.extend([Strategy::Degree,Strategy::Uniform,Strategy::Adaptive])" in driver, study)
        return ["Degree", "Uniform", "Adaptive"]
    if study == "frontier/a16-forward":
        require("letfirst=ifself.pruned{Strategy::Pruned}" in driver, study)
        require("arms.extend([first,Strategy::Uniform,Strategy::Adaptive])" in driver, study)
        return ["Pruned", "Uniform", "Adaptive"]
    choices = {}
    for modes, expr in re.findall(r'\(\d+,Some\(([^)]+)\)\)=>&?\[([^\]]+)\]', driver):
        for mode in re.findall(r'"([^"]+)"', modes):
            choices[mode] = expr.replace("Detachment::", "").replace("Projection::", "").rstrip(",").split(",")
    modes = {
        "frontier/a17-forward": "envelope",
        PRIOR: "envelope",
        "frontier/a25-quotient-pos": "quotient-pos",
        "forest-a40": "aligned-pos",
        "forest-a41": "objects",
        "paired-a42": "paired",
        "fork-a43": "fork",
        "fork-join-a44": "forkjoin-pos",
        "ternary-a47": "ternary",
        "closure-a49": "closure",
        FAILED: "local",
        FIXED: "local",
    }
    mode = modes[study] if study in modes else "chain"
    if mode in choices:
        return choices[mode]
    require(choices[mode + "-pos"] == choices[mode + "-spo"], study)
    return choices[mode + "-pos"]


def slots(driver, module, arms):
    if not arms:
        return []
    if "Leaves16" in arms:
        require("[16,64,256].map(" in module, "leaf budgets")
    else:
        require("paths[i%paths.len()]" in module or "paths[i]" in module, "file loading order")
    if "self.variants.iter().position(|&variant|variant==arm)" in driver:
        require("Some(i)=>q.index(&self.indices[i]," in module, "bound dispatch")
        require(len(arms) == len(set(arms)), arms)
        return list(range(len(arms)))
    mapping = {}
    for labels, slot in re.findall(
        r"((?:Strategy::\w+\|)*Strategy::\w+)=>\{?q\.index\(&self\.indices\[(\d+)\]", module
    ):
        for arm in labels.replace("Strategy::", "").split("|"):
            mapping[arm] = int(slot)
    for tag, kind in (("Prefix", "Projection"), ("Closure", "Detachment")):
        if f"Strategy::{tag}(policy)=>q.index(&self.indices[policyasusize]" in module:
            names = re.search("enum" + kind + r"\{([^}]+)\}", driver)[1].rstrip(",").split(",")
            require(all(name.isidentifier() for name in names), names)
            mapping.update({f"{tag}({arm})": i for i, arm in enumerate(names)})
    return [mapping[arm] for arm in arms]


def source(study):
    rev = PANEL[study]
    names = FILES[:1] if study.startswith("reverse/") else FILES
    raw = {name: historical(rev, HERE / name) for name in names}
    driver, module = ("".join(raw.get(f, b"").decode().split()) for f in FILES)
    arms = declared(driver, study)
    return dict(rev=rev, arms=arms, slots=slots(driver, module, arms),
                sha256={k: digest(v) for k, v in raw.items()})


def trace(study, path, variants):
    with path.open() as fp:
        rows = list(csv.DictReader(s for s in fp if not s.startswith("#")))
    rounds = defaultdict(dict)
    answers = {}
    for r in rows:
        group, rd, seat = r["group"], int(r["round"]), int(r["slot"])
        shape = tuple(int(r[k]) for k in ("calls", "nonempty", "matched"))
        require(answers.setdefault(group, shape) == shape, (path, group, "answers"))
        require(seat not in rounds[group, rd], (path, group, seat))
        rounds[group, rd][seat] = r["strategy"]
    unbalanced = 0
    for i, name in enumerate(answers):
        arms = ["Native", "Succinct", "Array"]
        if name.startswith("count_"):
            arms.append("Gallop")
        if variants:
            arms.extend(("Dense", *variants))
        length = max(rd for g, rd in rounds if g == name)
        unbalanced += bool(length % len(arms))
        for rd in range(length + 1):
            expected = {s: arms[(rd + i + s) % len(arms)] for s in range(len(arms))}
            if study == FAILED:
                require((name, rd, len(rows)) == ("count_edge", 0, 7), path)
                expected = {s: expected[s] for s in range(7)}
            require(rounds[name, rd] == expected, (path, name, rd))
    require((unbalanced > 0) == (study == PRIOR), (path, unbalanced))
    return dict(path=path.relative_to(RESULTS).as_posix(), sha256=digest(path.read_bytes()),
                rows=len(rows), unbalanced_groups=unbalanced)


def traces():
    by_study = defaultdict(list)
    for path in sorted(RESULTS.rglob("*.csv")):
        with path.open() as fp:
            header = next((s for s in fp if not s.startswith("#")), "")
        if header.startswith("round,slot,group,strategy,"):
            study, = [s for s in PANEL if RESULTS / s in path.parents]
            by_study[study].append(path)
    require(set(by_study) == PANEL.keys(), set(by_study) ^ PANEL.keys())
    return by_study


def verify_failure():
    directory = RESULTS / FAILED
    require("len is 5 but the index is 5" in (directory / "ontology-pos.time").read_text(), FAILED)
    original, new = [], []
    for case, dst in ((FAILED, original), (FIXED, new)):
        with (RESULTS / case / "ontology.jsonl").open() as fp:
            dst.extend(map(json.loads, fp))
    def ids(rows):
        return {r["layout"]: r["build"]["sha256"] for r in rows if "build" in r}

    require(ids(original)["detach-0"] == ids(original)["detach-local-0"], FAILED)
    require(ids(original) == ids(new), "corrected image identities")
    require(original[0]["driver"] != new[0]["driver"], "new driver required")


def published(panels):
    """Check that the three release commits all retained the same earlier traces."""
    records = []
    for rev in RELEASES:
        blobs = {name: digest(historical(rev, HERE / name)) for name in FILES}
        require(blobs == panels["frontier/a17-forward"]["sha256"], rev)
        count = 0
        for study, record in panels.items():
            version = re.match(r"(?:frontier|reverse)/a(\d+)", study)
            if not version or int(version[1]) > 17:
                continue
            for r in record["traces"]:
                require(digest(historical(rev, RESULTS / r["path"])) == r["sha256"], r["path"])
                count += 1
        records.append(dict(rev=rev, driver=blobs, traces=count))
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", action="store_true", help="rebuild receipt from original git objects")
    args = parser.parse_args()
    panels, totals = {}, Counter()
    saved = None if args.extract else json.loads(ARCHIVE.read_text())
    for study, paths in traces().items():
        src = source(study) if args.extract else saved["panels"][study]
        require(src["rev"] == PANEL[study], study)
        require(src["slots"] == ([0, 2, 5, 3, 6] if study == FAILED else list(range(len(src["arms"])))), study)
        records = [trace(study, p, src["arms"]) for p in paths]
        panels[study] = {**src, "traces": records, "superseded_by": CORRECTIONS.get(study)}
        key = "excluded" if study in CORRECTIONS else "matched"
        totals[key + "_traces"] += len(records)
        totals[key + "_rows"] += sum(r["rows"] for r in records)
    verify_failure()
    releases = published(panels) if args.extract else saved["releases"]
    require(tuple(r["rev"] for r in releases) == RELEASES, releases)
    for r in releases:
        require(r["driver"] == panels["frontier/a17-forward"]["sha256"], r)
        require(r["traces"] == 54, r)
    data = dict(panels=panels, releases=releases, totals=dict(totals))
    if args.extract:
        ARCHIVE.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    else:
        require(saved == data, "dispatch receipt")
    print(data["totals"])


if __name__ == "__main__":
    main()
