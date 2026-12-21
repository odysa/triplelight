"""Rescore the four Table 4 logs with the independent mapped-graph receipts."""

import argparse
import gzip
import hashlib
from pathlib import Path
import sys

BENCH = Path(__file__).resolve().parents[2] / "bench"
sys.path.insert(0, str(BENCH / "vldb/wdbench"))

from audit_pack import parse, require, validate
from owned_protocol import anchor_inputs, reference

RESULTS = BENCH / "results"
ANSWERS = "7a6215509cbb3887de9265daed57f51f6e8404694b7792f1efa1f03ee6a5099d"
COHORT = "d8bcc1c5f749b627ed02ef6e69b157e227749c708b0fd0c0a4300f2937f8d7fb"
EXTRAS = {"c2rpqs/464", "c2rpqs/526"}


def receipts(path):
    jena = reference("full")
    hdt = anchor_inputs()[0]["answers"]
    require(jena.keys() & hdt.keys() == {"c2rpqs/234"}
            and jena["c2rpqs/234"] == hdt["c2rpqs/234"], "reference overlap")
    known = jena | hdt
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == ANSWERS, "supplement digest")
    batch = parse(raw)
    controls = batch.keys() & known.keys()
    require(len(controls) == 18 and all(batch[k] == known[k] for k in controls),
            "supplement controls")
    require(EXTRAS <= batch.keys() - controls, "separate targets")
    keys = sorted(batch.keys() - controls - EXTRAS)
    lines = "".join(key + "\n" for key in keys).encode()
    require(hashlib.sha256(lines).hexdigest() == COHORT, "supplement cohort")
    return jena, hdt, {key: batch[key] for key in keys}, {key: batch[key] for key in EXTRAS}


def independent(path):
    return receipts(path)[:3]


def logs():
    for build, revision, policy in (("crjmain", "8627e703", "base"), ("crj1", "83c9f768", "meeting")):
        for mode in ("ids", "http"):
            tag = f"full-{build}-{mode}-{policy}"
            archive = RESULTS / f"crj-corpus/{tag}.json.gz"
            record = parse(gzip.decompress(archive.read_bytes()))
            data = record["evidence"]
            validate(data)
            require(record["tag"] == tag and record["build"]["source"].startswith(revision)
                    and data["suite"] == "full" and list(data["modes"]) == [mode], tag)
            yield tag, data["modes"][mode]["outcomes"]


def rescore(path):
    jena, earlier, supplement = independent(path)
    common = None
    for tag, outcomes in logs():
        typed = {key: v for key, v in outcomes.items() if isinstance(v, list)}
        require(len(outcomes) == 2658 and (common is None or typed == common), tag)
        common = typed
        for source, expected in (
            (jena, (1065, 8201720)),
            (earlier, (9, 22082)),
            (jena | earlier, (1073, 8223793)),
            (supplement, (138, 656254)),
            (jena | earlier | supplement, (1211, 8880047)),
        ):
            keys = typed.keys() & source.keys()
            require((len(keys), sum(typed[k][0] for k in keys)) == expected, (tag, expected))
            require(all(typed[k] == source[k] for k in keys), (tag, "typed bag mismatch"))
        require(len(typed) == 1211 and typed.keys().isdisjoint(EXTRAS), tag)
        print(f"{tag}  1,211 matched  8,880,047 rows  1,447 incomplete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--answers", type=Path, default=RESULTS / "wdbench-hdt-tail/answers.json")
    rescore(parser.parse_args().answers)
