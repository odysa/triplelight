"""Replay one paired session. Use verify.sh to verify both independent sessions."""

import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture as c
import metrics
import presentation

ARTIFACTS = {
    "RESULTS.md", "blocks.tsv", "cases.tsv", "clocks.tsv", "contrasts.tsv", "diagnostics.tsv",
    "failures.tsv", "forecasts.tsv", "overview.svg", "probes.tsv", "strata.tsv", "workers.tsv",
}
STATIC = {
    "README.md", "capture.py", "controls.py", "extract.py", "metrics.py", "presentation.py",
    "replay.py", "verify.py", "verify.sh",
}


def inventory():
    files = ARTIFACTS | {"readings.json.xz", "record.json"}
    expected = STATIC | {f"G{arm}/{name}" for arm in c.PINS for name in files}
    paths = [c.HERE / key for key in sorted(expected)]
    c.require(all(p.is_file() and not p.is_symlink() for p in paths), "regular files only")
    lines = "".join(f"{c.digest(p.read_bytes())}  {p.relative_to(c.HERE).as_posix()}\n" for p in paths)
    c.require(lines.encode() == (c.HERE / "SHA256SUMS").read_bytes(), "publication inventory")


def derived(candidate, meta, data, corrected):
    summary, files = metrics.tables(data, corrected)
    files["RESULTS.md"] = presentation.report(candidate, meta, data, summary)
    files["overview.svg"] = presentation.heatmap(candidate, summary)
    c.require(set(files) == ARTIFACTS, "report coverage")
    return files


def run(args, tmp):
    p = c.load(args.trial, args.candidate, tmp / "driver")
    import replay
    import controls

    meta, data = c.read(p)
    c.plans(p, args.trial, meta)
    results = replay.verify(meta, data, args.source)
    corrected = c.endpoint(p, args.trial, data["report"])
    files = derived(p.TRIAL, meta, data, corrected)
    for key, value in files.items():
        c.require((c.HERE / p.PAIR / key).read_bytes() == value, "derived file drift in " + key)
    controls.check(p, meta, data, args.source, corrected)
    if args.emit:
        out = args.emit / p.PAIR
        out.mkdir(mode=0o700, parents=True)
        outputs = files | {"readings.json": p.wire(data), "report.json": p.wire(data["report"])}
        for name, value in outputs.items():
            with (out / name).open("xb") as stream:
                stream.write(value)
    total = sum(v["coverage"]["attempted"] for v in results.values())
    failed = sum(v["coverage"]["failed"] for v in results.values())
    print(f"G/{p.TRIAL} replayed {total} requests with {failed} memory limits. "
          "Verified source pins, answers, forecasts, paired clocks and negative controls.")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("candidate", choices=c.PINS)
    cli.add_argument("--source", type=Path, default=c.SOURCE, help="directory with identity.json")
    cli.add_argument("--trial", type=Path, default=c.TRIAL, help="directory with restore.py")
    cli.add_argument("--emit", type=Path, help="export readings, tables and archived report under GH or GE")
    args = cli.parse_args()
    inventory()
    with TemporaryDirectory() as tmp:
        run(args, Path(tmp))


if __name__ == "__main__":
    main()
