"""Post hoc prices on the earlier 895 cases, without the new extreme controls."""

import gzip
import json
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256

from .model import require
from .paid_plan import PUBLIC as PAID
from .paid_plan import roster
from .pivot_plan import PUBLIC
from .protocol import show

PRICES = (1, 2, 4, 8, 16)


def receipt(directory):
    record = json.loads((directory / "native.json").read_bytes())
    raw = gzip.decompress((directory / "native.tsv.gz").read_bytes())
    require(sha256(raw).hexdigest() == record["raw_sha256"], "changed native data")
    require(len(raw.splitlines()) == record["complete"] == record["attempts"], "changed denominator")
    return raw.splitlines()


def pair(row, case, mode):
    data = row.decode("ascii").split("\t")
    require(data[:3] == [str(case), mode, "Complete"], "misaligned arms")
    return int(data[3]), int(data[5])


def price(control, treatment, counts):
    work = treatment[0] - control[0]
    seeks = treatment[1] - control[1]
    counts.update(cases=1, work_delta=work, seek_delta=seeks)
    if max(seeks, work) <= 0 and min(seeks, work) < 0:
        counts["dominates"] += 1
    if min(seeks, work) >= 0 and max(seeks, work) > 0:
        counts["dominated"] += 1
    for p in PRICES:
        delta = work + (p - 1) * seeks
        field = "lower" if delta < 0 else "higher" if delta > 0 else "equal"
        counts[f"p{p}_{field}"] += 1


def sensitivity():
    prior = receipt(PAID)
    new = receipt(PUBLIC)
    require(prior[4::5] == new[: len(prior) // 5 * 4 : 4], "distinct common control")
    summary = defaultdict(Counter)
    denom = 0
    for case, (ticket, _) in enumerate(roster()):
        reference = pair(prior[case * 5], case, "Masked")
        for i, name in ((1, "PaidHeads"), (3, "PaidPivots")):
            observed = pair(new[case * 4 + i], case, name)
            for group in ("all", ticket[0]):
                price(reference, observed, summary[f"{group}/{name}"])
        denom += 1
    require(denom * 5 == len(prior), "missing original graph")
    for stats in summary.values():
        if stats["seek_delta"]:
            stats["equality_price"] = str(1 - Fraction(stats["work_delta"], stats["seek_delta"]))
    return dict(prices=list(PRICES), pairs=denom, reference="Masked", status="post_hoc", summary=summary)


if __name__ == "__main__":
    show(sensitivity())
