"""Validate externally supplied v76 records. No engine, graph service or credentials."""
import argparse
from collections import Counter,defaultdict
from contextlib import ExitStack
from fractions import Fraction
import hashlib
import json
from pathlib import Path
from .projection import Invalid,check
from .replay import expected
from .workloads import requests

FILES=("trace","meters","answers")


def unique(keys):
    result={}
    for key,value in keys:
        check(key not in result,"duplicate key")
        result[key]=value
    return result


def no_number(_):
    raise Invalid("non-integral number")


def decode(raw):
    try:
        obj=json.loads(raw.decode("utf8"),object_pairs_hook=unique,parse_constant=no_number,
                       parse_float=no_number)
    except Invalid:
        raise
    except (ValueError,UnicodeDecodeError,RecursionError):
        raise Invalid("malformed JSON") from None
    check(type(obj) is dict,"record type")
    return obj


def exact(got,want):
    if type(got) is not type(want):
        return False
    if type(want) is list:
        return len(got)==len(want) and all(exact(a,b) for a,b in zip(got,want))
    if type(want) is dict:
        return got.keys()==want.keys() and all(exact(got[k],v) for k,v in want.items())
    return got==want


def issues(name,got,want):
    """Return diagnostics without exposing graph keys, strings or rows from the supplied data."""
    if name=="meters":
        if any(k.startswith("composite_") and k not in want for k in got):
            yield "meters.unknown_composite"
        for key in ("scheduler_ns","probe_ns","peak_bytes","union_bytes","watermark_bytes"):
            if type(got.get(key)) is not int or got[key]<0:
                yield "meters."+key
    elif got.keys()!=want.keys():
        yield name+".fields"
    for key,value in want.items():
        if key not in got or not exact(got[key],value):
            yield name+"."+key


def price_summary(receipts):
    totals=Counter()
    groups=defaultdict(list)
    for job,a in receipts:
        for k in ("composite_h","composite_f","composite_u","composite_r","composite_early",
                  "composite_waived","composite_quotes","posting_visits","posting_extensions",
                  "skipped_vertices","events","rounds","edges","positive_after_skip","sealed"):
            totals[k]+=a.meter[k]
        totals["output_rows"]+=len(a.answer["rows"])
        label=job.rate+("-meeting" if job.meeting else "-direct")
        groups[label].append((a.cost.weighted,a.optima.weighted))
    groups_out={}
    for label,pairs in sorted(groups.items()):
        values=[Fraction(c,d) for c,d in pairs if d]
        check(all(c==0 or d>0 for c,d in pairs),"zero comparator")
        groups_out[label]=dict(cases=len(pairs),free=len(pairs)-len(values),
            cost=sum(c for c,_ in pairs),opt=sum(d for _,d in pairs),
            worst=str(max(values)) if values else None,
            tight=sum(v==2 for v in values))
    return dict(counts=dict(totals),groups=groups_out)


def validate(streams,jobs,arm="composite"):
    digests={key:hashlib.sha256() for key in FILES}
    failures=[]
    passed=[]
    n=0
    for n,job in enumerate(jobs,1):
        receipt=expected(job,arm)
        errors=[]
        for name,want in zip(FILES,(receipt.trace,receipt.meter,receipt.answer),strict=True):
            raw=streams[name].readline()
            digests[name].update(raw)
            try:
                check(raw,"missing")
                check(raw.endswith(b"\n"),"partial line")
                errors.extend(issues(name,decode(raw),want))
            except Invalid as exc:
                errors.append(name+"."+str(exc))
        if errors:
            failures.append(dict(record=n,errors=errors))
        else:
            passed.append((job,receipt))
    for key in FILES:
        extra=0
        for raw in streams[key]:
            extra+=1
            digests[key].update(raw)
        if extra:
            failures.append(dict(stream=key,extra=extra))
    result=dict(expected=n,verified_records=len(passed),
                sha256={k:v.hexdigest() for k,v in digests.items()})
    if failures:
        result.update(status="rejected",failures=failures)
    else:
        result.update(status="consistent",**price_summary(passed))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    args=parser.parse_args()
    try:
        with ExitStack() as stack:
            streams={k:stack.enter_context((args.directory/(k+".jsonl")).open("rb")) for k in FILES}
            result=validate(streams,requests())
    except OSError:
        result=dict(status="rejected",error="capture unavailable")
    print(json.dumps(result,sort_keys=True))
    return int(result["status"]!="consistent")


if __name__=="__main__":
    raise SystemExit(main())
