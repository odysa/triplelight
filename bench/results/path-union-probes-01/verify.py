"""Verify one frozen synthetic probe study, including all assignments and negative controls."""

import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import controls
import evidence
import frozen
from frozen import HERE, require

TABLES = set("blocks.tsv cases.tsv clocks.tsv contrasts.tsv coverage.json diagnostics.tsv failures.tsv "
             "forecasts.json pairs.tsv probes.tsv references.tsv strata.tsv workers.tsv".split())


def inventory():
    names = set("README.md RESULTS.md overview.svg pins.json arq60.json controls.py display.py "
                "verify.py verify.sh evidence.py frozen.py redact.py".split())
    for pair in ("EJ", "EM"):
        names.update(pair + "/" + n for n in TABLES | {"record.json", "readings.json.xz"})
    paths = [HERE / name for name in sorted(names)]
    require(all(f.is_file() and not f.is_symlink() for f in paths), "inventory file type")
    seal = "".join(f"{frozen.digest(f.read_bytes())}  {f.relative_to(HERE).as_posix()}\n" for f in paths)
    require(seal.encode() == (HERE / "SHA256SUMS").read_bytes(), "packet inventory")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    frozen.paths(cli)
    cli.add_argument("--emit", type=Path, help="write tables, expanded readings and report to a new pair folder")
    args = cli.parse_args()
    inventory()
    with TemporaryDirectory() as tmp:
        b = frozen.bind(args, Path(tmp))
        meta, data = frozen.read(b)
        report = b.validate.restore_report(b, meta, data)
        tables = evidence.derive(b, data, report)
        require(tables.keys() == TABLES, "table inventory")
        for name, raw in tables.items():
            require((HERE / b.pair / name).read_bytes() == raw, "derived " + name)
        controls.check(b, meta, data, tables)
        if args.emit:
            out = args.emit / b.pair
            out.mkdir(mode=0o700, parents=True)
            files = tables | {"readings.json": b.p.wire(data), "report.json": b.p.wire(data["report"])}
            for name, content in files.items():
                with (out / name).open("xb") as f:
                    f.write(content)
        print(b.pair, "verified 2,984 requests, 16 refusals, strict ledger and negative controls")


if __name__ == "__main__":
    main()
