"""Verify the public record, or additionally validate named authorized inputs without executing them."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import answers
import capture
import history
import model
import protocol
from answers import HERE, digest, need, parse, pinned

EVIDENCE = "e5f7fb9a7ae7df7f50739005d308b29226d85c667a3788215f9dd3c2fc881114"
PROGRAMS = {"collect.py", "hdt.py", "oracle.cpp", "projection.hpp"}
INVENTORY = {
    "README.md", "answers.py", "answers.sha256", "answers.tsv", "capture.py", "commands.tsv",
    "evidence.json", "history.py", "model.py", "protocol.py", "stock.sha.xz", "tests.py", "verify.py",
} | {"oracle/" + name for name in PROGRAMS}


def integrity():
    index = (HERE / "SHA256SUMS").read_bytes()
    items = history.decode(index)
    need(items.keys() == INVENTORY and index == history.encode(sorted(items.items())), "public inventory")
    for name, h in items.items():
        pinned(HERE / name, h)


def oracle_inputs(data):
    sources = data["sources"]
    need(sources.keys() == PROGRAMS and (data["receipt"], data["plan"], data["graph"], data["typed_commitment"])
         == (answers.ORACLE, answers.PLAN, answers.HDT, answers.TYPED), "oracle registration")
    launcher = history.table(data["launcher"])
    need(digest(history.encode(data["launcher"])) == data["launcher_digest"], "oracle launch kit")
    for name, h in sources.items():
        need(launcher[name] == h, "oracle source registration")
        pinned(HERE / "oracle" / name, h)
    need(data["summary"] == dict(byte_status="unmeasured", claim="independent_oracle_only", controls_passed=3,
         delivery="unmeasured", row_status="within_rows", rows=answers.ROWS["T"], schema="mixed-diagonal-v1",
         variant="derived-55-v1"), "oracle qualification")


def oracle_archive(folder, data):
    files = {name: pinned(folder / name, h) for name, h in data["qualification"].items()}
    need(history.decode(files["BUILD.sha256"])["oracle"] == data["binary"] and
         b"OK 262144 colored graphs" in files["model.out"] and b"Ran 7 tests in " in files["tests.out"] and
         files["tests.out"].endswith(b"OK\n"), "scanner qualification")
    return answers.oracle(folder / "capture", data)


def public():
    integrity()
    meta = parse(pinned(HERE / "evidence.json", EVIDENCE))
    need(meta["observations"] == protocol.OBSERVATIONS, "observation identity")
    answers.public_counts()
    oracle_inputs(meta["oracle"])
    inventories = history.manifests(meta)
    commands = protocol.protocol(meta)
    need(model.exhaustive() == 19494, "small graph check")
    return meta, inventories, commands


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, help="historical baseline archive or baseline checkout")
    parser.add_argument("--bundle", type=Path, help="sealed source and query bundle")
    parser.add_argument("--oracle", type=Path, help="historical scanner run containing capture/")
    parser.add_argument("--bodies", type=Path, help="compare four additional response files in scanner order")
    parser.add_argument("--capture", type=Path, help="historical trial containing OBSERVATIONS")
    parser.add_argument("--acquisition", type=Path, help="public acquisition directory, default sibling if installed")
    args = parser.parse_args()
    meta, inventories, commands = public()
    evidence = ["public manifests and diagnostic counts", "262144 synthetic graphs"]
    acquisition = args.acquisition or HERE.parent / "acquisition"
    if args.acquisition is not None or acquisition.exists():
        protocol.acquisition(acquisition, meta)
        evidence.append("290 public calls")
    if args.history:
        history.history(args.history, inventories[0])
        evidence.append("632 baseline files")
    results = queries = None
    if args.bundle:
        results, queries = history.bundle(args.bundle, meta, inventories)
        evidence.append("four patched files and restricted references")
    if args.oracle:
        references = oracle_archive(args.oracle, meta["oracle"])
        need(results is None or results == references, "scanner and bundle answers")
        results = references
        evidence.append("archived scanner output")
    if args.bodies:
        answers.bodies(args.bodies)
        evidence.append("candidate typed bags only")
    if args.capture:
        capture.capture(args.capture, meta, commands, results, queries)
        evidence.append("162 services, 254 typed matches, 36 memory limits")
    print("Passed " + ", ".join(evidence) + ".")
    if not any((args.bundle, args.oracle, args.bodies, args.capture)):
        print("Restricted answer bodies were not supplied. Counts and commitments only.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never echo raw parser values, restricted paths, command details or answer data.
        raise SystemExit("Verification failed (" + type(exc).__name__ + ").") from None
