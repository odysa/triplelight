"""Audit one independent HTTPS campaign without launching an engine."""

import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis
import binding_io as binding
from binding_io import HERE, require
import controls
import validate


def artifacts(pair):
    names = {"blocks.tsv", "cases.tsv", "clocks.tsv", "contrasts.tsv", "coverage.json",
             "diagnostics.tsv", "failures.tsv", "predictions.json", "probes.tsv",
             "references.tsv", "strata.tsv", "workers.tsv"}
    return names if pair == "KG" else names | {"forecasts.tsv"}


def inventory():
    names = set("README.md RESULTS.md overview.svg pins.json binding_io.py controls.py verify.py "
                "verify.sh validate.py analysis.py display.py redact.py".split())
    for pair in binding.PAIRS:
        names.update(pair + "/" + item for item in artifacts(pair) | {"record.json", "readings.json.xz"})
    paths = [HERE / name for name in sorted(names)]
    require(all(p.is_file() and not p.is_symlink() for p in paths), "publication file type")
    sums = "".join(f"{binding.digest(p.read_bytes())}  {p.relative_to(HERE).as_posix()}\n" for p in paths)
    require(sums.encode() == (HERE / "SHA256SUMS").read_bytes(), "publication inventory")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    binding.paths(cli)
    cli.add_argument("--emit", type=Path, help="export expanded readings, original report and tables")
    args = cli.parse_args()
    inventory()
    with TemporaryDirectory() as tmp:
        b = binding.bind(args, Path(tmp))
        meta, data = binding.read(b)
        report = validate.restore_report(b, meta, data)
        files = analysis.derive(b, data, report)
        require(files.keys() == artifacts(b.pair), "table population")
        for name, body in files.items():
            require((HERE / b.pair / name).read_bytes() == body, "derived table changed: " + name)
        controls.check(b, meta, data)
        if args.emit:
            out = args.emit / b.pair
            out.mkdir(mode=0o700, parents=True)
            files.update({"readings.json": b.p.wire(data), "report.json": b.p.wire(data["report"])})
            for name, body in files.items():
                with (out / name).open("xb") as output:
                    output.write(body)
    print(b.pair, sum(b.plan["assigned"].values()), "assignments verified, including refusals and losses")


if __name__ == "__main__":
    main()
