"""Authenticate the first replay and refine only its trace bounds."""
import argparse
import json
from pathlib import Path

from . import anchors, binding, refine, report
from .. import bounds, factor_forms, projection_report
from ..factor_span import require
from ...cardinality import java, volume_checked, volume_comparison, volume_io
from audit_pack import parse, same
from prepare import digest

INITIAL = java.RESULTS / "wd-product-probes/hydration/initial.json"


def inspect(source, registration, streams, metadata):
    outline, index = streams
    earlier = parse(INITIAL.read_bytes())
    build = dict(metadata["build"])
    extra = "AnchorIndex.java"
    hashes = {k: v for k, v in build["java"].items() if k != extra}
    base = dict(build=build | dict(java=hashes), input_sha256=metadata["input_sha256"],
                private_sha256=metadata["private_sha256"])
    check = report.score(source, registration, outline, base)
    require(same(check, earlier), "changed first comparison")
    cases, syntax = bounds.corpus(source)
    forms, shapes = factor_forms.compile_all(cases)
    plans, _ = binding.parse(outline, registration, cases, forms, shapes)
    roots, names = anchors.parse(index, registration, cases, plans)
    _, attempts = volume_comparison.collect(volume_io.EVIDENCE, registration)
    prior = projection_report.evidence()[0]["diagnostic"]
    scores = {k: refine.study(forms, old, registration, plans, attempts, roots, check["scenarios"][k])
              for k, old in (("alone", {}), ("prior", prior))}
    return dict(format="root-substitution-v2", earlier=digest(INITIAL.read_bytes()),
                binding=metadata, syntax=syntax, root_classes=names, scenarios=scores)


def replay(source, tool, folder):
    registration, _, _ = volume_checked.verify(volume_io.EVIDENCE)
    streams, metadata = anchors.capture(source, tool, folder, registration)
    return inspect(source, registration, streams, metadata)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "tool", "private"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    print(json.dumps(replay(args.source.resolve(), args.tool.resolve(), args.private.resolve()),
                     indent=2, sort_keys=True))
