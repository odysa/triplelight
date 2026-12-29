"""Read-only integrity and source replay for the ordered rank-page experiment."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "driver")]
import checks
import panel
import revision
from revision import canonical, digest, fingerprint


HISTORY = HERE / "history"
STUDY = "rankpages-338-v1"
RECEIPT = "9eef7c96c64a9796cbb9215d69912cebaac0ec07b09ef77e08d4155fdf32525f"
ORDERS = "69258a845e2235189ad49ef55f84e4444f93c6fbe832ed8e3ea1d3ee29b82319"


def read_sums(path):
    pins = {}
    for line in path.read_text("ascii").splitlines():
        h, name = line.split("  ")
        assert re.fullmatch("[0-9a-f]{64}", h) and name not in pins
        assert not Path(name).is_absolute() and ".." not in Path(name).parts
        pins[name] = h
    return pins


def inventory(directory, exact=False):
    pins = read_sums(directory / "SHA256SUMS")
    if exact:
        files = set()
        for path in directory.rglob("*"):
            assert not path.is_symlink() and (path.is_dir() or path.is_file())
            if path.is_file():
                files.add(str(path.relative_to(directory)))
        assert files == set(pins) | {"SHA256SUMS"}
    for name, expected in pins.items():
        assert panel.sha(directory / name) == expected, f"changed {name}"
    return pins


def historical():
    raw = (HISTORY / "receipt.json").read_bytes()
    assert digest(raw) == RECEIPT
    r = json.loads(raw)
    assert r["study"] == STUDY == panel.INTENT["study"]
    assert r["source"] == revision.SOURCE
    assert r["command_sha256"] == panel.sha(HISTORY / "build03.cmd")
    assert digest(canonical(r["plan"]) + b"\n") == r["pins"]["plan"]
    assert r["plan"]["errors.json"] == digest(b"[]\n")
    assert r["plan"]["intent.json"] == r["kit"]["intent.json"]
    assert set(r["binary"]) == set(panel.EXE)
    for key, h in r["binary"].items():
        assert r["plan"]["bin/" + key] == h
    portable = inventory(HERE / "driver", exact=True)
    names = ("grade.py", "scores.py", "trial.py", "run.sh", "intent.json")
    assert all(portable[k] == r["kit"][k] for k in names)
    assert {k for k in portable if portable[k] != r["kit"][k]} == {
        "README.md", "panel.py", "tests.py", "reference.py"
    }
    return r


def workload():
    provenance = panel.load(HISTORY / "provenance.json")
    refs = panel.load(HISTORY / "cases.json")
    assert fingerprint(provenance["inputs"]) == panel.INPUT_PIN
    files = {k: panel.sha(HISTORY / k) for k in ("cases.json", "provenance.json")}
    for name, r in refs.items():
        files[f"queries/{name}.rq"] = digest((r["query"] + "\n").encode())
    assert fingerprint(files) == panel.DATA_PIN and len(refs) == 36
    assert Counter(r["route"] for r in refs.values()) == {"rank": 30, "fallback": 3, "inactive": 3}
    schedules = [panel.keys(refs, b) for b in (*panel.GATES, *panel.BLOCKS)]
    assert digest(canonical(schedules) + b"\n") == ORDERS
    gate, *timed = schedules
    assert set(gate) == set(refs) and len(gate) == 36
    for a, b in zip(timed[::2], timed[1::2], strict=True):
        assert a == b[::-1] and len(set(a)) == len(a) == 24 and set(a) == set(timed[0])
    assert panel.settings("A", False) == panel.settings(None, False)
    assert all(panel.settings("R", d) == panel.settings("S", d) for d in (True, False))
    return provenance


def guarded(directory, proof):
    """Optional linkage only. The independent measurement replay regenerates actual answers."""
    for name, h in proof["helpers"].items():
        assert panel.sha(directory / name) == h
    items = proof["inputs"]
    assert read_sums(directory / "inputs.sha256") == items["data"]
    assert read_sums(directory / "store.sha256") == items["store"]
    for name in ("complete", "status.tsv"):
        assert panel.sha(directory / "jena" / name) == items["jena"][name]
    status = (directory / "jena/status.tsv").read_text().splitlines()
    assert status[0] == "name\tstatus\tbytes\tsha256"
    assert len(status) == 13
    for line, label in zip(status[1:], panel.BASES, strict=True):
        name, code, size, h = line.split("\t")
        assert name == label and code == "ok" and int(size) > 0
        assert items["jena"]["answers/" + name + ".json"] == h


def compare(index, record):
    for key in ("study", "source", "kit", "binary", "pins"):
        assert index[key] == record[key], key
    assert index["build_log_sha256"] == record["plan"]["build.log"]
    assert index["source_archive_sha256"] == record["plan"]["source.zip"]
    assert index["data_pin"] == panel.DATA_PIN and index["input_pin"] == panel.INPUT_PIN
    assert index["registered_order_sha256"] == ORDERS
    assert index["registered_slots"] == {"diagnostic": 6, "timed": 72}
    assert index["gate_calls"] == 432 and index["common_boot"] is True
    assert index["stage_errors"] == {s: [] for s in record["pins"]}
    assert index["stage_exits"] == {s: 0 for s in set(record["pins"]) | {"check"}}


def measurements(directory, record):
    pins = inventory(directory)
    assert pins["report.json"] == record["pins"]["report"]
    assert pins["provenance.json"] == panel.sha(HISTORY / "provenance.json")
    assert pins["intent.json"] == record["kit"]["intent.json"]
    assert "index.json" in pins
    compare(panel.load(directory / "index.json"), record)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, help="local Git clone containing the original base")
    parser.add_argument("--measurements", type=Path, help="cross-check the archived recording")
    parser.add_argument("--guarded", type=Path, help="ordered-groups-05/guarded/source")
    args = parser.parse_args()
    inventory(HERE, exact=True)
    revisions = revision.verify(args.repository)
    record = historical()
    checks.verify(record)
    proof = workload()
    if args.guarded:
        guarded(args.guarded, proof)
    if args.measurements:
        measurements(args.measurements, record)
    info = revisions[revision.MEASURED]
    print("Reconstructed three patches. Measured tree", info["tree"])
    print(info["count"], "inputs. Measured source", info["source"])
    print("2 earlier failures. 780 executor passes, 15 ignored. W3C cast-decimal failed in all four runs.")
    print("Git:", bool(args.repository), "Measurements:", bool(args.measurements), "Guarded:", bool(args.guarded))


if __name__ == "__main__":
    main()
