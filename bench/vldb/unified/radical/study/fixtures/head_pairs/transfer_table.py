"""Materialize all registered endpoint-transfer lanes, preserving ineligibility."""

from argparse import ArgumentParser
import csv
from pathlib import Path
import sys

import outcomes
import transfer


def rows(ledger):
    for event in transfer.verify(ledger):
        for arm in event["arms"]:
            item = dict(
                graph=event["name"],
                lane=arm["lane"],
                candidates=arm["candidates"],
                predicate=arm["p"],
                build_rss=event["build"]["peak"],
                bytes=event["bytes"],
            )
            if arm.get("ineligible"):
                yield dict(**item, admission="ineligible")
                continue
            receipt = arm["receipt"]
            work = receipt["work"]
            candidate = work["funded"]
            for policy in transfer.SCHEDULES:
                row = outcomes.flatten(arm, policy)
                if row["setup"] != work["seed"] or row["admission"] != "complete":
                    raise ValueError("unexpected transfer charge")
                yield item | row | dict(
                    distinct_edges_checked=receipt["edges"],
                    lower=work["joint_lower"],
                    upper=work["joint_upper"],
                    funded_minus_work=candidate["paid"] - row["expansion"],
                    pending=candidate["pending"] if policy == "funded" else "",
                    funded_polls=candidate["polls"] if policy == "funded" else "",
                )


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("ledger", type=Path)
    records = list(rows(cli.parse_args().ledger))
    fields = list(dict.fromkeys(k for r in records for k in r))
    fields.remove("admission")
    fields.append("admission")
    writer = csv.DictWriter(
        sys.stdout, fieldnames=fields, delimiter="\t", lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(records)


if __name__ == "__main__":
    main()
