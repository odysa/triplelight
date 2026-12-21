"""Replay archived ordered streams without trusting the live driver's verdict."""

from hashlib import sha256
import json
import lzma
from pathlib import Path

from .capture import BASICS

HERE = Path(__file__).resolve()
PACKETS = HERE.parents[2] / "panels/yago"
ARCHIVE = HERE.parents[4] / "results/unified-yago"
PINS = {
    "compact": "ab7f65de72ea4d7bad3e6082701150ca3c8e46ee7c6f4fca57f7e3bdc95a8540",
    "expanded": "bc7fc602af5699d05bc331d5c07f0ec0ce29573cd185738acc0040f0af7c530e",
}
PILOT = "727b73c7eb358718180febf3e1fc8f7bc438dc1c2a0b7d22470227192a33c95b"
RELEASE = "bc453df98faff7d1bb6bd382319327dbe6af00edeee54898af2a5c9645ebc718"
REVISION = "d4b8841fb4c8267d4cfd4550e5da0cd4aed5dbd9"
ARMS = (
    *BASICS,
    "D-fused",
    "D-priced",
    "D-pair",
    "D-word",
    "D-rows",
    "E-anchors",
    "E-anchors-fold",
    "E-pruned",
    "F-flat",
    "F-runs",
    "F-runs-forward",
    "F-runs-reverse",
    "F-vertical",
    "F-horizontal",
    "F-minimum",
)
ENGINES = dict(
    zip(
        BASICS,
        (
            "A-production",
            "A-production",
            "B-independent",
            "C-shared",
            "succinct",
            "adaptive",
            "radical",
            "one",
            "cyclic",
            "six",
        ),
        strict=True,
    )
)


def require(condition, why):
    if not condition:
        raise ValueError(why)


def open_run(graph):
    src = (ARCHIVE / f"{graph}.json.xz").read_bytes()
    require(sha256(src).hexdigest() == PINS[graph], "archived file")
    record = json.loads(lzma.decompress(src))
    require(
        record["schema"] == "unified-yago-1" and record["graph"] == graph, "profile"
    )
    require(
        record["revision"] == REVISION
        and record["binary"]["sha256"] == RELEASE
        and record["pilot"]["binary"]["sha256"] == PILOT,
        "binary pin",
    )
    return record


def options(arm):
    ranks = ("D-fused", "D-priced", "D-pair", "D-word", "D-rows")
    if arm not in ranks:
        return {}
    changes = [
        {"BUILD": "fused"},
        {"LEAVES": "256", "SLICES": "priced"},
        {"SEEK": "pair"},
        {"INTERSECT": "word"},
        {"CERTIFICATES": "rows"},
    ]
    return {
        "TL_SUCCINCT_" + key: value
        for block in changes[: ranks.index(arm) + 1]
        for key, value in block.items()
    }


def size(arm, header):
    value = header["size"]
    require(header["engine"] == ENGINES[arm.split("-")[0]], "physical reader")
    parts = [value[k] for k in ("payload", "navigation", "framing", "replicas")]
    require(
        all(type(n) is int and n >= 0 for n in parts) and sum(parts) == value["total"],
        "byte partition",
    )
    return value


def build(arm, log, image, count):
    header = json.loads(log)
    require(
        header["format"] == "unified-build-v1" and header["input_rows"] == count,
        "input",
    )
    require(
        size(arm, header)["total"] == image["bytes"]
        and len(bytes.fromhex(image["sha256"])) == 32,
        "image charge",
    )
    return header


def stream(arm, log, gold, proof, expected_size):
    header, *rows = map(json.loads, log.splitlines())
    require(
        header["format"] == "unified-query-v1"
        and header["native"] == (arm == "native")
        and header["proof"] is proof
        and header["queries"] == len(gold) == len(rows),
        "query header",
    )
    require(size(arm, header) == expected_size, "reopened size")
    for slot, (ref, row) in enumerate(zip(gold, rows, strict=True)):
        require(
            ref["slot"] == row["slot"] == slot
            and type(row["ns"]) is int
            and row["ns"] >= 0,
            "order",
        )
        require(
            all(row[k] == ref[k] for k in ["rows", "scalar", "fold"]),
            f"{arm} result {slot}",
        )
        require(
            row["sha256"] == (ref["sha256"] if proof else None), f"{arm} digest {slot}"
        )
        require(row["metered"] == (row["read_bytes"] is not None), "logical reads")
    return header, rows


def full_sizes(base):
    require(
        base["native_bytes"]
        == base["index_bytes"] + base["dictionary_bytes"] + base["manifest_bytes"],
        "native total",
    )
    require(base["image_bytes"] == base["index_bytes"] + 96, "adapter envelope")
    return dict(
        total=base["image_bytes"],
        payload=base["payload_bytes"],
        replicas=base["replica_bytes"],
        framing=base["framing_bytes"] + 96,
        navigation=base["navigation_bytes"],
    )


def pilot_runs(record, base, positive):
    pilot = record["pilot"]
    mixed = json.loads(pilot["expected"])
    require(
        len(mixed) == 755
        and mixed[0]["sha256"] == base["dump_sha256"]
        and mixed[0]["rows"] == base["rows"],
        "SPO",
    )
    require(
        [list(q) for q in json.loads(pilot["queries"])] == [[a["op"]] for a in mixed],
        "mixed requests",
    )
    require(set(pilot["runs"]) == set(BASICS), "pilot arms")
    for arm, run in pilot["runs"].items():
        if arm == "native":
            charge = full_sizes(base)
        else:
            charge = build(arm, run["build"], run["image"], base["rows"])["size"]
        stream(arm, run["mixed"], mixed, True, charge)
        stream(arm, run["positive"], positive, True, charge)
    return mixed


def process(arm, run, gold, base):
    receipt = json.loads(run["receipt"])
    require(
        receipt["arm"] == arm
        and receipt["settings"] == options(arm)
        and receipt["requests"] == len(gold)
        and "error" not in receipt,
        "recipe",
    )
    info = receipt["phases"]
    actions = ["proof", "time"] if arm == "native" else ["build", "proof", "time"]
    require(
        [x["action"] for x in info] == actions and len(info) == len(run["phases"]),
        "incomplete process",
    )
    sizes = full_sizes(base) if arm == "native" else None
    for phase, log in zip(info, run["phases"], strict=True):
        require(
            phase["cache"] == {"state": "unknown"}
            and phase["status"] == "ok"
            and phase["exit_code"] == 0
            and phase["wall_ns"] > 0
            and phase["max_rss_bytes"] > 0,
            "process outcome",
        )
        if phase["action"] == "build":
            require(
                phase["image"] == run["image"] and phase["temporary_samples"] >= 1,
                "build image",
            )
            header = build(arm, log["stdout"], run["image"], base["rows"])
            sizes = header["size"]
        else:
            header, rows = stream(
                arm, log["stdout"], gold, phase["action"] == "proof", sizes
            )
        require(header == phase["header"], "repeated header")
    return dict(receipt=receipt, timed=rows)


def audit(graph):
    record = open_run(graph)
    manifest = json.loads((PACKETS / graph / "manifest.json").read_bytes())
    for name in ("queries.json", "expected.json"):
        require(
            sha256((PACKETS / graph / name).read_bytes()).hexdigest()
            == manifest["files"][name],
            "packet file",
        )
    positive = json.loads((PACKETS / graph / "expected.json").read_bytes())
    requests = json.loads((PACKETS / graph / "queries.json").read_bytes())
    require(
        len(positive) == 106
        and [list(q) for q in requests] == [[a["op"]] for a in positive],
        "positive requests",
    )
    matrix = record["matrix"]
    design = json.loads(matrix["design"])
    base = design["native"]
    require(
        design["order"] == [list(ARMS), list(reversed(ARMS))]
        and design["schema"] == "relation-matrix-v1",
        "planned starts",
    )
    require(
        design["packet"] == manifest["files"] and design["binary"] == record["binary"],
        "experiment identity",
    )
    require(
        manifest["input_sha256"] == design["dump"]["sha256"] == base["dump_sha256"]
        and design["dump"]["bytes"] == base["dump_bytes"] == 24 * base["rows"],
        "experiment graph",
    )
    mixed = pilot_runs(record, base, positive)
    runs = matrix["runs"]
    require(
        set(runs) == {f"{i:02}-{arm}" for i in (0, 1) for arm in ARMS}, "start census"
    )
    observations = {}
    for arm in ARMS:
        two = [runs[f"{i:02}-{arm}"] for i in (0, 1)]
        require(two[0]["image"] == two[1]["image"], "repeated image")
        if arm in BASICS[1:]:
            require(
                two[0]["image"] == record["pilot"]["runs"][arm]["image"],
                "pilot image drift",
            )
        observations[arm] = [process(arm, run, positive, base) for run in two]
    return base, mixed, positive, observations
