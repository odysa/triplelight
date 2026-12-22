"""Separate preflight from measured requests. No relation image is opened here."""

import os
import subprocess

import bridge_grammar as grammar
import bridge_points as points
from bridge_plan import configured, MIXED
import order_policy as prior
from order_receipts import strict
from scale_policy import require


def command(arm, suite, feed, source):
    if arm == "D":
        return configured(
            MIXED,
            suite / "stream",
            "preflight",
            str(source["store"]["rows"]),
            str(source["census"]["spo"]["subjects"]),
            str(prior.MIB),
        )
    if arm == "P":
        return [suite / "points", "plan", *map(str, points.dimensions(source))]
    require(arm == "F", "no planner")
    return [
        suite / "ingest",
        "catalog",
        "guarded",
        "census-plan",
        str(grammar.CAP),
        feed / "spo/stdout",
        feed / "pos/stdout",
    ]


def measure(arm, suite, feed, source, folder):
    argv = command(arm, suite, feed, source)
    with (folder / "plan").open("xb") as out, (folder / "plan.log").open("xb") as log:
        result = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=log,
            env={"PATH": os.environ["PATH"], "LC_ALL": "C", "RAYON_NUM_THREADS": "1"},
            timeout=60,
            check=False,
        )
    require(result.returncode == 0, "failed preflight")
    return read(arm, folder)


def read(arm, folder):
    require(not (folder / "plan.log").read_bytes(), "preflight warnings")
    return strict(folder / "plan") if arm == "D" else grammar.counters(folder / "plan")


def check(arm, source, folder):
    result = read(arm, folder)
    require(result == source["limits"][arm], "preflight changed")
    if arm == "P":
        require(
            result == points.envelope(*points.dimensions(source))
            and result["vector_ceiling"] <= grammar.GRANT,
            "point preflight mismatch",
        )
    elif arm == "D":
        require(
            result["eligible"] is True
            and result["grant"] == prior.GRANT
            and len(result["array_bytes"]) == 3
            and all(
                type(x) is int and 0 < x <= prior.GRANT for x in result["array_bytes"]
            ),
            "array admission",
        )
    else:
        require(
            arm == "F"
            and 0 < result["vector_ceiling"] <= grammar.GRANT
            and result["image_ceiling"] > 0,
            "vector admission",
        )
