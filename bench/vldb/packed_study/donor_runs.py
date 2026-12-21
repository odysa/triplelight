#!/usr/bin/env python3
"""Repeat the donor trial with an independent contiguous-read arm."""
import donor_plan as carry

VERSION = "packed-donor-runs-v1"
extra = carry.extra
POLICIES = {key: carry.POLICIES[key] for key in carry.OFF}
for key in carry.BASE:
    layout, options = carry.POLICIES[key]
    POLICIES[key] = layout, options
    for action in ("carry", "run"):
        POLICIES[key + "-" + action] = layout, dict(options, TL_PACKED_DONOR=action)
PANELS = {name: (queries, tuple(POLICIES)) for name, (queries, _) in carry.PANELS.items()}


def sessions():
    return carry.sessions(PANELS)


def controls(arms, arm):
    baseline = arm.removesuffix("-run")
    if arm == baseline:
        return carry.controls(arms, arm)
    return (*carry.controls(arms, baseline), baseline, baseline + "-carry")


def traces():
    return carry.traces(PANELS, POLICIES)


if __name__ == "__main__":
    import sys
    from donor_trial import main

    main(sys.modules[__name__])
