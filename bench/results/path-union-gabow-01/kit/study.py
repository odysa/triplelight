"""Register, collect once, or re-audit the sparse-to-Gabow experiment."""

import argparse
import json
import os
from pathlib import Path
import signal
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol as p
import report
import runner
from suite import digest, require, wire

BASE = "56228c321436fb82d59cb467b9b6cee4ba511db8"
INVENTORIES = {
    "K": "56aed4f22553ad77f81120b6d0099081433c3abaaa80aa86405f8151cc0dfbe3",
    "G": "7628b2fcebde0aa3302e526d4ffce29438de482818f35405cd24ab22125149c4",
}
CUMULATIVE = {
    "K": "4f31daf7f354229c852ee4994a7923cf1d2b93248f67baf3a9171c47c3d8a935",
    "G": "b83a972320baef770f550afc66a49647ddc8f3b0c6a1736bed497874cd3ebd60",
}
IDENTITY = "cc86cbb2f8411b82dc390e4449e85351106ec343fb05e4bbd574f35e1f029836"
DELTA = "81d53d0f66d6150afbc58912d5b2ba0977724d1050af5ea337f842912e84bb20"


def source(path, arm):
    inventory = p.HERE / f"{arm}.sha256"
    expected = INVENTORIES[arm]
    require(p.sha(inventory) == expected, "kit inventory changed")
    if path.is_dir():
        for line in inventory.read_text().splitlines():
            sha, item = line.split("  ")
            require(p.sha(path / item) == sha, f"changed {arm} file {item}")
        mode = "twenty_files"
    else:
        require(p.sha(path) == expected, f"{arm} source pin")
        mode = "inventory_only"
    return dict(path=str(path.resolve()), sha=expected, checked=mode)


def evidence(paths):
    records = []
    for x in paths:
        record = dict(path=str(x.resolve()), bytes=x.stat().st_size, sha=p.sha(x))
        if record["sha"] == IDENTITY or x.resolve().name == "identity.json":
            require(record["sha"] == IDENTITY, "source bridge pin")
            bridge = json.loads(x.read_bytes())
            require(bridge["base"] == BASE and bridge["delta"]["sha256"] == DELTA, "source bridge base")
            record["source_sha256"] = {}
            for a in "KG":
                variant = bridge["variants"][a]
                require(
                    variant["files"] == 642
                    and variant["overlay_sha256"] == INVENTORIES[a]
                    and variant["patch_sha256"] == CUMULATIVE[a],
                    "source bridge variant",
                )
                record["source_sha256"][a] = variant["source_sha256"]
        records.append(record)
    return records


def provenance(k_source, g_source, diff, history):
    require(p.sha(diff) == DELTA, "incremental patch")
    return dict(
        base=BASE,
        sources=dict(K=source(k_source, "K"), G=source(g_source, "G")),
        diff=str(diff.resolve()),
        incremental=DELTA,
        cumulative=CUMULATIVE,
        histories=evidence(history),
    )


def check_inputs(bundle):
    reg = bundle["provenance"]
    args = [Path(reg["sources"][arm]["path"]) for arm in "KG"]
    histories = [Path(x["path"]) for x in reg["histories"]]
    require(provenance(*args, Path(reg["diff"]), histories) == reg, "provenance changed")


def freeze(args):
    work = args.work
    prov = provenance(args.k_source, args.g_source, args.diff, args.history)
    bins = p.binaries(args.k_bin, args.g_bin)
    work.mkdir(mode=0o700)
    pins = {}
    for profile in p.PROFILE:
        folder = work / profile / "plan"
        folder.mkdir(parents=True)
        plan, data, cases = p.experiment(profile, bins)
        runner.write(folder / "graph.nt", data)
        runner.write(folder / "cases.json", wire(cases))
        runner.write(folder / "plan.json", wire(plan))
        pins[profile] = digest(wire(plan))
        del data
    bundle = dict(
        version=p.VERSION,
        profiles=list(p.PROFILE),
        provenance=prov,
        kit=p.manifest(),
        binaries=bins,
        pins=pins,
    )
    data = wire(bundle)
    runner.write(work / "registration.json", data)
    print(digest(data))


def registration(work, seal):
    raw = (work / "registration.json").read_bytes()
    require(digest(raw) == seal, "external registration seal")
    bundle = p.read(raw)
    require(bundle["version"] == p.VERSION and bundle["kit"] == p.manifest(), "kit changed")
    require(
        bundle["profiles"] == list(p.PROFILE) and bundle["pins"].keys() == p.PROFILE.keys(),
        "profile coverage",
    )
    prov = bundle["provenance"]
    require(
        prov["incremental"] == DELTA
        and prov["base"] == BASE
        and prov["cumulative"] == CUMULATIVE
        and {a: r["sha"] for a, r in prov["sources"].items()} == INVENTORIES,
        "source commitments",
    )
    bins = bundle["binaries"]
    require(
        set(bins) == {"k", "g"}
        and all(x.keys() == p.APIS.keys() for x in bins.values())
        and len({d["sha"] for x in bins.values() for d in x.values()}) == 4,
        "four programs",
    )
    for name, pin in bundle["pins"].items():
        raw = (work / name / "plan/plan.json").read_bytes()
        plan = p.read(raw)
        require(
            digest(raw) == pin and plan["profile"] == name and plan["binaries"] == bins, "mixed plan"
        )
    return bundle


def receipts(work):
    """Anchor setup, launch, attempts, logs, and bodies independently from derived scores."""
    result = {}
    for name in p.PROFILE:
        folder = work / name / "run"
        files = {}
        for path in sorted(folder.rglob("*")):
            rel = path.relative_to(folder)
            if "scratch" in rel.parts or rel.parts[0] == "store":
                continue
            require(not path.is_symlink(), "receipt symlink")
            if path.is_file():
                files[str(rel)] = p.sha(path)
        result[name] = digest(wire(files))
    return result


def run(args, bundle):
    work = args.work
    check_inputs(bundle)
    require(not any((work / name / "run").exists() for name in p.PROFILE), "existing run")
    runner.write(work / "run.started", wire(dict(seal=args.seal)))

    def interrupt(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    status = {}
    for name in p.PROFILE:
        base = work / name
        print(f"collecting {name}", file=sys.stderr, flush=True)
        status[name] = runner.run(
            SimpleNamespace(plan=base / "plan", output=base / "run", pin=bundle["pins"][name])
        )
    check_inputs(bundle)
    data = wire(dict(seal=args.seal, status=status, captures=receipts(work)))
    runner.write(work / "acquisition.json", data)
    print(digest(data))
    return int(any(status.values()))


def replay(args, bundle):
    work = args.work
    file = work / "acquisition.json"
    receipt = None
    if file.exists():
        data = file.read_bytes()
        receipt = digest(data)
        end = p.read(data)
        require(end["seal"] == args.seal and end["captures"] == receipts(work), "capture changed")
    if args.receipt:
        require(args.receipt == receipt, "external capture seal")
    require(report.one(work / "run.started") == dict(seal=args.seal), "run seal")
    results = {}
    for name in p.PROFILE:
        root = work / name
        pin = bundle["pins"][name]
        if (root / "run/start.json").exists():
            results[name] = report.audit(root / "plan", pin, root / "run")
        else:
            plan, cases = p.load(root / "plan", pin)
            results[name] = dict(
                pin=pin, valid=False, closed=0, **report.summarize(plan, cases, {}, {}, False)
            )
    if receipt:
        require(
            end["status"] == {n: int(not r["valid"]) for n, r in results.items()}, "status disagreement"
        )
    valid = receipt is not None and all(r["valid"] for r in results.values())
    sys.stdout.buffer.write(wire(dict(seal=args.seal, receipt=receipt, valid=valid, results=results)))
    return int(not valid)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(required=True, dest="action")
    f = commands.add_parser("freeze")
    for arg in ("work", "k-bin", "g-bin", "k-source", "g-source", "diff"):
        f.add_argument("--" + arg, required=True, type=Path)
    f.add_argument("--history", action="append", type=Path, default=[])
    for command in ("run", "report"):
        x = commands.add_parser(command)
        x.add_argument("--work", type=Path, required=True)
        x.add_argument("--seal", required=True)
        if command == "report":
            x.add_argument("--receipt")
    args = cli.parse_args()
    args.work = args.work.resolve()
    if args.action == "freeze":
        return freeze(args)
    bundle = registration(args.work, args.seal)
    if args.action == "run":
        return run(args, bundle)
    return replay(args, bundle)


if __name__ == "__main__":
    sys.exit(main())
