"""Matched donor continuation ablations over the existing 1.4M triple fixture."""
from gap_plan import POLICIES as KERNELS, SHAPES, extra
from plan import MODES

VERSION = "packed-donor-v1"
# Every pair differs only by donor continuation. The first two pairs
# have no borrowed OSP frames and measure the cost of an ineligible arm.
BASE = ("control-stream", "adaptive-words", "shared-lane", "combined-words",
        "shared-reuse", "combined-reuse")
OFF = ("main", "control-off", "adaptive-off", "shared-off", "combined-off")
POLICIES = {key: KERNELS[key] for key in OFF}
for key in BASE:
    layout, options = KERNELS[key]
    POLICIES[key] = layout, options
    POLICIES[key + "-carry"] = layout, {**options, "TL_PACKED_DONOR": "carry"}

PANELS = {
    "references": (tuple(SHAPES), tuple(POLICIES)),
    "sensitivity": (("01-dense", "20-scattered", "34-eight"), tuple(POLICIES)),
}


def sessions(panels=PANELS):
    for m, mode in enumerate(MODES):
        for panel, (queries, arms) in panels.items():
            for i, query in enumerate(queries):
                rotation = (i + m) % len(arms)
                order = arms[rotation:] + arms[:rotation]
                for turn, sequence in enumerate((order, order[::-1])):
                    for arm in sequence:
                        yield dict(mode=mode, panel=panel, query=query, arm=arm, turn=turn)


def controls(arms, arm):
    layout = POLICIES[arm][0]
    keys = ("main", "control-off", layout + "-off", arm.removesuffix("-carry"))
    return tuple(k for k in dict.fromkeys(keys) if k in arms and k != arm)


def traces(panels=PANELS, policies=POLICIES):
    return dict.fromkeys((tag["arm"], tag["query"]) for tag in sessions(panels)
                         if policies[tag["arm"]][1])
