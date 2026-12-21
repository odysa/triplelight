"""Make a private input set from the independently reproduced YAGO v2 base."""

import argparse
import json
from pathlib import Path
from shutil import copyfile

from contact_demo import checksum, require
from contact_yago import fingerprint, targets
from contact_yago_cases import GRAPH, MANIFESTS, cases
from contact_yago_report import receipt


def prepare(checkout, base, output):
    archive = Path(__file__).resolve().parents[2] / "results/crj-contact/yago"
    metadata = receipt(archive, "ledger")["meta"]
    require(checksum((base / "graph.nt").read_bytes()) == GRAPH, "different YAGO excerpt")
    results = checkout / "bench/results"
    output.mkdir(mode=0o700)
    copyfile(base / "graph.nt", output / "graph.nt")
    for name in MANIFESTS:
        directory = results / name if name.startswith("system-") else results / "system-yago-v2" / name
        (output / name).mkdir()
        for member in ("manifest.json", "direct.json", "queries.json"):
            copyfile(directory / member, output / name / member)
    refs = targets(cases(output))
    require(refs == metadata["requests"], "regenerated target changed")
    (output / "db").mkdir()
    for name, digest in metadata["db"].items():
        fresh = output / "db" / name
        copyfile(base / "db" / name, fresh)
        require(checksum(fresh.read_bytes()) == digest, "different store file " + name)
    # The old descriptor is applicable because every physical byte agrees.
    (output / "native.json").write_text(json.dumps(metadata["native"], sort_keys=True) + "\n")
    return fingerprint(refs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("checkout", "base", "output"):
        parser.add_argument(argument, type=Path)
    print(prepare(**vars(parser.parse_args())))
