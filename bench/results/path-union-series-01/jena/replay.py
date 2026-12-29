"""Replay both registered synthetic path studies, including rejected inputs."""

from collections import Counter
import argparse
import gzip
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model import HERE, SUITE, check, digest, file_hash, panel, parse, wire
from triplelight import one, tally
from verify import SOURCES, inputs, review

OLD = "809be03a2ebc011eec915459dfee5d7c3baccaabf84b45292b96a4f55341df2c"
NEW = "8c4ed4d736a561ccb018db105cfb809f9d65c523f829877e7fe5942c2d27f7a9"
PLAN_FILES = {
    "01": "f833038458d9c4f7bd47de0a179d1d8c335631a9b4fd5bd60919eedf17b78550",
    "02": "87143cf2a9c2241fb8af5201786a49636536654413da389deb9ec1f59b937b03",
}
PROFILES = ("small", "expanded", "control", "pressure")
WARNING = "Bad IRI: <urn:u:a> Code: 61/SCHEME_PATTERN_MATCH_FAILED in PATH"


def read_archive(path):
    with gzip.open(path, "rb") as stream:
        raw = stream.read(8 << 20)
    check(len(raw) < 8 << 20, "archive too large")
    obj = parse(raw)
    check(raw == wire(obj), "archive encoding")
    return obj


def unpack(folder, files):
    """Restore only these literal receipt paths. Never execute archived bytes."""
    check(set(files) >= {"context.json", "java.stderr", "ledger.tsv"}, "missing files")
    folder.mkdir()
    (folder/"bodies").mkdir()
    for name, text in files.items():
        check(name in ("context.json", "java.stderr", "ledger.tsv")
              or re.fullmatch(r"bodies/[a-z0-9_]+\.srj", name), "unknown archive member")
        with (folder/name).open("xb") as out:
            out.write(text.encode("utf-8"))


def restore(folder):
    """Regenerate the first adapter from local reviewed code and check exact pins."""
    check(SUITE == NEW, "use corrected kit to restore the original")
    folder.mkdir()
    for name in (*SOURCES, "triplelight.py", "replay.py"):
        data = (HERE/name).read_bytes()
        if name in ("suite.py", "model.py"):
            data = data.replace(NEW.encode(), OLD.encode())
            for namespace in (b"https://example.org/union/", b"https://example[.]org/union/"):
                data = data.replace(namespace, b"urn:u:")
        with (folder/name).open("xb") as out:
            out.write(data)
    check(file_hash(folder/"suite.py") == OLD and file_hash(folder/"model.py") ==
          "98156fa33cb2997d8a8a030d3a5b7b224d29d5b04d44dad4d5acae1b40c3e0c3", "original pins")


def startup(folder):
    """The first Java abort predates the typed abort ledger."""
    blob = read_archive(folder/"startup.json.gz")
    files = blob["files"]
    check(blob["wrapper"] == blob["exit"] == 1 and blob["issue"] == "IndexError: list index out of range",
          "startup failure changed")
    check(set(files) == {"context.json", "java.stderr", "ledger.tsv"}
          and files["ledger.tsv"] == "engine\t5.4.0\t21\t1\ttrue\n"
          and WARNING in files["java.stderr"], "first RIOT refusal")
    context = parse(files["context.json"].encode())
    plan = inputs(0)[0]
    del plan["mode"]
    check(context["inputs"] == plan and context["exit"] == 1 and context["verified_after"] is True,
          "first launch provenance")
    check(context["receipts"] == {k: digest(v.encode()) for k, v in files.items() if k != "context.json"}
          and context["sources"] == {k: digest(v.encode()) for k, v in blob["sources"].items()},
          "first launch commitments")


def jena_case(folder, name, config, mode, blocked=False):
    blob = read_archive(folder/(name+".json.gz"))
    check(set(blob) == {"report", "rc", "files"} and blob["rc"] == int(blocked), "wrapper status")
    with TemporaryDirectory() as tmp:
        target = Path(tmp)/"receipts"
        unpack(target, blob["files"])
        report = review(target, config["pressure"], config["scale"], mode)
    check(digest(wire(report)) == blob["report"] and report["summary"]["same_jdk"], "Jena report drift")
    overview = report["summary"]
    if blocked:
        check(overview["statuses"] == {"blocked": overview["queries"]}
              and WARNING in blob["files"]["java.stderr"], "different graph refusal")
    else:
        check(overview["semantic"] == overview["queries"], "Jena disagreement")
        for row in report["results"]:
            if row["case"] == "blank_join":
                check(row["blank"] == [1, 1, 2] and row["rows"] == 5, "blank multiplicity")
    return report


def study(folder):
    original = SUITE == OLD
    study_id = "01" if original else "02"
    check(file_hash(folder/"plans.json") == PLAN_FILES[study_id], "registration commitments")
    profiles = one(folder/"plans.json")["profiles"]
    references, generated, refusals = {}, {}, {}
    if original:
        startup(folder)
        for name in ("small", "expanded", "pressure"):
            reject = jena_case(folder, name+"-strict", profiles[name]["conf"], "strict", True)
            refusals[name] = reject["summary"]["queries"]
    mode = "legacy" if original else "strict"
    repeat = "small-legacy2" if original else "small-02"
    second = jena_case(folder, repeat, profiles["small"]["conf"], mode)
    native, totals = {}, Counter()
    if not original:
        other = folder.parent/"01"/"plans.json"
        check(file_hash(other) == PLAN_FILES["01"], "first plans")
        previous = one(other)["profiles"]
    for name in PROFILES:
        current = profiles[name]
        config = current["conf"]
        key = current["reference"]
        if key not in references:
            references[key] = jena_case(folder, key, config, mode)
        q = (config["pressure"], config["scale"])
        if q not in generated:
            generated[q] = panel(*q)
        if not original:
            # The substitutions include query bytes, expected bindings and graph terms.
            graph, cases = generated[q][:2]
            for part, content in (("graph", graph), ("cases", wire(cases))):
                check(b"urn:u:" not in content and
                      digest(content.replace(b"https://example.org/union/", b"urn:u:")) == previous[name][part],
                      "non-bijective namespace change")
            check(current["conf"] == previous[name]["conf"], "config drift")
        tape = read_archive(folder/(name+".answers.json.gz"))
        check(all(wire(tape[x]) == wire(current[x]) for x in ("conf", "cases", "graph")), "profile")
        result = tally(tape, current["pin"], references[key], generated[q])
        check(result["answer_gate"] and result["strict_answer_gate"] is not original, "answer-only gate")
        check(result["all_correct"] is (name != "pressure"), "wrong profile failures")
        native[name] = result
        totals.update(result["summary"])
    check(wire(native) == (folder/"native.json").read_bytes(), "TripleLight report drift")
    check((totals["assigned"], totals["match"], totals["jena_direct"], totals["slice_legal"],
           totals["pressure_refusal"]) == (4944, 4926, 4862, 64, 18), "unexpected native outcomes")
    first = references[profiles["small"]["reference"]]
    changed = [r["case"] for r, t in zip(first["results"], second["results"], strict=True)
               if r["order_sha256"] != t["order_sha256"]]
    chosen = {r["case"]: r["observed_slice"] for r in first["results"] if r["observed_slice"] is not None}
    return dict(registration=study_id, strict_blocked=refusals, jena_mode=mode,
                jena={k: r["summary"] for k, r in references.items()}, repeat_changed=changed,
                repeat_case_count=len(second["results"]), slices=chosen, native=totals)


def both():
    check(SUITE == NEW, "run this command in the corrected kit")
    root = HERE/"evidence"
    with TemporaryDirectory() as tmp:
        previous = Path(tmp)/"original"
        restore(previous)
        raw = subprocess.check_output([sys.executable, "-IBS", "-Werror", str(previous/"replay.py"),
                                       "--historical", str(root/"01")])
        original = parse(raw)
    return [original, study(root/"02")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--restore-original", type=Path, metavar="NEW_DIRECTORY")
    action.add_argument("--extract", nargs=2, type=Path, metavar=("ARCHIVE", "NEW_DIRECTORY"))
    action.add_argument("--historical", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.restore_original:
        restore(args.restore_original)
    elif args.extract:
        filename, out = args.extract
        unpack(out, read_archive(filename)["files"])
    elif args.historical:
        check(SUITE == OLD, "original kit required")
        sys.stdout.buffer.write(wire(study(args.historical)))
    else:
        sys.stdout.buffer.write(wire(both()))


if __name__ == "__main__":
    main()
