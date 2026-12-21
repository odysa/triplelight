"""Frozen physical-order and request-cost controls for POS placement."""
from catalog import catalog
import gap_plan
from plan import ITEMS, SOURCE, TRIPLES

VERSION = "pos-order-v1"
REVISION = "5b40ae905eef961b4dbcee5cfb9d0ba921b8ce25"
GRAPHS = {
    "synthetic": (SOURCE, TRIPLES),
    "sp2": ("bca8c1206c53fee84dda0ffce13ef1f897ef609ef92dc324abd7f628beadfcb6", 1000206),
    "citations": ("1c8a1fb09b45a21a7a976aaa3ee79ed2fdf4d6ccd6af538eae627853556a1645", 352807),
    "ontology": ("b6dc78e275585fb709a7c20f51cc261b8f530da44dfeab771751d6576c29178c", 71496),
    "compact": ("bfdf618c237b6cee359d1b9e321ba0a0a1f054d356fc298ea1c8339f24115ec2", 299694),
}
PANELS = (("synthetic", "v5"), *((name, "v6") for name in GRAPHS))
PRICES = {"light": (100, 256), "heavy": (1000, 64)}
ARMS = ("independent", "immediate", "local-scatter", "local-ordered", "scatter",
        "ordered", "replay", "light-scatter", "light-ordered", "heavy-scatter", "heavy-ordered")
BUILD = dict(workers=1, memory_mib=128, interval_ms=10)
QUERIES = tuple(q for names, _ in gap_plan.PANELS.values() for q in names)
READERS = {"cursor": {}, "direct": gap_plan.kernel("stream", "all", "words")}


def settings(arm):
    if arm == "independent":
        return "off", {}
    if arm == "immediate":
        return "share", {}
    options = {"TL_POS_OUTPUT_TRACE": "1",
               "TL_POS_OUTPUT": "scatter" if arm.endswith("scatter") else "ordered"}
    if arm == "replay":
        options["TL_POS_STAGE_KIB"] = "0"
    family = arm.split("-")[0]
    if family in PRICES:
        weight, call = PRICES[family]
        options.update(TL_POS_WEIGHT=str(weight), TL_POS_CALL_BYTES=str(call))
    return "transpose" if family == "local" else "share", options


def queries():
    _, _, texts, expected = catalog(ITEMS, True, gap_plan.extra)
    return {k: " ".join(texts[k].splitlines()).encode() for k in QUERIES}, expected


def requests():
    for mode in ("ids", "http", "diagnostic"):
        for arm in ARMS:
            for reader in READERS if mode != "diagnostic" else ("direct",):
                yield mode, arm, reader


def cells():
    for cycle in (0, 1):
        for query in QUERIES:
            yield cycle, query
