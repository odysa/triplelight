"""Offline evidence check. Only read synthetic commitments and relative measurements."""
import argparse
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
TOOLS = HERE / "acquire"
sys.path[:0] = [str(HERE), str(TOOLS)]
import crossover_pso as fixture
import geometry
import pso_merge
import tables

RECEIPT = "e3f27f2c65aabd34dbf28b5ab90c157884e33b99285936d15857fadf0b8e1d87"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return sha256(raw).hexdigest()


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
            + "\n").encode("ascii")


def committed(path, digest):
    raw = path.read_bytes()
    require(not path.is_symlink() and sha(raw) == digest, "checksum mismatch in " + path.name)
    return raw


def parse(raw):
    record = json.loads(raw, object_pairs_hook=fixture.unique_object)
    require(canonical(record) == raw, "noncanonical record")
    return record


def sources(receipt):
    reg = json.loads(committed(TOOLS / "registration.json", receipt["registration"]))
    committed(TOOLS / "study.py", receipt["controller"])
    for name, digest in reg["inputs"].items():
        committed(TOOLS / name, digest)
    return (reg, json.loads((TOOLS / "schedule.json").read_bytes()),
            json.loads((TOOLS / "expected-inputs.json").read_bytes()))


def answers(expected):
    """Rebuild both the complete ordered native body and the canonical bag per phase."""
    predictions = {}
    for phase in fixture.PHASES:
        q = fixture.query(phase).encode("ascii")
        require(expected["files"][f"q{phase}.rq"] == {"bytes": len(q), "sha256": sha(q)},
                "query differs from registration")
        stream = StringIO()
        fixture.emit_expected(fixture.LAYOUTS[0], phase, stream)
        body = stream.getvalue().removesuffix("\n").encode("ascii")
        bag = sha(fixture.expected_bytes(fixture.LAYOUTS[0], phase))
        predictions[phase] = (sha(q), sha(q.removesuffix(b"\n")), sha(body), len(body), bag)
    reference = [dict(layout=d, phase=h, rows=40_960, bag_sha256=predictions[h][-1])
                 for d, h in product(fixture.LAYOUTS, fixture.PHASES)]
    require(canonical(reference) == canonical(expected["answers"]), "answer manifest mismatch")
    return predictions


def check_proof(proof, assignment, slot, expected):
    phase = assignment["phases"][slot % 4]
    _, _, digest, _, bag = expected[phase]
    want = dict(layout=assignment["layout"], phase=phase, slot=slot,
                rows=40_960, sha256=digest, bag_sha256=bag)
    require(canonical(proof) == canonical(want), "body or bag differs from generated answer")


def qualification(gate, reg, plan, expected):
    fields = {"sessions", "explain", "references", "services", "snapshots"}
    require(gate.keys() == fields and gate["services"] == reg["frozen"]["services"],
            "unexpected gate fields or binary identities")
    parts = {"MANIFEST", "dictionary.unified", "spo", "sop", "pso", "pos", "osp", "ops"}
    snapshots = gate["snapshots"]
    require(set(snapshots) == set(fixture.LAYOUTS) and
            all(row.keys() == parts for row in snapshots.values()), "missing snapshot component")
    for part in parts:
        hashes = {row[part] for row in snapshots.values()}
        require(len(hashes) == (1 if part == "dictionary.unified" else 6) and
                all(re.fullmatch("[0-9a-f]{64}", h) for h in hashes), "snapshot hash mismatch")
    refs = {}
    for row, (layout, phase) in zip(gate["references"],
                                    product(fixture.LAYOUTS, fixture.PHASES), strict=True):
        digest = row["sha256"]
        require(re.fullmatch("[0-9a-f]{64}", digest) and refs.setdefault(phase, digest) == digest
                and canonical(row) == canonical(dict(layout=layout, phase=phase, sha256=digest)),
                "ARQ reference commitment mismatch")
    require(len(set(refs.values())) == 4, "aliased reference phases")
    for assignment, row in zip(plan[:36], gate["sessions"], strict=True):
        require(row.keys() == {"ok", "id", "status", "proofs"} and row["status"] == "ok"
                and row["ok"] is True and row["id"] == "gate-" + assignment["id"]
                and len(row["proofs"]) == 4, "qualification worker mismatch")
        for slot, proof in enumerate(row["proofs"]):
            check_proof(proof, assignment, slot, expected)
    cases = product(fixture.LAYOUTS, reg["binaries"], fixture.PHASES)
    for row, (layout, arm, phase) in zip(gate["explain"], cases, strict=True):
        lines = []
        if arm == "fence":
            marker = geometry.marker(layout, phase)
            require(marker == reg["expected_markers"][layout.split("_")[1]], "geometry mismatch")
            lines.append("physical merge-sip request=fence outcome=" + marker)
        want = dict(id=f"{layout}-{arm}-{phase}", exit=0, ok=True, merge_count=1, got=lines)
        require(canonical(row) == canonical(want), "explanation mismatch")


def observations(rows, plan, expected):
    """Replace validated predicates by fixed public sentinels for the original merger."""
    result = []
    for entry, assignment in zip(rows, plan, strict=True):
        require(entry.keys() == {"id", "report", "proofs"} and entry["id"] == assignment["id"],
                "timed assignment mismatch")
        report = dict(entry["report"])
        require(report.pop("process_ok") is True and "pid" not in report and "platform" not in report,
                "process identity mismatch")
        report.update(pid=1, platform="darwin")
        calls = []
        for slot, record, proof in zip(range(8), report["calls"], entry["proofs"], strict=True):
            call = dict(record)
            require(call.pop("slot_file_ok") is True and "file" not in call, "wrong result slot")
            call["file"] = f"{slot:03d}.srj"
            check_proof(proof, assignment, slot, expected)
            checks = ("input_sha256", "query_sha256", "sha256", "bytes")
            require(tuple(call[k] for k in checks) == expected[proof["phase"]][:4],
                    "wire query or body mismatch")
            calls.append(call)
        report["calls"] = calls
        result.append(dict(id=entry["id"], report=report, proofs=entry["proofs"]))
    return result


def stable(x):
    # Avoid libm last-bit differences in the portable commitment of the full grade.
    if type(x) is float:
        return format(x, ".9g")
    if type(x) is list:
        return [stable(v) for v in x]
    if type(x) is dict:
        return {k: stable(v) for k, v in x.items()}
    return x


def run():
    receipt = parse(committed(HERE / "receipt.json", RECEIPT))
    reg, plan, oracle = sources(receipt)
    predicted = answers(oracle)
    qualification(parse(committed(HERE / "qualification.json", receipt["qualification"])),
                  reg, plan, predicted)
    raw = committed(HERE / "timed.jsonl", receipt["timed"])
    rows = [parse(line) for line in raw.splitlines(keepends=True)]
    grade = pso_merge.merge(plan, observations(rows, plan, predicted), oracle)
    require(grade["gate"]["passed"], "registered gate rejected measurements")
    evidence = {k: grade[k] for k in ("gate", "schema", "analysis")}
    require(sha(canonical(stable(evidence))) == receipt["report"], "grade commitment mismatch")
    return grade


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="new directory for full report and tables")
    args = parser.parse_args()
    grade = run()
    files = tables.render(grade["analysis"])
    for name, content in files.items():
        require(content == (HERE / name).read_bytes(), "table mismatch in " + name)
    if args.output:
        args.output.mkdir()
        for name, content in {**files, "report.json": canonical(grade)}.items():
            (args.output / name).write_bytes(content)
    print("Verified 144 qualification calls, 72 EXPLAIN records, 216 workers, 1,728 responses, "
          "72 API comparisons, 36 lifetime comparisons and 20 placement contrasts.")


if __name__ == "__main__":
    main()
