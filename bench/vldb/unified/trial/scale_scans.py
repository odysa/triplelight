"""Additional scan-only trials over the unchanged images from the 100M builds."""

from collections import Counter
from pathlib import Path
from random import Random
from types import SimpleNamespace

import matrix
from resources import identity, run
import scale_policy as policy
from scale_policy import read, require
from scale_audit import summarize

SECONDS = 180
TRUTH_LIMIT = 1200


def ranks():
    return Random(policy.SEED).choices(range(policy.SAMPLE), k=policy.DRAWS)


def requests(truth, witness, reverse):
    """Fill the exact complement of the sparse packet. Retain repeated anchors."""
    require(
        truth["schema"] == "complete-scans-v1"
        and truth["sample"] == witness["sample"]
        and truth["ranks"] == ranks()
        and truth["rows"] == policy.SAMPLE
        and len(truth["complete"]) == 6
        and all(t["rows"] == policy.SAMPLE for t in truth["complete"])
        and truth["complete"][0]["sha256"] == witness["input_sha256"],
        "scan source mismatch",
    )
    jobs = []
    require(len(truth["bound"]) == 3, "missing field")
    for field, answers in enumerate(truth["bound"]):
        for row, a in zip(witness["sample"], answers, strict=True):
            key = [None] * 3
            key[field] = row[field]
            jobs.append((dict(scan=key), f"mask-{1 << field}", a))
    for k, a in enumerate(truth["complete"]):
        jobs.append((dict(range=[k, [], 0, None]), f"full-{k}", a))
    jobs.append((dict(scan=[None] * 3), "mask-0", truth["complete"][5]))
    if reverse:
        jobs.reverse()
    queries = [q for q, _, _ in jobs]
    answers = [
        dict(slot=i, op=next(iter(q)), cohort=label, **a)
        for i, (q, label, a) in enumerate(jobs)
    ]
    require(len(jobs) == 3 * policy.DRAWS + 7, "scan count")
    return queries, answers


def prepare(root: Path, rows: Path, reference: Path):
    path = root / "scans"
    path.mkdir()
    host = read(root / "host.json")
    require(identity(reference) == host["reference"], "wrong scan oracle")
    witness = read(root / "packet" / "manifest.json")
    matrix.save(path / "ranks.json", ranks())
    result = run(
        path,
        [reference, rows, path / "ranks.json"],
        {},
        TRUTH_LIMIT,
    )
    matrix.save(path / "resources.json", result)
    require(result["status"] == "ok", "reference sort failed")
    truth = read(path / "stdout")
    require(identity(reference) == host["reference"], "changed scan oracle")
    for i in range(policy.STARTS):
        folder = path / str(i)
        folder.mkdir()
        queries, expected = requests(truth, witness, i % 2 == 1)
        matrix.save(folder / "queries.json", queries)
        matrix.save(folder / "expected.json", expected)
    matrix.save(path / "plan.json", bind(root))


def bind(root):
    path = root / "scans"
    witness = read(root / "packet" / "manifest.json")
    host = read(root / "host.json")
    truth = read(path / "stdout")
    require(read(path / "ranks.json") == ranks(), "sampling drift")
    meta = read(path / "resources.json")
    require(meta["status"] == "ok" and meta["exit_code"] == 0, "oracle error")
    packets = []
    for i in range(policy.STARTS):
        folder = path / str(i)
        queries, gold, files = matrix.packet(folder, None)
        require(
            (read(queries), gold) == requests(truth, witness, i % 2 == 1),
            "altered scan packet",
        )
        packets.append(files)
    return dict(
        schema="scale-scans-v1",
        seconds=SECONDS,
        oracle_seconds=TRUTH_LIMIT,
        reference=host["reference"],
        truth=identity(path / "stdout"),
        timing=identity(path / "resources.json"),
        packets=packets,
    )


def after(args, folder, stage, build):
    """Run only after the narrow phases and only on their exact built image."""
    if build["status"] != "ok":
        return False
    loc = args.packet.parent / "scans"
    packet, gold, _ = matrix.packet(loc / str(stage), None)
    local = SimpleNamespace(**{**vars(args), "timeout": SECONDS})
    image = folder / "image"
    arm = read(folder / "receipt.json")["arm"]
    target = folder / "scans"
    good = matrix.trial(local, arm, target, packet, gold, None, reuse=(image, build))
    require(identity(image) == build["image"], "scan changed its input")
    proof = summarize(target, arm, policy.design(), gold, prepared=build)
    require((proof["status"] == "ok") == good, "scan classification drift")
    return good


def replay(root, standard):
    path = root / "scans"
    require(bind(root) == read(path / "plan.json"), "broad protocol drift")
    require(
        read(root / "binding.json")["scans"] == identity(path / "plan.json"),
        "unbound scan evidence",
    )
    attempts = {}
    for key, narrow in standard["attempts"].items():
        arm = narrow["arm"]
        folder = root / "runs" / key / "scans"
        stage = int(key[:2])
        _, gold, _ = matrix.packet(path / str(stage), None)
        try:
            require(
                not (folder.parent / "scans-error.json").exists(),
                "online scan audit failed",
            )
            if not narrow.get("phases") or narrow["phases"][0]["status"] != "ok":
                require(not folder.exists(), "unverified image for scans")
                attempts[key] = dict(arm=arm, status="unstarted")
                continue
            attempts[key] = summarize(
                folder, arm, policy.design(), gold, prepared=narrow["phases"][0]
            )
        except (
            KeyError,
            ValueError,
            IndexError,
            TypeError,
            OSError,
            ArithmeticError,
        ) as error:
            attempts[key] = dict(
                arm=arm,
                status="invalid",
                error=type(error).__name__
                + ": "
                + str(error).replace(str(folder), key),
            )
    return dict(
        binding=identity(path / "plan.json"),
        attempts=attempts,
        starts=Counter(record["status"] for record in attempts.values()),
        planned_time_queries=(3 * policy.DRAWS + 7)
        * len(attempts)
        * len(policy.PASSES),
        verified_time_queries=sum(
            ph["timings"]["count"]
            for v in attempts.values()
            for ph in v.get("phases", ())
            if ph["action"] == "time" and ph["status"] == "ok"
        ),
    )
