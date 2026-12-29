"""Custodial check of the original sealed acquisition and extraction of portable readings."""

import argparse
from contextlib import redirect_stdout
from io import BytesIO, TextIOWrapper
import lzma
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import frozen as binding
from frozen import require, pinned, digest


def project(b, work, observations):
    import study
    p, wire = b.p, b.p.wire
    seal = b.plan["seal"]
    bundle = study.registration(work, seal)
    args = SimpleNamespace(work=work, seal=seal, receipt=b.pins["receipt"])
    with TextIOWrapper(BytesIO(), encoding="ascii") as out:
        with redirect_stdout(out):
            require(study.replay(args, bundle) == 0, "invalid original acquisition")
        raw = out.buffer.getvalue()
    require(digest(raw) == b.pins["report"], "original report bytes")
    report = p.read(raw)
    receipt = p.read(pinned(work / "acquisition.json", b.pins["receipt"]))
    provenance = bundle["provenance"]
    history = {k: provenance[k] for k in ("base", "incremental", "cumulative")}
    history["sources"] = {a: {k: info[k] for k in ("sha", "checked")}
                          for a, info in provenance["sources"].items()}
    fields = ("bytes", "sha", "source_sha256", "g_source_sha256")
    history["histories"] = [{k: row[k] for k in fields if k in row} for row in provenance["histories"]]
    bins = {a: {api: row[api]["sha"] for api in p.APIS} for a, row in bundle["binaries"].items()}
    meta = dict(version=p.VERSION, seal=seal, receipt=b.pins["receipt"], report=b.pins["report"],
                kit=b.plan["kit"], binaries=bins, provenance=history, profiles={},
                context=b.extractor.context(observations))
    del meta["context"]["uptime_delta_minutes"]
    sessions, bodies = {}, {}
    epoch = None
    for profile, pin in bundle["pins"].items():
        root = work / profile
        run = root / "run"
        plan = p.read(pinned(root / "plan/plan.json", pin))
        reduced = plan | {"binaries": binding.portable(p, bins)}
        snap = p.read((run / "snapshot.json").read_bytes())
        require(set(snap) == {"MANIFEST", "dictionary.unified", "osp", "pos", "pso", "spo"},
                "unexpected files in snapshot")
        meta["profiles"][profile] = dict(plan=pin, portable=digest(wire(reduced)), graph=plan["graph"],
                                        cases=plan["cases"], triples=plan["triples"],
                                        stored_bytes=sum(v["bytes"] for v in snap.values()),
                                        snapshot=digest(wire(snap)))
    binding.check_source(b, meta)
    for profile in p.PROFILE:
        root = work / profile
        run = root / "run"
        plan = p.read(pinned(root / "plan/plan.json", bundle["pins"][profile]))
        if epoch is None:
            epoch = p.read((run / "001/launch.json").read_bytes())["enter_ns"]
        sessions[profile] = [b.extractor.job_data(p, run, job, epoch, bodies) for job in plan["schedule"]]
    data = dict(acquisition=receipt, report=report, bodies=bodies, sessions=sessions)
    for raw in (wire(data), wire(meta)):
        require(b"/" not in re.sub(rb"https://example[.]org/(?:union|arm/[uab])/", b"", raw),
                "unexpected path in portable data")
    meta["readings"] = digest(wire(data))
    return meta, data


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    binding.paths(cli)
    for name in ("work", "before", "after"):
        cli.add_argument("--" + name, required=True, type=Path)
    cli.add_argument("--out", type=Path, help="create a fresh export instead of checking the publication")
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        b = binding.bind(args, Path(tmp))
        meta, data = project(b, args.work.resolve(), (args.before, args.after))
        wire = b.p.wire
        if args.out:
            args.out.mkdir(mode=0o700)
            (args.out / "record.json").write_bytes(wire(meta))
            (args.out / "readings.json.xz").write_bytes(lzma.compress(wire(data), preset=4))
        else:
            expected, saved = binding.read(b)
            require(wire(meta) == wire(expected) and wire(data) == wire(saved), "custodial replay")
    print(args.pair, "original acquisition and exact report verified")


if __name__ == "__main__":
    main()
