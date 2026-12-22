"""Locked follow-up on one lexical-correction release and a post hoc warm cohort."""

from audit_pack import ordered, parse, require
from prepare import digest

LABEL = "lex1"
REVISION = "e45735c2af306f3d0c4e53b6ac4f90d841f024e5"
SETTINGS = "dd5886fd875c3d61ceff736149f11316a2850f0e37d681be78bf8800e46061d6"
SOURCE = "feb02f71e9b32e32d185fea17add50d1f903e85a92c768a53ad7df8051d7ee5a"
SUPPLEMENT = "7a6215509cbb3887de9265daed57f51f6e8404694b7792f1efa1f03ee6a5099d"
HASHES = "cad6d8ddb3666d85a951b55a20b5e939b47331c0ceeb58145a11e64e901f1675"
SUITE = "lex24"
KEYS = (
    "c2rpqs/320", "c2rpqs/234", "c2rpqs/273", "c2rpqs/476", "multiple_bgps/656", "c2rpqs/222",
    "c2rpqs/129", "c2rpqs/133", "c2rpqs/125", "c2rpqs/126", "paths/201", "multiple_bgps/357",
    "c2rpqs/6", "paths/277", "c2rpqs/143", "paths/213", "c2rpqs/124", "c2rpqs/132",
    "multiple_bgps/347", "c2rpqs/127", "c2rpqs/142", "c2rpqs/152", "c2rpqs/123", "paths/241",
)


def selection(raw):
    """Regenerate independently from the prior whole-corpus paired report."""
    require(digest(raw) == SOURCE, "wrong earlier paired report")
    receipt = parse(raw)
    chosen = set(receipt["historical"]["active"])
    require(len(chosen) == 10, "changed earlier activations")
    for surface in ("http", "ids"):
        score = receipt["paired"][surface]["matched"]["all"]
        chosen.update(score["gained"])
        losses = score["largest_losses_ns"]
        ranked = sorted(losses, key=lambda k: (-losses[k], k))
        require(losses[ranked[4]] > 0, "expected five regressions")
        chosen.update(ranked[:5])
    actual = tuple(c.key for c in ordered("full") if c.key in chosen)
    require(actual == KEYS and chosen == set(KEYS), "changed warm assignment")
    return actual


def supplement(results, known):
    """Pin the mapped graph control overlap. Keep normalized blank-node evidence separate."""
    raw = (results / "wdbench-hdt-tail/answers.json").read_bytes()
    require(digest(raw) == SUPPLEMENT, "changed HDT supplement")
    extra = parse(raw)
    shared = extra.keys() & known.keys()
    require(len(shared) == 18 and all(known[k] == extra[k] for k in shared), "HDT supplement controls")
    target = extra.keys() - shared - {"c2rpqs/526"}
    require(len(target) == 139 and "c2rpqs/464" in target, "changed ordinary supplements")
    return {k: extra[k] for k in target}


def repeat_eligibility(rows):
    """Require independent agreement before attributing a second request to a warm worker."""
    rejected, io = {}, {}
    for primer, repeat in zip(rows[::2], rows[1::2], strict=True):
        key = repeat["case"]
        require(primer["case"] == key and primer["index"] == repeat["index"]
                and (primer["repeat"], repeat["repeat"]) == (0, 1), "reordered repeat")
        reason = None
        if primer["start"] != repeat["start"]:
            reason = "restart"
        elif (primer["reference"], repeat["reference"]) != ("match", "match"):
            reason = "missing_match"
        elif primer["typed"] != repeat["typed"]:
            reason = "bag_drift"
        if reason:
            rejected.setdefault(key, []).append([repeat["index"], reason])
        metrics = repeat["cgroup"]
        if metrics["read_bytes_delta"] != 0 or metrics["pgmajfault_delta"] != 0:
            io.setdefault(key, []).append(repeat["index"])
    return dict(disqualified=rejected, reads_or_unknown=io)
