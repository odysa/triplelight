"""Fail closed on omissions, wrong answers or schedule drift. Keep all timer zeros."""
from collections import Counter
from itertools import combinations
from statistics import median,geometric_mean
import csv,json,math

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
    need(len(requests)==24 and len(set(arms))==6 and len(arms)==6,"packet")
    for i,req in enumerate(requests):
        need(len(req)==11 and req[0]==str(i) and req[1].endswith(("_f","_r")[i%2]),"direction")
        if i%2:
            other=requests[i-1]
            need(other[1][:-2]==req[1][:-2] and other[2]==req[2] and other[3:6]==req[6:9]
                 and other[6:9]==req[3:6] and other[9:]==req[9:],"mirrored inputs")
    lines=path.read_text().splitlines()
    need(lines.pop(0).split()=="round id seat arm pair_first single_ns pair_ns block_ns answer".split(),"columns")
    table={}
    seats,edges=Counter(),Counter()
    for line,(r,q,seat,a,first) in zip(lines,schedule(offset),strict=True):
        row=line.split("\t")
        need(len(row)==9 and row[:5]==list(map(str,(r,q,seat,arms[a],first))) and
             row[-1]==requests[q][9],"cell identity")
        cell=tuple(map(int,row[5:8]))
        need(min(cell)>=0 and list(map(str,cell))==row[5:8],"bad clock")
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
    need(len(qs)>0 and len(qs)==len(set(qs)), "empty or repeated direction")
    out=dict(requests=len(qs))
    for k,name in enumerate(("single","pair","block")):
        ratios_q=[ratios(t,a,b,q,k) for q in qs]
        x=sum(t[a,q,r][k] for q in qs for r in range(12))
        y=sum(t[b,q,r][k] for q in qs for r in range(12))
        bad=ratios_q.count(None)
        out[name+"_invalid"]=bad
        out[name+"_zeros"]=sum(t[a,q,r][k]==0 for q in qs for r in range(12))
        out[name+"_reference_zeros"]=sum(t[b,q,r][k]==0 for q in qs for r in range(12))
        out[name+"_ratio"]=None if bad else geometric_mean(ratios_q)
        if k==2:
            out.update(ns=x,ref_ns=y,total_ratio=None if bad else x/y,delta=x-y,
                       wins=sum(v<1 for v in ratios_q if v is not None),
                       losses=sum(v>1 for v in ratios_q if v is not None),
                       ties=ratios_q.count(1),worst=None if bad else max(ratios_q))
    need(out["wins"]+out["losses"]+out["ties"]+out["block_invalid"]==len(qs),"denominator")
    return out

def groups(req,profile):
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

    active=[q for q,v in enumerate(profile) if v=="drive_matrix"]
    inactive=[q for q,v in enumerate(profile) if v!="drive_matrix"]
    if active: yield "band_matrix",active
    if inactive: yield "band_other",inactive
    for label,lo,hi in (("drive_1_8",1,8),("drive_9_64",9,64),("drive_over_64",65,1_000_000)):
        subset=[q for q in active if lo<=min(int(req[q][5]),int(req[q][8]))<=hi]
        if subset: yield label,subset


def duration(t,a,qs,k):
    seq=sorted(t[a,q,r][k] for q in qs for r in range(12))
    n=(1,2,16)[k]
    ns=sum(seq)
    calls=n*len(seq)
    return dict(n=n,intervals=len(seq),calls=calls,total_ns=ns,zeros=seq.count(0),
                p50_ns=median(seq),p95_ns=seq[math.ceil(.95*len(seq))-1],
                p99_ns=seq[math.ceil(.99*len(seq))-1],
                serial_qps=calls*1e9/ns if ns else None)


def verdict(metrics):
    if metrics["block_invalid"]:return "unresolved"
    if metrics["wins"]:return "win"
    if metrics["losses"]:return "loss"
    return "tie"


def dropped_pairs(t,a,b,requests,profile,ids=range(24)):
    subset=sorted({q//2 for q in ids})
    need(len(subset)>1 and len(subset)*2==len(ids),"omissions require mirrored pairs")
    full=comparison(t,a,b,ids)
    omitted=[]
    for i in subset:
        left=2*i
        keep=[q for q in ids if q//2!=i]
        take=comparison(t,a,b,[left,left+1])
        remain=comparison(t,a,b,keep)
        need(remain["delta"]+take["delta"]==full["delta"],"omission accounting")
        share=take["ref_ns"]/full["ref_ns"] if full["ref_ns"] else None
        omitted.append(dict(excluded=requests[left][1][:-2],
                            matrix_directions=profile[left:left+2].count("drive_matrix"),
                            dropped_delta=take["delta"],dropped_reference_share=share,**remain))
    for field in ("ns","ref_ns","wins","losses","ties","block_invalid"):
        need(sum(v[field] for v in omitted)==(len(subset)-1)*full[field],"leave-one-pair census")
    return omitted


def reduce(root,runs,arms):
    outputs={k:[] for k in ("timers","clocks","groups","requests","omit","matrix_omit","directions","balance","primary")}
    for run in runs:
        name=run["label"]
        packets=root/"prepare"
        requests,t=read(root/"time"/(name+".out"),packets/(name+".tsv"),arms,run["offset"])
        profile=json.loads((packets/(name+".routes.json")).read_text())
        need(len(profile)==24,"eligibility coverage")
        for a,arm in enumerate(arms):
            base=dict(panel=name,arm=arm)
            for k in range(3):
                overall=duration(t,a,range(24),k)
                outputs["timers"].append(dict(**base,**overall))
                series=[duration(t,a,[q],k) for q in range(24)]
                for column in ("intervals","calls","total_ns","zeros"):
                    need(sum(item[column] for item in series)==overall[column],"absolute clock census")
                for q,r in enumerate(requests):
                    outputs["clocks"].append(dict(**base,family=r[1],route=profile[q],**series[q]))
            for seat in range(6):
                for first in (0,1):
                    cells=[t[m,q,r] for r,q,s,m,p in schedule(run["offset"])
                           if (s,m,p)==(seat,a,first)]
                    need(len(cells)==24,"seat balance")
                    outputs["balance"].append(dict(**base,seat=seat,pair_first=first,turns=len(cells),
                        single_zeros=sum(x[0]==0 for x in cells),pair_zeros=sum(x[1]==0 for x in cells),
                        block_zeros=sum(x[2]==0 for x in cells),block_sum_ns=sum(x[2] for x in cells)))
        for b,a in combinations(range(6),2):
            primary=(arms[a],arms[b])==("band-lift","cross")
            tags=dict(panel=name,arm=arms[a],reference=arms[b],primary=primary)
            for label,ids in groups(requests,profile):
                outputs["groups"].append(dict(**tags,group=label,**comparison(t,a,b,ids)))
            single=[]
            for q,r in enumerate(requests):
                per=comparison(t,a,b,[q])
                single.append(per)
                outputs["requests"].append(dict(**tags,family=r[1],free="spo"[int(r[2])],
                    left=r[5],right=r[8],answer=r[9],functional=r[10],band_route=profile[q],
                    result=verdict(per),**per))
            for i in range(12):
                left,right=single[2*i:2*i+2]
                outcomes=[verdict(v) for v in (left,right)]
                outputs["directions"].append(dict(**tags,family=requests[2*i][1][:-2],
                    forward=outcomes[0],reverse=outcomes[1],flipped=set(outcomes)=={"win","loss"},
                    ratio_f=left["block_ratio"],ratio_r=right["block_ratio"],
                    delta_f=left["delta"],delta_r=right["delta"]))
            omitted=dropped_pairs(t,a,b,requests,profile)
            outputs["omit"].extend(dict(**tags,**row) for row in omitted)
            # Never remove only one operand order in sensitivity checks.
            eligible=[q for q in range(24) if profile[q]=="drive_matrix"]
            if len(eligible)>=4 and all(q^1 in eligible for q in eligible):
                restricted=dropped_pairs(t,a,b,requests,profile,eligible)
                outputs["matrix_omit"].extend(dict(**tags,**row) for row in restricted)
            if primary:
                full=comparison(t,a,b,range(24))
                bounds={}
                for metric in ("total_ratio","block_ratio"):
                    values=[v[metric] for v in omitted]
                    bounds["omit_min_"+metric]=None if full["block_invalid"] else min(values)
                    bounds["omit_max_"+metric]=None if full["block_invalid"] else max(values)
                outputs["primary"].append(dict(**tags,**full,**bounds))
    for label,n in (("timers",18),("clocks",432),("requests",360),("directions",180),
                    ("omit",180),("primary",1),("balance",72)):
        need(len(outputs[label])==len(runs)*n,"coverage",label)
    for label,rows in outputs.items():
        if not rows:
            need(label=="matrix_omit","empty table",label)
            continue
        write(root/"score"/(label+".tsv"),rows)
    need(not any(r["n"]==16 and r["zeros"] for r in outputs["timers"]),
         "zero block, panel ineligible")
