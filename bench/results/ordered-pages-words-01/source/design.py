"""Registered arm order, dense request permutations and trace expectations."""

import os
import re
from typing import NamedTuple

from pages import FORMS, PANELS, require

MODES = "ACWDS"
APIS = ("ids", "http")
SELECTORS = {"C": "page-clip", "W": "page-wire", "D": "page-word", "S": "page-clip"}
# Fixed premeasurement permutation expressed in the public whole-query action order.
RANK = (
    32,
    26,
    31,
    15,
    38,
    25,
    37,
    22,
    8,
    39,
    4,
    7,
    1,
    19,
    11,
    33,
    9,
    13,
    0,
    27,
    28,
    16,
    18,
    35,
    17,
    23,
    34,
    5,
    3,
    14,
    12,
    30,
    10,
    21,
    24,
    20,
    36,
    29,
    2,
    6,
)


class Slot(NamedTuple):
    block: int
    api: str
    mode: str
    position: int


def schedule(diagnostic):
    for b in (-1,) if diagnostic else range(10):
        order = MODES
        if not diagnostic:
            order = "".join(MODES[(b // 2 + i) % 5] for i in (0, 1, 4, 2, 3))
            if b % 2:
                order = order[::-1]
        for api in APIS if diagnostic or b % 2 == 0 else APIS[::-1]:
            row = order if diagnostic or api == "ids" else order[::-1]
            for pos, arm in enumerate(row):
                yield Slot(b, api, arm, pos)


def roster(panel, block):
    n = PANELS[panel]
    if block == -1:
        return list(range(n))
    require(block in range(10), "block")
    j = block // 2
    order = list(enumerate(RANK))
    halves = n // 160
    result = []
    for half in range(halves):
        for i, action in order[8 * j :] + order[: 8 * j]:
            base = 160 * ((i + j + half) % halves) + 4 * action
            forms = ("tisr", "irts", "rsit", "stri")[(i + j) % 4]
            result.extend(base + FORMS.index(f) for f in forms)
    require(sorted(result) == list(range(n)), "request permutation")
    return result


def settings(slot):
    env = dict(
        PATH=os.defpath,
        LANG="C",
        RAYON_NUM_THREADS="1",
        BENCH_CACHE_MIB="128",
        TL_EXPORT_PIPE="1",
    )
    if slot.mode != "A":
        env.update(
            TL_BRIDGE="bits-few",
            TL_ORDERED_PROJECT="1",
            TL_GROUP_PROJECT=SELECTORS[slot.mode],
        )
    if slot.block == -1:
        env.update(TL_BRIDGE_TRACE="1", TL_ORDERED_PROJECT_TRACE="1")
    return env


BRIDGE = "BRIDGE190 Bits Few "
TAG = re.compile(r"(?:BRIDGE|ORDERED|GROUP|PAGE|BASE|LATE|IRI_RANK)\d*")


def expected(q, mode):
    if mode == "A":
        return []
    w = q.work
    left, right = w["x_keys"], w["y_keys"]
    if q.form in "is":
        left, right = right, left
    rows, cells = w["rows"], w["cells"]
    prefix = w["encoded"] - w["inner"]
    args = [
        int(q.form in "ir"),
        1,
        w["slots"],
        left,
        right,
        left * right,
        int(right < left),
        cells,
        rows,
        w["edge_visits"],
        0,
        1,
    ]
    result = [BRIDGE + " ".join(map(str, args))]
    if mode in ("W", "D"):
        kind = "wire" if mode == "W" else "word"
        result.append(
            f"PAGE286 {kind} rows={rows} matches={cells} span={max(left, right)}"
        )
    if mode == "D" and w["x_keys"] < w["y_keys"]:
        result.append(f"PAGE286 defer mapped={q.mapped} prefixes={prefix} opened=32")
    result.append(
        f"PAGE278 clip rows={rows} output=32 matches={cells} encoded={w['encoded']} "
        f"inner={w['inner']} prefixes={prefix} runs={rows} opened=32"
    )
    return result


def audit(slot, requests, stderr):
    """Distinguish a missing consumer chain from an invalid partial packet."""
    lines = stderr.splitlines()
    key = "open and statistics in " if slot.api == "ids" else "statistics ready after "
    ready = [s.removeprefix(key) for s in lines if s.startswith(key)]
    require(
        len(ready) == 1 and re.fullmatch(r"\d+(?:\.\d+)?(?:ns|µs|us|ms|s)", ready[0]),
        "readiness",
    )
    markers = [s for s in lines if TAG.search(s)]
    if slot.mode == "A" or slot.block != -1:
        require(not markers, "unexpected trace")
        return []
    groups = []
    for line in markers:
        if line.startswith(BRIDGE):
            groups.append([])
        require(groups, "trace before producer")
        groups[-1].append(line)
    require(len(groups) == 2 * len(requests), "missing or extra producer")
    refusals = []
    for i, (q, observed) in enumerate(zip(requests * 2, groups, strict=True)):
        target = expected(q, slot.mode)
        if observed == target[:1]:
            refusals.append(i)
        else:
            require(observed == target, "trace order, route or work changed")
    return refusals
