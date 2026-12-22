"""Post hoc acquisition traffic bounds on already committed paid-history schedules."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path


HISTORY_REPORT = "47b9a38a7ab12e55a5841822c60c29da2a462a7603210e6977ffc5cd69fd2d74"


def charge(history, fills, payload, copy, per_descriptor):
    # Saturating all crossing groups costs at most four iovecs per acquisition.
    ring = 8*((history+1)+170*(history+3))
    init = payload
    return ring + init + 2*payload*copy + 4*per_descriptor*fills


def qualify(rows, copy, per_descriptor):
    prices = defaultdict(list)
    orders = Counter()
    for name in ("corpus","reverse"):
        for layer in rows[name]["panels"]:
            h = layer["size"]
            for gate in layer["gates"][1:]:
                for r in gate["arms"]:
                    if r["absolute_excess"] >= 0 or r["absolute_peak"]:
                        continue
                    margin = r["saved"]-charge(h,r["fills"],r["copied"],copy,per_descriptor)
                    if margin <= 0:
                        continue
                    orders[name] += 1
                    prices[h,gate["gate"],tuple(r["policy"])].append(margin)
    both = [min(m) for m in prices.values() if len(m)==2]
    return dict(copy=copy,per_descriptor=per_descriptor,corpus=orders["corpus"],reverse=orders["reverse"],
                both=len(both),best_lower_margin=max(both,default=None))


def sensitivity(data):
    if sha256(data).hexdigest()!=HISTORY_REPORT:
        raise ValueError("changed history report")
    rows = json.loads(data)["schedules"]
    return [qualify(rows,c,p) for c,p in ((True,0),(False,0),(False,16),(False,32),(False,64))]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("history_report",type=Path)
    print(json.dumps(sensitivity(parser.parse_args().history_report.read_bytes()),indent=2,sort_keys=True))
