"""Post hoc sensitivity of joint outcomes to separate history and acquisition traffic prices."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from audit_pack import parse, require
from prepare import digest


SEAL = "47b9a38a7ab12e55a5841822c60c29da2a462a7603210e6977ffc5cd69fd2d74"


def eligible(row, size, weight, ring):
    # Initial words, h comparisons, one reused key write and cursor load/store per request.
    traffic = 8*((size+1) + 170*(size+3)) if ring else 0
    return (row["absolute_excess"] < 0 and not row["absolute_peak"]
            and row["saved"] > weight*row["copied"]+traffic)


def evaluate(schedules, weight, ring):
    grouped = defaultdict(dict)
    tally = Counter()
    for order, case in schedules.items():
        for layer in case["panels"]:
            h = layer["size"]
            for gate in layer["gates"][1:]:
                for outcome in gate["arms"]:
                    if eligible(outcome,h,weight,ring):
                        tally[order] += 1
                        tag = h,gate["gate"],tuple(outcome["policy"])
                        grouped[tag][order] = outcome["calls"], outcome["saved"], outcome["copied"]
    retained = [(h,result["corpus"],result["reverse"]) for (h,g,p),result in grouped.items()
                if len(result) == 2]
    return dict(weight=weight, ring=ring, both=len(retained), equivalent=len(set(retained)),
                corpus=tally["corpus"], reverse=tally["reverse"])


def sensitivity(rows):
    return [evaluate(rows,weight,ring) for weight in (1,2) for ring in (False,True)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    data = parser.parse_args().report.read_bytes()
    require(digest(data) == SEAL, "changed replay")
    print(json.dumps(sensitivity(parse(data)["schedules"]), indent=2, sort_keys=True))
