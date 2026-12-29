"""Rebuild one campaign's graphs, references, forecasts and portable assignments offline."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import restore
from endpoint import audit

IDENTITY = "9871116e5676fdb53c843265f4a631607056b2fe7024790cc241c83dcaf25590"


def inventory():
    paths = sorted(p for p in HERE.rglob("*") if p.is_file() and p != HERE / "SHA256SUMS")
    lines = []
    for p in paths:
        audit.require(not p.is_symlink(), p.name)
        lines.append(f"{sha256(p.read_bytes()).hexdigest()}  {p.relative_to(HERE).as_posix()}\n")
    audit.require("".join(lines).encode() == (HERE / "SHA256SUMS").read_bytes(), "trial inventory")


def source_check(folder, registration, binaries, binding, protocol):
    source = json.loads(restore.checked(folder / "identity.json", IDENTITY))
    candidate = binding.TRIAL
    entry = source["studies"][candidate]
    expected = dict(
        registration_sha256=registration["registration_sha256"],
        pins=registration["pins"],
        incremental=binding.DELTA,
        kit=protocol.manifest(),
        kit_sha256=restore.ROOTS[candidate],
        profiles=list(protocol.PROFILE),
        version=protocol.VERSION,
    )
    audit.require(source["base"] == binding.BASE, "base revision")
    audit.require(all(entry[k] == v for k, v in expected.items()), "source registration")
    for arm in binding.PAIR:
        programs = source["releases"][arm]["binaries"]
        audit.require(programs == binaries[arm.lower()], "archived executable commitments")
        variant = source["variants"][arm]
        audit.require(variant["overlay_sha256"] == binding.INVENTORIES[arm], "overlay")
        audit.require(variant["patch_sha256"] == binding.CUMULATIVE[arm], "cumulative patch")


def endpoints(kit, candidate):
    predictions, totals, detail = audit.costs(kit)
    # This checks consistency of the endpoint explanation with the retained summary.
    # The companion result packet replays the individual observations.
    summary = json.loads((HERE / "endpoint" / f"{candidate}.json").read_bytes())
    changed = sorted(
        [api, arm, name, {"fill_seeks": totals[name] - cases[arm]["fill_seeks"]}]
        for api in ("http", "ids")
        for arm in "G" + candidate
        for name, cases in predictions.items()
        if totals[name] != cases[arm]["fill_seeks"]
    )
    expected = dict(
        candidate=candidate, report_sha256=audit.REPORTS[candidate], differences=detail,
        cells=168, preregistered_misses=changed, posthoc_misses=[],
    )
    audit.require(len(changed) == 8 and summary == expected, "endpoint residuals")


def generate(kit, args):
    sys.path.insert(0, str(kit))
    import binding
    import protocol as p
    import witness

    audit.require(binding.TRIAL == args.candidate, "campaign")
    pins = json.loads((HERE / "plans.json").read_bytes())
    registration = pins[binding.TRIAL]
    binaries = {b: pins["programs"][b] for b in binding.PAIR.lower()}
    if args.source:
        source_check(args.source, registration, binaries, binding, p)
    if args.results:
        saved = json.loads((args.results / binding.PAIR / "record.json").read_bytes())
        audit.require(saved["seal"] == registration["registration_sha256"], "registration")
        audit.require(saved["report"] == audit.REPORTS[binding.TRIAL], "report identity")
        audit.require(saved["binaries"] == binaries, "executables")
        for profile in p.PROFILE:
            entry = saved["profiles"][profile]
            audit.require(entry["plan"] == registration["pins"][profile], "original plan")
            audit.require(entry["portable"] == registration["portable"][profile], "portable plan")
    relative = {
        b: {api: {"path": f"{b}/{exe}", "sha": programs[api]} for api, exe in p.APIS.items()}
        for b, programs in binaries.items()
    }
    if args.emit:
        args.emit.mkdir(mode=0o700)
    total = 0
    for profile in p.PROFILE:
        plan, graph, cases = p.experiment(profile, relative)
        expected = registration["portable"][profile]
        audit.require(p.digest(p.wire(plan)) == expected, "changed " + profile + " plan")
        total += plan["assigned"]
        if profile == "nested":
            forecasts = p.wire(witness.derive(graph, cases))
            audit.require(forecasts == (kit / "predictions.json").read_bytes(), "forecast drift")
            endpoints(kit, binding.TRIAL)
        if args.emit:
            out = args.emit / profile
            out.mkdir()
            with gzip.GzipFile(out / "graph.nt.gz", mode="xb", mtime=0, compresslevel=3) as stream:
                stream.write(graph)
            (out / "cases.json").write_bytes(p.wire(cases))
            (out / "portable.json").write_bytes(p.wire(plan))
            if profile == "nested":
                (out / "predictions.json").write_bytes(forecasts)
        del graph, cases
    audit.require(total == 2984, "assignment count")
    print(f"G/{binding.TRIAL} verified 3 fixtures, {total:,} assignments and 42 nested forecasts. "
          "Eight registered endpoint discrepancies retained.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", choices=restore.ROOTS)
    parser.add_argument("--source", type=Path, help="also match the sibling source identity")
    parser.add_argument("--results", type=Path, help="also match sibling campaign records")
    parser.add_argument("--emit", type=Path, help="write portable inputs to a new directory")
    parser.add_argument("--tests", action="store_true", help="also run the frozen Python tests")
    args = parser.parse_args()
    inventory()
    with tempfile.TemporaryDirectory() as tmp:
        kit = Path(tmp) / "kit"
        restore.restore(args.candidate, kit)
        generate(kit, args)
        if args.tests:
            subprocess.run([sys.executable, "-IBS", "-Werror", str(kit / "tests.py")], check=True)


if __name__ == "__main__":
    main()
