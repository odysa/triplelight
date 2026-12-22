"""Join independent OPTIONAL intervals with the latest numerical and symbolic path evidence."""

import argparse
from collections import Counter
from pathlib import Path

from . import costs, output_extension as output, path_equalities
from ..cardinality import java
from ..wildcard import marginals, packet, review
from audit_pack import parse, require
from factor_diagnostic import encoded, write
from prepare import digest

PARENT = "ff9ce1d5247517696509931448e89ce2fdadc001d56c35d9cf5a8c1ed63e6ef4"
CONTROL = "e906231aed2c3fa81b643fefa91df9e7490f5bedae3a047819b7dc67599e3ad9"


def information(checkout, folder, receipt, estimates, widths):
    probes = packet.inputs(checkout)
    raw = (folder / "scan.out").read_bytes()
    require(receipt["raw"] == digest(raw), "different graph transcript")
    _, rows = java.unpack(raw, len(probes.queries), "scan")
    values = [row["rows"] for row in rows]
    require(digest(encoded(values)) == receipt["vector"] and probes.checked(values) == estimates,
            "changed projected row counts")
    result = marginals.assess(probes, values, widths)
    actual = review.exposure(list(estimates), estimates, widths)
    require(result["stages"]["masks"] == actual["wildcard"] and result["stages"]["local"] == actual["baseline"],
            "inconsistent prices for the same originals")
    return result


def transitions(before, after, estimates):
    prior, initial = output.known(before)
    current, final = output.known(after)
    classes, overlap = Counter(), Counter()
    for k, item in estimates.items():
        classes[f"{initial[k]} to {final[k]}"] += 1
        previous = prior[k]
        if previous.exact is not None:
            overlap["already_exact"] += 1
        elif current[k].exact is not None:
            overlap["new_exact"] += 1
        if item["lower"] > costs.ROWS:
            if previous.threshold or (previous.exact or 0) > costs.ROWS:
                overlap["already_over"] += 1
            elif item["baseline"] > costs.ROWS:
                overlap["new_local"] += 1
            else:
                overlap["new_wildcard"] += 1
    require(all(initial[k] == final[k] for k in before.keys if k not in estimates), "outside reassignment")
    return dict(transitions=classes, exposure=overlap)


def promote(checkout, folder):
    receipt, estimates = review.load(checkout, folder)
    widths = output.layout(checkout)
    sources, lower, _ = path_equalities.promote(checkout)
    prior = output.summarize(sources, lower, widths)
    raw = (java.RESULTS / "wd-output-limits" / "path-equalities.json").read_bytes()
    require(digest(raw) == CONTROL and digest(encoded(prior)) == PARENT
            and encoded(parse(raw)["cumulative"]) == encoded(prior), "changed path or formula baseline")
    extended, floors = review.combine(sources, lower, estimates, receipt, PARENT)
    audit = dict(information=information(checkout, folder, receipt, estimates, widths),
                 classified=transitions(sources, extended, estimates))
    return extended, floors, audit


def summarize(checkout, folder):
    updated, floors, audit = promote(checkout, folder)
    combined = output.summarize(updated, floors, output.layout(checkout))
    return dict(audit, cumulative=combined)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "private", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, summarize(args.checkout, args.private))
