"""Account for state-preserving component substitutions on the original anonymous path trace."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import account, binding
from .. import bounds, factor_forms, projection_report
from ..factor_span import require
from ...cardinality import volume_checked, volume_comparison, volume_io


PLAN = "09acd00d0eb55ea61a8b904f732e656cc6506249"


def score(source, registration, raw, build):
    cases, syntax = bounds.corpus(source)
    forms, shapes = factor_forms.compile_all(cases)
    plans, declined = binding.parse(raw, registration, cases, forms, shapes)
    _, attempts = volume_comparison.collect(volume_io.EVIDENCE, registration)
    earlier = projection_report.evidence()[0]["diagnostic"]
    require(len(earlier) == 2003, "earlier length scope")
    return dict(format="root-substitution-v1", plan=PLAN, binding=build, grammar=syntax,
                sizes=volume_checked.RECEIPT, accepted=len(plans), declined=Counter(declined.values()),
                scenarios={title: account.run(forms, data, registration, plans, attempts)
                           for title, data in (("alone", {}), ("prior", earlier))})


def replay(source, tool, private):
    registration, _, _ = volume_checked.verify(volume_io.EVIDENCE)
    raw, build = binding.compile_plans(source, tool, private, registration)
    return score(source, registration, raw, build)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "tool", "private"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    print(json.dumps(replay(args.source.resolve(), args.tool.resolve(), args.private.resolve()),
                     indent=2, sort_keys=True))
