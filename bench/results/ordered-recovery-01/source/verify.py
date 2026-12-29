"""Read-only integrity and source replay for the group recovery experiment."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "driver")]
import arq
import checks
import panel
import revision
from revision import canonical, digest, fingerprint


HISTORY = HERE / "history"
STUDY = "rank-recovery-339-v1"
RECEIPT = "98bf585bccf42db7da501f9e01390f8ea4d8d7de3c18fefb85b7cbbf1969a9e4"
ORDERS = "c257b8f48ae84466c95454074adc4ed2197a5c8f0edae9fc9ad10027f61ed4e7"


def read_sums(path):
    pins = {}
    for line in path.read_text("ascii").splitlines():
        h, name = line.split("  ")
        assert re.fullmatch("[0-9a-f]{64}", h) and name not in pins
        assert not Path(name).is_absolute() and ".." not in Path(name).parts
        pins[name] = h
    return pins


def inventory(directory, exact=False, manifest="SHA256SUMS"):
    pins = read_sums(directory / manifest)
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
    assert r["command_sha256"] == panel.sha(HISTORY / "build01.cmd")
    assert digest(canonical(r["plan"]) + b"\n") == r["pins"]["plan"]
    assert r["plan"]["errors.json"] == digest(b"[]\n")
    assert r["plan"]["intent.json"] == r["kit"]["intent.json"]
    assert set(r["binary"]) == set(panel.EXE)
    for key, h in r["binary"].items():
        assert r["plan"]["bin/" + key] == h
    portable = inventory(HERE / "driver", exact=True)
    names = ("arq.sh", "tests.py", "grade.py", "scores.py", "trial.py", "run.sh", "intent.json")
    assert all(portable[k] == r["kit"][k] for k in names)
    assert {k for k in portable if portable[k] != r["kit"][k]} == {
        "README.md", "panel.py", "arq.py", "reference.py"
    }
    return r


def workload():
    provenance = panel.load(HISTORY / "provenance.json")
    refs = panel.load(HISTORY / "cases.json")
    assert fingerprint(provenance["inputs"]) == panel.INPUT_PIN
    files = {k: panel.sha(HISTORY / k) for k in ("cases.json", "provenance.json")}
    for name, r in refs.items():
        files[f"queries/{name}.rq"] = digest((r["query"] + "\n").encode())
    assert fingerprint(files) == panel.DATA_PIN and len(refs) == 68
    assert Counter(r["route"] for r in refs.values()) == {"rank": 30, "recover": 34, "fallback": 1, "inactive": 3}
    schedules = [panel.keys(refs, b) for b in (*panel.GATES, *panel.BLOCKS)]
    assert digest(canonical(schedules) + b"\n") == ORDERS
    gate, *timed = schedules
    assert set(gate) == set(refs) and len(gate) == 68
    for a, b in zip(timed[::2], timed[1::2], strict=True):
        assert a == b[::-1] and len(set(a)) == len(a) == 48 and set(a) == set(timed[0])
    assert panel.settings("A", False) == panel.settings(None, False)
    assert all(panel.settings("C", d) == panel.settings("S", d) for d in (True, False))
    for traced in (True, False):
        assert panel.settings("R", traced) | {"TL_GROUP_PROJECT": "page-recover"} == panel.settings("C", traced)
    assert all("TRACE" not in k for arm in panel.ARMS for k in panel.settings(arm, False))
    assert all(b["arm"] in panel.ARMS for b in panel.jobs(True))
    assert [len(list(panel.jobs(d))) for d in (True, False)] == [8, 96]
    route = Counter(panel.route(ref, j["arm"]) for j in panel.jobs(True)
                    for ref in refs.values() for _ in (0, 1))
    assert route == dict(ordinary=272, rank=360, recover=272, fallback=148, inactive=36)
    return provenance


JENA_RECEIPT = "bc7f3f9b6ff195629d764c3a0a1707561ad42eebdb3c402d21d64d12bb53ca83"


def direct_jena():
    """Reconstruct the request manifest. The adjacent panel separately replays answers."""
    root = arq.JENA
    manifest = root / "original.sha256"
    assert panel.sha(manifest) == JENA_RECEIPT
    pins = read_sums(manifest)
    for name in ("RankReplay.java", "java.out", "java.err", "java.rc",
                 "checked.json", "arq/complete", "arq/status.tsv"):
        assert panel.sha(root / Path(name).name) == pins[name]
    assert panel.sha(root / "arq-classpath.sha256") == arq.JARS
    assert len(read_sums(root / "arq-classpath.sha256")) == 39
    assert pins["RankReplay.java"] == arq.LAUNCHER and pins["source.json"] == arq.SOURCE
    assert pins["inputs/requests.tsv"] == arq.REQUESTS
    assert (root / "java.rc").read_bytes() == b"0\n"
    source = arq.files()
    triples = source["graph.nt"].splitlines()
    assert len(triples) == len(set(triples)) == 73976
    refs = arq.cases()
    assert sum(ref["rows"] for ref in refs.values()) == 14925
    status = pins["arq/status.tsv"]
    complete = f"ARQ 5.4.0\t{arq.GRAPH}\t{arq.REQUESTS}\t68\t{status}\n"
    assert (root / "complete").read_text() == complete
    header, *data = (root / "status.tsv").read_text().splitlines()
    assert header == "name\tstatus\tbytes\tsha256"
    for line, key in zip(data, sorted(refs), strict=True):
        name, state, size, h = line.split("\t")
        assert name == key and state == "ok" and int(size) > 0 and re.fullmatch("[0-9a-f]{64}", h)
    assert panel.load(root / "checked.json") == dict(
        data=panel.DATA_PIN, graph=arq.GRAPH, requests=arq.REQUESTS, matched=68, rows=14925,
        status=status, protocol="Jena ARQ 5.4.0"
    )


def guarded(directory, proof):
    """Optional linkage only. The independent measurement replay regenerates actual answers."""
    assert panel.sha(directory / "WeightedReplay.java") == arq.UPSTREAM
    assert panel.sha(directory / "arq-classpath.sha256") == arq.JARS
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
    assert index["registered_slots"] == {"diagnostic": 8, "timed": 96}
    assert index["gate_calls"] == 1088 and index["common_boot"] is True
    assert index["arq"] == panel.load(arq.JENA / "checked.json")
    assert index["stage_errors"] == {s: [] for s in record["pins"]}
    assert index["stage_exits"] == {s: 0 for s in set(record["pins"]) | {"check"}}


def measurements(directory, record):
    pins = inventory(directory, manifest="RECORD.sha256")
    assert pins["report.json"] == record["pins"]["report"]
    assert pins["provenance.json"] == panel.sha(HISTORY / "provenance.json")
    assert pins["intent.json"] == record["kit"]["intent.json"]
    assert "index.json" in pins and pins["arq/historical.sha256"] == JENA_RECEIPT
    compare(panel.load(directory / "index.json"), record)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, help="local Git clone containing the original base")
    parser.add_argument("--panel", "--measurements", dest="measurements", type=Path, help="cross-check the archived recording")
    parser.add_argument("--guarded", type=Path, help="ordered-groups-05/guarded/source")
    args = parser.parse_args()
    inventory(HERE, exact=True)
    revisions = revision.verify(args.repository)
    record = historical()
    checks.verify(record)
    proof = workload()
    direct_jena()
    if args.guarded:
        guarded(args.guarded, proof)
    if args.measurements:
        measurements(args.measurements, record)
    info = revisions[revision.MEASURED]
    print("Reconstructed recovery patch. Measured tree", info["tree"])
    print(info["count"], "inputs. Measured source", info["source"])
    print("Initial Clippy failed. 784 executor passes, 15 ignored. W3C cast-decimal failed in all five runs.")
    print("Git:", bool(args.repository), "Measurements:", bool(args.measurements), "Guarded:", bool(args.guarded))


if __name__ == "__main__":
    main()
