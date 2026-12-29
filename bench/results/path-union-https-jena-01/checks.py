"""Adversarial checks against a known timeout, invalid answers and mistaken double credit."""

from contextlib import contextmanager

from audit import score
from controls import require, validate


@contextmanager
def reject(reason):
    try:
        yield
    except ValueError:
        return
    raise ValueError("accepted " + reason)


def check(c, later):
    old = c.old["stress01"]
    sample = c.book["stress"]["cap65535"]
    expected = sample["expected"]
    require(score(c.ref, sample, expected, None) == "model_only", "old timeout still incomplete")
    with reject("shared but wrong singleton"):
        score(c.ref, sample, expected, c.book["stress"]["star64"]["expected"][:1])
    prior = c.book["stress"]["wide64"]
    require(score(c.ref, prior, prior["expected"], prior["jena"]) == "reconfirmed", "double credit")
    swapped = c.book["ordinary"]["slice_swapped"]
    require(score(c.ref, swapped, swapped["expected"], None) == "legal_slice", "legal subset")
    with reject("duplicate slice member"):
        score(c.ref, swapped, swapped["expected"][:1] * 2, None)
    blank = c.book["ordinary"]["blank_join"]
    with reject("collapsed blank identity"):
        score(c.ref, blank, ["_:one" if x.startswith("_:") else x for x in blank["expected"]], None)
    with reject("partial JSON"):
        c.ref.terms("stress", old["payload"]["bodies/cap65535.srj"].encode())
    plan = c.profiles["stress"]["direct"]
    for packet in (old, later):
        damaged = packet["payload"].copy()
        damaged["bodies/star64.srj"] = damaged["bodies/wide64.srj"]
        with reject("wrong body"):
            validate(c.ref, packet | {"payload": damaged}, plan, c.book["stress"])
        changed = packet["payload"].copy()
        changed["ledger.tsv"] = changed["ledger.tsv"].replace("query\tcap65535", "query\tcap65536")
        with reject("substituted query"):
            validate(c.ref, packet | {"payload": changed}, plan, c.book["stress"])
