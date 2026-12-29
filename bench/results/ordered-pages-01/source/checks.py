"""Localized checks for the retained build failures, output digests and conformance outcomes."""

from collections import Counter
import csv
import json
import re

from revision import HERE, MEASURED, PATCHES, digest


HISTORY = HERE / "history"
CONFIGS = ("base", "mask", "binned", "page-rank")


def rows(name):
    with (HISTORY / name).open(newline="", encoding="utf-8") as f:
        return list(csv.reader(f, delimiter="\t"))


def rust(table):
    header, *data = table
    assert header == ["name", "first_focused", "second_focused", "measured_focused", "measured_exec"]
    assert len(data) == len({r[0] for r in data}) == 796
    cols = list(zip(*data, strict=True))
    assert cols[1] == cols[2]
    for column, count in zip(cols[1:4], (6, 6, 7), strict=True):
        assert Counter(column) == Counter({"ok": count, "": len(data) - count})
    assert Counter(cols[4]) == Counter({"ok": 780, "ignored": 15, "": 1})
    assert all(bool(r[1] or r[3]) == ("rank_page" in r[0]) for r in data)
    assert all(r[4] == "ok" for r in data if r[3])
    assert any(r[0].endswith("rank_page_detects_incorrect_mass_past_the_last_row")
               and not r[1] and r[3] for r in data)


def conformance(table):
    header, *data = table
    assert header == ["suite", "test", "type", *CONFIGS]
    assert len(data) == len({tuple(r[:3]) for r in data}) == 353
    failed = []
    for row in data:
        if row[3:] == ["fail"] * len(CONFIGS):
            failed.append(row[:3])
        else:
            assert row[3:] == ["pass"] * len(CONFIGS)
    assert failed == [["cast", "cast-decimal", "QueryEvaluationTest"]]


def checksum(items):
    return digest("".join(f"{h}  {name}\n" for name, h in items).encode("ascii"))


def checks(table, receipt):
    header, *data = table
    assert header == ["intake", "phase", "check", "exit", "output_sha256"]
    expected = {
        ("1", "tests"): {"focused", "clippy"},
        ("2", "tests"): {"focused", "clippy", "rdf", "deslop"},
        ("3", "tests"): {"focused", "clippy", "rdf", "deslop", "suite"},
        ("3", "quality"): {"build"} | {p + c for p in ("floor-", "w3c-") for c in CONFIGS},
        ("3", "release"): {"release"},
        ("3", "campaign"): {"driver", "plan", "diagnostic", "check", "timed", "report"},
    }
    results = {tuple(row[:3]): row[3:] for row in data}
    assert len(results) == len(data)
    assert set(results) == {(*s, key) for s, names in expected.items() for key in names}
    assert all(re.fullmatch("[a-f0-9]{64}", h) for _, h in results.values())
    assert {s: rc for s, (rc, _) in results.items() if rc != "0"} == {
        ("1", "tests", "clippy"): "101", ("2", "tests", "deslop"): "1",
    }
    for name, pin in receipt["pins"].items():
        assert results["3", "campaign", name][1] == digest((pin + "\n").encode())
    assert results["3", "campaign", "check"][1] == digest(b"Admitted diagnostic calls 432\n")
    assert results["3", "tests", "deslop"][1] == digest(b"deslop: ok (1 known findings left)\n")
    assert results["3", "release", "release"][1] == receipt["plan"]["build.log"]
    for config in CONFIGS:
        assert results["3", "quality", "floor-"+config][1] == digest(
            b"W3C SPARQL 1.1 query suite: 352 pass (floor 352)\n"
        )
    # Regenerate original QA manifests from exit values and commitments to private log bytes.
    pins = json.loads((HISTORY / "other-hashes.json").read_bytes())
    zero = digest(b"0\n")
    for stage, tag in (("tests", "test03"), ("quality", "qa01")):
        keys = sorted(expected["3", stage])
        logs = [(key + ".log", results["3", stage, key][1]) for key in keys]
        exits = [(key + ".rc", zero) for key in keys]
        w3c = [(k + ".json", pins[k + ".json"]) for k in keys if k.startswith("w3c-")]
        items = (exits + logs) if stage == "tests" else (w3c + logs + exits)
        assert checksum(items) == pins[tag + "-SHA256SUMS"]
    binaries = receipt["binary"]
    prebuild = [
        ("target/release/triplelight", binaries["triplelight"]),
        ("target/release/examples/embedded_bench", binaries["embedded_bench"]),
        ("source03.pin", digest((HISTORY / "source03.pin").read_bytes())),
        ("intake03.diff", PATCHES[MEASURED]),
        ("build03.cmd", receipt["command_sha256"]),
        ("release03.log", receipt["plan"]["build.log"]),
        ("release03.rc", zero),
    ]
    assert checksum(prebuild) == pins["prebuild03.sha"]


def verify(receipt):
    checks(rows("checks.tsv"), receipt)
    rust(rows("rust.tsv"))
    conformance(rows("w3c.tsv"))
