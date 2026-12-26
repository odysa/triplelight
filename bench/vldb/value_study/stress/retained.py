"""Pack or replay the archived value-layout challenge. Never run a stored query or program."""

import argparse
from collections import Counter
import gzip
from pathlib import Path
import sys

import challenge
from fixture import digest, parse, require

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "seeds"), str(HERE / "optional")]
import seed_bundle
import optional_check as optional


LAYOUTS = ("legacy", "source")
RELEASES = ("V3", "V5", "V6", "V8", "V9", "V9a", "V10")
SUITES = dict(matrix=309, mixed=128, more=43, smoke=12, fanout=32, rectangle=60,
              seeded=76, replicas=126, degrees=60)
READERS = ("A", "V3", *LAYOUTS)
REVISION = "8e9283fdc2571c551fc48c4220d1bd93688b3203"
BINARY = "6e928cd1317be745b334f6dd985845d23b30bdacb4108e4c58de3ada6f7ed234"
SEED = "8d9182e38be3713b1a8a9efc420aa106cdc367539b83ce3c7be800aaf94b53c3"
ZIP = "fa468f02215ff819d3cac3cde2a1346fa4eb49ffd614f567e95c47aec3630acd"


def read_inputs(folds, optionals, differential, source):
    """Keep the observed responses. Do not import the directories' private command logs."""
    records = {}
    for tag in RELEASES:
        for label in (tag, "legacy" + tag):
            raw = (folds / f"diag-{label}.json").read_bytes()
            report = challenge.check_report(raw)
            require(set(report["candidates"]) == {label}, "different comparison")
            records[label] = dict(capture=report["candidates"][label], report_sha256=digest(raw))
    optional.check_inputs(optionals, optional.cases())
    arms = {}
    for layout in LAYOUTS:
        root = optionals / layout
        arms[layout] = dict(receipt=parse((root / "collection.receipt").read_bytes()),
                            replies={p.stem: p.read_bytes().decode() for p in root.glob("*.json")})
    tables = {name: {arm: parse((differential / f"{name}.{arm}.json").read_bytes())
                     for arm in ("queries", *READERS)} for name in SUITES}
    return dict(schema="value-fold-observations-v1", folds=records, optional=arms,
                graph=source.read_bytes().decode(), differential=tables)


def comparison(answer):
    """Compare all RDF JSON fields, projected variables and multiplicities. Ignore row order."""
    if "error" in answer:
        require(answer.get("code") == 1 and "function <urn:unknown> is not supported" in answer["error"],
                "unexpected error")
        return answer
    require(set(answer) == {"head", "results"}, "unknown result shape")
    return (answer["head"]["vars"], Counter(challenge.encode(row) for row in answer["results"]["bindings"]))


def differences(data):
    require(set(data) == set(SUITES), "changed panel")
    output = {}
    for name, count in SUITES.items():
        cells = data[name]
        queries = cells["queries"]
        require(len(queries) == count and set(cells) == {"queries", *READERS}
                and all(cells[arm].keys() == queries.keys() for arm in READERS), "changed panel coverage")
        different = {k: [] for k in ("A", "V3", "legacy")}
        errors = []
        for case in sorted(queries):
            outcomes = {k: comparison(cells[k][case]) for k in READERS}
            if any(isinstance(v, dict) for v in outcomes.values()):
                require(all(isinstance(v, dict) for v in outcomes.values()), "asymmetric error")
                errors.append(case)
            for other in different:
                if outcomes["source"] != outcomes[other]:
                    different[other].append(case)
        output[name] = dict(assigned=count, unsupported=errors, different=different)
    return output


def check_receipt(meta, layout):
    require(meta["revision"] == REVISION and meta["binary_sha256"] == BINARY
            and meta["layout"] == layout, "wrong release or layout")


def replay(saved):
    require(saved["schema"] == "value-fold-observations-v1" and len(saved["graph"].splitlines()) == 25,
            "different registration")
    labels = {v for tag in RELEASES for v in (tag, "legacy" + tag)}
    require(set(saved["folds"]) == labels and set(saved["optional"]) == set(LAYOUTS), "missing arm")
    totals = {}
    for name, packet in sorted(saved["folds"].items()):
        meta = packet["capture"]["metadata"]
        if name.endswith("V10"):
            check_receipt(meta, "legacy" if name.startswith("legacy") else "source")
        report = challenge.report({name: packet["capture"]})
        require(digest(challenge.encode(report)) == packet["report_sha256"], "different fold observation")
        totals[name] = {k: report["summary"][f"{k}-vs-{name}"]["strict"] for k in ("main", "jena")}
    probes = optional.cases()
    controls = {}
    for layout, packet in saved["optional"].items():
        check_receipt(packet["receipt"], layout)
        raw = {k: body.encode() for k, body in packet["replies"].items()}
        arm = optional.replay(raw, probes, packet["receipt"])
        controls[layout] = dict(Counter(row["strict"] for row in arm["answers"].values()))
    return dict(folds=totals, optional=controls, differential=differences(saved["differential"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pack", type=Path, nargs=4, metavar=("FOLDS", "OPTIONAL", "DIFFERENTIAL", "GRAPH"))
    mode.add_argument("--sha256", help="trusted compressed observations digest for replay")
    args = parser.parse_args()
    seed = (args.directory / "seed-scorecard-v10.zip.gz").read_bytes()
    require(digest(seed) == SEED, "changed seed capture")
    seed_bundle.verify(gzip.decompress(seed), ZIP)
    packet = args.directory / "observations.json.gz"
    report = args.directory / "outcomes.json"
    if args.pack:
        body = challenge.encode(read_inputs(*args.pack))
        summary = replay(parse(body))
        with packet.open("xb") as out:
            with gzip.GzipFile(fileobj=out, filename="", mode="wb", mtime=0) as stream:
                stream.write(body)
        with report.open("xb") as out:
            out.write(challenge.encode(summary))
    raw = packet.read_bytes()
    require(args.pack or digest(raw) == args.sha256, "wrong archive")
    results = replay(parse(gzip.decompress(raw)))
    require(challenge.encode(results) == report.read_bytes(), "different retained outcomes")
    print(digest(raw), "V10", results["folds"]["V10"], "optional", results["optional"])
    for label, row in results["differential"].items():
        print(label, row["assigned"], "unsupported", len(row["unsupported"]),
              "source versus legacy", row["different"]["legacy"])


if __name__ == "__main__":
    main()
