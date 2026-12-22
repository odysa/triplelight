"""Reproduce the second hub sweep. Keep the earlier control and the archived answer clocks."""

from argparse import ArgumentParser
import json
from pathlib import Path

from . import role_front, role_implicit_width as width
from .role_costs import require


VARIANTS = ("implicit", "borrowed")
CAPTURE = "f52c1a3c315edfc413fe80c022069525f6601af12ac8c956179b612194f10e4e"


def expected(n, policy, arm):
    require(arm in VARIANTS, "different guard comparison")
    result = width.expected(n, policy, "implicit")
    if arm == "borrowed":
        selection = result["selection"]
        size = role_front.header(n)
        savings = selection["cursor_extra"] - size
        selection["cursor_extra"] = size
        result["guard"] = arm
        mask = result["rank_mask"]
        mask["aligned"] = [v - savings for v in mask["aligned"]]
    return result


def audit(root, pack=None):
    return width.replay(root, pack, VARIANTS, expected, CAPTURE)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--pack", type=Path)
    print(json.dumps(audit(**vars(p.parse_args())), indent=2, sort_keys=True))
