"""Project the two-stage census into strict expectations for the direct builder."""
import collections
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import sys

PIN="52cf29fabaceb4ab5ab8af5aa69041796a2d10f90f96cbc09a497e96814e11ef"

def need(ok,label):
    if not ok:
        raise ValueError(label)


def ceil(n,k):
    return (n+k-1)//k


def workspace(n,g):
    c=min(300_000_000,1<<max(6,(n-1).bit_length()))
    b,d=ceil(n,64),ceil(g,64)
    split=12*c
    plans=8*c+4*(n+g)+108*b+64*d
    transfer=4*c+4*(2*n+g)+76*b+64*d+16*ceil(n,256)
    return (16<<20)+max(split,plans,transfer)


def total(n,d):
    return 8*d*ceil(n,64)+8*ceil(((n-1)//256)*(1<<d)*(2 if n<=65536 else 4),8)


def wire(n,g,hot,active):
    size=16+total(n,2)+8*(active+ceil(active,2))
    bits=max(g-4,0).bit_length()
    for j in range(0,bits,2):
        size+=total(n-hot,min(2,bits-j))
    return size


def project(path):
    need(path.stat().st_size==1057912,"wrong reference size")
    raw=path.read_bytes()
    need(sha256(raw).hexdigest()==PIN,"wrong census ledger")
    output=[]
    counters=collections.Counter()
    largest=worst=0
    for i,line in enumerate(csv.DictReader(io.StringIO(raw.decode("ascii")), delimiter="\t")):
        n,g,axes,fwd,inv,hot,active=map(lambda k:int(line[k]),"n g axes fwd inv hot active".split())
        m=wire(n,g,hot,active)
        outcome="adopt" if m<fwd+inv else "tie" if m==fwd+inv else "loss"
        final=128+axes+min(m,fwd+inv)
        need(line["i"]==str(i) and m==int(line["wire"]) and outcome==line["decision"]
             and int(line["output"])==final,"reference algebra")
        slots=n if outcome!="adopt" and inv>24 else 0
        charge=workspace(n,g)
        output.append([i,n,g,axes,fwd,inv,m,outcome,final,slots,charge])
        counters.update(rows=n,frames=1,slots=slots,payload=final,
                        slot_vectors=int(slots>0),avoided_positions=n*int(inv>24)-slots,
                        adopted=int(outcome=="adopt"))
        largest=max(largest,slots)
        worst=max(worst,charge)
    data="".join("\t".join(map(str,x))+"\n" for x in output).encode()
    expected=dict(rows=counters["rows"],bytes=counters["payload"]+32*(counters["frames"]+1),
                  frames=counters["frames"],adopted=counters["adopted"],slots=counters["slots"])
    need(expected==dict(rows=1253567798,bytes=5710156120,frames=8604,adopted=8271,slots=16649783),"coverage")
    return data,dict(ledger_sha256=sha256(data).hexdigest(),ledger_bytes=len(data),expected=expected,
                  allocated_inverse_frames=counters["slot_vectors"],max_inverse_entries=largest,
                  avoided_inverse_positions=counters["avoided_positions"],
                  max_logical_writer_budget=worst,absolute_writer_budget=workspace(300000000,300000000),
                  source_sha256=PIN)


if __name__=="__main__":
    _,report=project(Path(sys.argv[1]))
    print(json.dumps(report,sort_keys=True,indent=2))
