"""Offline replay of the synthetic K/G publication, including derived tables and chart."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture as c
import metrics
import presentation
import replay

ARTIFACTS = {
    "RESULTS.md", "blocks.tsv", "cases.tsv", "clocks.tsv", "contrasts.tsv", "diagnostics.tsv",
    "failures.tsv", "overview.svg", "probes.tsv", "workers.tsv",
}
STATIC = {
    "README.md", "capture.py", "extract.py", "metrics.py", "presentation.py", "readings.json.xz",
    "record.json", "replay.py", "test_replay.py", "verify.py", "verify.sh", "kit/SHA256SUMS",
}


def inventory():
    expected = STATIC | ARTIFACTS | {"kit/" + name for name in c.protocol.manifest()}
    paths = [(c.HERE / key) for key in sorted(expected)]
    c.require(all(p.is_file() and not p.is_symlink() for p in paths), "regular files only")
    lines = "".join(f"{c.protocol.sha(p)}  {p.relative_to(c.HERE).as_posix()}\n" for p in paths)
    c.require(lines.encode() == (c.HERE / "SHA256SUMS").read_bytes(), "publication inventory")


def derived(meta, data):
    summary, files = metrics.tables(data)
    files["RESULTS.md"] = presentation.markdown(meta, data, summary)
    files["overview.svg"] = presentation.chart(summary)
    c.require(set(files) == ARTIFACTS, "report coverage")
    return files


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, default=c.SOURCE, help="directory containing identity.json")
    cli.add_argument("--emit", type=Path, help="also write the readings, report and tables to a new directory")
    args = cli.parse_args()
    inventory()
    meta, data = c.read(c.HERE)
    results = replay.verify(meta, data, args.source)
    files = derived(meta, data)
    for key, value in files.items():
        c.require((c.HERE / key).read_bytes() == value, "derived file drift in " + key)
    if args.emit:
        args.emit.mkdir(mode=0o700)
        outputs = files | {"readings.json": c.wire(data), "report.json": c.wire(data["report"])}
        for name, value in outputs.items():
            with (args.emit / name).open("xb") as stream:
                stream.write(value)
    total = sum(profile["coverage"]["attempted"] for profile in results.values())
    failed = sum(profile["coverage"]["failed"] for profile in results.values())
    print(f"Replayed {total} synthetic requests, including {failed} memory limits. "
          "Registration pins, sealed report, typed answers, traces, tables and chart agree.")


if __name__ == "__main__":
    main()
