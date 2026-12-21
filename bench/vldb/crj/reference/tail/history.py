"""Bind the public receipt to source code and every retained development run."""

import json

from project import HERE, WD, file_hash, require
from replay import PINS, PUBLIC, audit, receipt


def verify():
    audit()
    source = PUBLIC / "verified.json"
    history = PUBLIC / "development.jsonl"
    require(
        file_hash(source)
        == "d3cffd127279760ff34a503fb30364fce5859d7b588d39ea86209155caa858c3",
        "verified replay changed",
    )
    require(
        file_hash(history)
        == "c6bf7932cc12b0d8c200b1e0e118e05c3c191e56476a006810f6b2bac6fa80cd",
        "development history changed",
    )
    replay = json.loads(source.read_bytes())
    require(replay["answers"] == PINS["answers"], "answer provenance")
    for filename, digest in replay["source"].items():
        require(file_hash(HERE / filename) == digest, "changed solver " + filename)
    for filename, digest in receipt("registration")["sources"].items():
        root = WD / "jena" if filename == "HdtVariant.java" else HERE
        require(file_hash(root / filename) == digest, "changed projection " + filename)
    answers = receipt("answers")
    expected = {
        k: v[0] if isinstance(v, list) else v["rows"] for k, v in answers.items()
    }
    trials = [json.loads(line) for line in history.read_text().splitlines()]
    require(
        [t["attempt"] for t in trials] == [f"{i:02}" for i in range(1, 9)] + ["replay"],
        "missing development run",
    )
    widths = {}
    for trial in trials:
        rows = trial["completed"]
        names = {r[0] for r in rows}
        require(len(names) == len(rows), "repeated case")
        for key, width, count, ms in rows:
            require(
                width == widths.setdefault(key, width)
                and count == expected[key]
                and ms >= 0,
                "changed development result",
            )
        complete = len(names) == trial["scheduled"]
        require(
            complete == (trial["next_case"] is None) == (trial["status"] == "complete"),
            "interruption incorrectly classified",
        )
        if trial["attempt"] in {"06", "08", "replay"}:
            require(
                names == expected.keys()
                and trial["plan_sha256"] == replay["private_plan"],
                "full plan changed",
            )
    print(f"verified {len(trials)} attempts and {len(expected)} reference cases")


if __name__ == "__main__":
    verify()
