"""Check the complete native stream, including all IDs, against a Python V5 reconstruction."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import re

from acquire_collect import LIMIT, PROTOCOL, check
from acquire_model import fixture, rows


ARCHIVE = Path(__file__).resolve().parents[2]/"results/vldb-packed-acquire/native.json.gz"


def unique(pairs):
    d = {}
    for k,v in pairs:
        check(k not in d,"duplicate object key")
        d[k] = v
    return d


def load(path):
    with gzip.open(path) as f:
        data = f.read(LIMIT+1)
    check(len(data)<=LIMIT,"oversize capture")
    return json.loads(data,object_pairs_hook=unique)


def same(x,y):
    return json.dumps(x,sort_keys=True) == json.dumps(y,sort_keys=True)


def summarize(data):
    check(set(data)=={"revision","worker","protocol","index","rows"} and data["protocol"]==PROTOCOL
          and re.fullmatch("[a-f0-9]{40}",data["revision"])
          and re.fullmatch("[a-f0-9]{64}",data["worker"]),"unknown worker")
    check(same(data["index"],fixture()),"V5 fixture or serialized bytes disagree")
    totals = defaultdict(Counter)
    caps = defaultdict(lambda: defaultdict(Counter))
    paired = defaultdict(dict)
    operations = ("scalar","vector","groups","requested","transferred","into_slot","copied",
                  "interrupts","shorts","fallback","descriptors","words","plain","rows",
                  "matched","reused","scratch")
    for i,(received,expected) in enumerate(zip(data["rows"],rows(),strict=True)):
        check(same(received,expected),f"row {i} differs")
        row = received
        measures = Counter({k:row[k] for k in operations})
        calls = row["scalar"]+row["vector"]
        measures.update(submissions=calls,descriptor_bytes=16*row["descriptors"],
                        initialized=row["scratch"]+(row["slot"] if not row["phase"] else 0),
                        into_temporary=row["transferred"]-row["into_slot"],phases=1)
        name,cap = row["arm"],row["cap"]
        totals[name].update(measures)
        caps[cap][name].update(measures)
        paired[row["case"],cap,row["phase"]][name] = calls
    outcomes = Counter()
    for (_,_,phase),cell in paired.items():
        check(cell["vector"]==cell["copy"],"group inflation")
        difference = cell["vector"]-cell["off"]
        if phase:
            outcomes["more" if difference>0 else "fewer" if difference<0 else "equal"]+=1
        else:
            outcomes[f"split_adds_{cell['split']-cell['vector']}"]+=1
    return dict(protocol=data["protocol"],revision=data["revision"],worker=data["worker"],
                fixture=data["index"]["sha"],paired=outcomes,totals=totals,by_cap=dict(caps))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?", default=ARCHIVE)
    print(json.dumps(summarize(load(parser.parse_args().archive)),sort_keys=True,indent=2))
