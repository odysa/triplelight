"""Verify one independently registered treatment against its source and portable plans."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from restore import KITS, checked, digest, manifest, parent, require, restore
from source import identity

GE_PLANS = "20204f1d8e0312900b2a0af3b35536697b80fb04542fdb007c683312c29e84b9"
AGE_SOURCE = "9871116e5676fdb53c843265f4a631607056b2fe7024790cc241c83dcaf25590"


def inventory():
    names = ("README.md", "drivers.xz", "identity.json", "restore.py", "source.py", "source.xz",
             "test_verify.py", "verify.py", "verify.sh")
    files = {key: (HERE / key).read_bytes() for key in names}
    require(manifest(files) == (HERE / "SHA256SUMS").read_bytes(), "packet inventory")


def programs(meta, arms, apis):
    return {arm.lower(): {api: {"path": arm.lower() + "/" + name,
                                "sha": meta["releases"][arm]["binaries"][api]}
                          for api, name in apis.items()} for arm in arms}


def remap(plan, pair, binaries, files, seed):
    # Recover the frozen G/E assignment with the original binary names and checksums.
    labels = str.maketrans(pair, "GE")
    jobs = [job | {"arm": job["arm"].translate(labels)} for job in plan["schedule"]]
    return plan | dict(version=seed, kit=files, binaries=binaries,
                       arms=plan["arms"].translate(labels), schedule=jobs)


def forecasts(driver, profile, graph, cases, plan):
    p = driver.p
    row = dict(graph=plan["graph"], cases=plan["cases"], assigned=plan["assigned"],
               bytes=len(graph), triples=plan["triples"], schedule=digest(p.wire(plan["schedule"])))
    if driver.PAIR == "EJ":
        if profile == "nested":
            require(p.wire(driver.derive(graph, cases)) == (p.HERE / "predictions.json").read_bytes(),
                    "J forecast")
    else:
        driver.check_forecast(profile, graph, cases)
        direct = [driver.EXPECTED[key] for key in cases if driver.EXPECTED[key] is not None]
        row.update(predicted_markers=len(direct),
                   predicted_edges={a: sum(m[a]["edge_seeks"] for m in direct) for a in driver.PAIR})
    return row


def matching_record(rec, meta, pair):
    study = meta["studies"][pair]
    require(all(rec[key] == study[key] for key in ("seal", "receipt", "report", "kit")),
            "measurement receipts")
    for key in ("plan", "portable"):
        require({p: v[key] for p, v in rec["profiles"].items()} == study[key], key + " pins")
    require(rec["binaries"] == {a.lower(): meta["releases"][a]["binaries"] for a in pair},
            "measurement programs")


def verify(pair, results, kit):
    meta = identity()
    entry = meta["studies"][pair]
    prior = json.loads(checked(results / "path-union-https-trial-01/registrations.json", GE_PLANS))
    ages = json.loads(checked(results / "path-union-age-source-01/identity.json", AGE_SOURCE))
    old_files = {name: digest(data) for name, data in parent(results).items()}
    sys.path.insert(0, str(kit))
    import study

    p = study.p
    require(study.PAIR == pair and p.VERSION == entry["version"]
            and study.BASE == meta["base"] and study.DELTA == entry["incremental"],
            "study identity")
    require(entry["kit"] == p.sha(kit / "SHA256SUMS"), "driver assignment")
    for arm in pair:
        variant = meta["variants"][arm]
        require(p.sha(kit / (arm + ".sha256")) == study.INVENTORIES[arm] == variant["overlay_sha256"]
                and study.CUMULATIVE[arm] == variant["patch_sha256"], "source binding")
    active = programs(meta, pair, p.APIS)
    baseline = programs(ages, "GE", p.APIS)
    sizes, names = {}, set()
    require(p.PROFILE.keys() == entry["portable"].keys() == entry["plan"].keys(), "profiles")
    for profile in p.PROFILE:
        plan, graph, cases = p.experiment(profile, active)
        require(digest(p.wire(plan)) == entry["portable"][profile], "portable " + profile)
        old = remap(plan, pair, baseline, old_files, p.ORDER_SEED)
        require(digest(p.wire(old)) == prior["GE"]["portable"][profile], "changed G/E design")
        require(names.isdisjoint(cases), "repeated case")
        names.update(cases)
        sizes[profile] = forecasts(study, profile, graph, cases, plan)
        del graph
    if pair == "EM":
        require(study.EXPECTED.keys() == names, "prediction coverage")
    calibration = dict(kit=digest(p.wire(p.manifest())), profiles=sizes, abi=p.VERSION)
    require(digest(p.wire(calibration)) == entry["calibration"], "calibration digest")
    measurements = results / "path-union-probes-01"
    if measurements.exists():
        matching_record(json.loads((measurements / pair / "record.json").read_bytes()), meta, pair)
    total = sum(row["assigned"] for row in sizes.values())
    print(f"{pair} verified {len(names)} cases, {total:,} assignments, forecast and source bindings.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pair", choices=KITS)
    parser.add_argument("--results", type=Path, default=HERE.parent)
    parser.add_argument("--tests", action="store_true")
    args = parser.parse_args()
    inventory()
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / "kits"
        restore(args.results, output)
        kit = output / args.pair
        verify(args.pair, args.results, kit)
        if args.tests:
            subprocess.run([sys.executable, "-IBS", "-Werror", str(kit / "tests.py")], check=True)
