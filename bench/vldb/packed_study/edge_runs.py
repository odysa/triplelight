#!/usr/bin/env python3
"""Repeat matched synthetic trials with reuse of clipped prefix bounds."""
import donor_plan
import donor_runs as runs
from donor_prefixes import add_boundaries

VERSION = "packed-boundary-runs-v1"
ALL_SLOTS = True
extra = runs.extra
POLICIES = {**runs.POLICIES,
            **add_boundaries({k: v for k, v in runs.POLICIES.items() if v[1]})}
PANELS = {name: (queries, tuple(POLICIES)) for name, (queries, _) in runs.PANELS.items()}


def sessions():
    return donor_plan.sessions(PANELS)


def controls(arms, arm):
    baseline = arm.removesuffix("-edge")
    other = runs.controls(arms, baseline)
    if baseline == arm:
        return other
    matched = tuple(k + "-edge" for k in other if k + "-edge" in arms)
    return (*other, baseline, *matched)


def traces():
    return donor_plan.traces(PANELS, POLICIES)


if __name__ == "__main__":
    import sys
    from donor_trial import main

    main(sys.modules[__name__])
