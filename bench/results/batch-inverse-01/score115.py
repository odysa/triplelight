"""Fail closed on omissions, wrong answers or schedule drift. Keep all timer zeros."""
from collections import Counter
from itertools import combinations
from statistics import median,geometric_mean
import csv,math

def need(ok,*why):
    if not ok:raise ValueError(*why)

def schedule(offset):
    # All consecutive arm differences are distinct modulo six.
    for r in range(12):
        for i in range(24):
            q=(i+5*r)%24
            for seat,d in enumerate((0,1,5,2,4,3)):
                yield r,q,seat,(r+q+offset+d)%6,(r//6+q+offset)%2

def read(path,packet,arms,offset):
    requests=[r.split("\t") for r in packet.read_text().splitlines()]
    need(len(requests)==24,"packet")
    lines=path.read_text().splitlines()
    need(lines.pop(0).split()=="round id seat arm pair_first single_ns pair_ns block_ns answer".split(),"columns")
    table={}
    seats,edges=Counter(),Counter()
    for line,(r,q,seat,a,first) in zip(lines,schedule(offset),strict=True):
        row=line.split("\t")
        need(len(row)==9 and row[:5]==list(map(str,(r,q,seat,arms[a],first))) and
             row[-1]==requests[q][9],"cell identity")
        cell=tuple(map(int,row[5:8]))
        need(min(cell)>=0,"negative clock")
        table[a,q,r]=cell
        seats[q,a,seat,first]+=1
        if seat:
            need(prev!=a,"duplicate")
            edges[q,prev,a,first]+=1
        prev=a
    need(len(table)==1728 and len(seats)==1728 and len(edges)==1440 and
         set(seats.values())==set(edges.values())=={1},"design")
    return requests,table

def write(path,rows):
    with path.open("x",newline="") as f:
        w=csv.DictWriter(f,rows[0].keys(),delimiter="\t",lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

def ratios(t,a,b,q,k):
    pairs=[(t[a,q,r][k],t[b,q,r][k]) for r in range(12)]
    if any(not x or not y for x,y in pairs):return None
    return median(x/y for x,y in pairs)

def comparison(t,a,b,qs):
    out=dict(requests=len(qs))
    for k,name in enumerate(("single","pair","block")):
        ratios_q=[ratios(t,a,b,q,k) for q in qs]
        x=sum(t[a,q,r][k] for q in qs for r in range(12))
        y=sum(t[b,q,r][k] for q in qs for r in range(12))
        bad=ratios_q.count(None)
        out[name+"_invalid"]=bad
        out[name+"_ratio"]=None if bad else geometric_mean(ratios_q)
        if k==2:
            out.update(ns=x,ref_ns=y,total_ratio=None if bad else x/y,delta=x-y,
                       wins=sum(v<1 for v in ratios_q if v is not None),
                       losses=sum(v>1 for v in ratios_q if v is not None),
                       ties=ratios_q.count(1),worst=None if bad else max(ratios_q))
    return out

def groups(req):
    for name,func in (
        ("all",lambda r:True),("positive",lambda r:int(r[9])>0),
        ("nonempty_miss",lambda r:int(r[9])==0 and min(int(r[5]),int(r[8]))>0),
        ("missing",lambda r:min(int(r[5]),int(r[8]))==0),
        ("functional_nonempty",lambda r:int(r[10]) and min(int(r[5]),int(r[8]))>0),
        ("different_predicate_x",lambda r:r[2]=="0" and r[3]!=r[6] and min(int(r[5]),int(r[8]))>0),
        ("free_s",lambda r:r[2]=="0"),
        ("free_p",lambda r:r[2]=="1"),
        ("free_o",lambda r:r[2]=="2"),
        ("forward",lambda r:r[1].endswith("_f")),
        ("reverse",lambda r:r[1].endswith("_r"))):
        ids=[q for q,r in enumerate(req) if func(r)]
        if ids:yield name,ids

def reduce(root,runs,arms):
    raw,summary,detailed,omissions=[],[],[],[]
    for run in runs:
        name=run["label"]
        requests,t=read(root/"time"/(name+".out"),root/"prepare"/(name+".tsv"),arms,run["offset"])
        for a,arm in enumerate(arms):
            for mode,n in enumerate((1,2,16)):
                seq=sorted(t[a,q,r][mode] for q in range(24) for r in range(12))
                raw.append(dict(panel=name,arm=arm,n=n,intervals=len(seq),calls=n*len(seq),
                           total_ns=sum(seq),zeros=seq.count(0),p50_ns=median(seq),
                           p95_ns=seq[math.ceil(.95*len(seq))-1],p99_ns=seq[math.ceil(.99*len(seq))-1],
                           serial_qps=n*len(seq)*1e9/sum(seq) if sum(seq) else None))
        for b,a in combinations(range(6),2):
            tags=dict(panel=name,arm=arms[a],reference=arms[b],primary=a==5 and b==1)
            for label,ids in groups(requests):
                summary.append(dict(**tags,group=label,**comparison(t,a,b,ids)))
            for q,r in enumerate(requests):
                detailed.append(dict(**tags,family=r[1],free="spo"[int(r[2])],left=r[5],right=r[8],
                                answer=r[9],functional=r[10],**comparison(t,a,b,[q])))
            for i in range(12):
                ids=[q for q in range(24) if q//2!=i]
                omissions.append(dict(**tags,excluded=requests[2*i][1][:-2],**comparison(t,a,b,ids)))
    dst=root/"score"
    for label,rows in (("timers",raw),("groups",summary),("requests",detailed),("omit",omissions)):
        write(dst/(label+".tsv"),rows)
    need(not any(r["n"]==16 and r["zeros"] for r in raw),"zero block, panel ineligible")
