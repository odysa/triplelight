"""Replay captured counters and answer equivalence, including zero output."""
import csv
import re
from pathlib import Path
from statistics import median

from patterns import cases

ROOT = Path(__file__).resolve().parent
KEYS = list(cases)
GRAPH = "9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557"
SUPPORT = {"P106": (6465182,7906820), "P19": (2760849,3408938)}


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def text(name):
    return (ROOT/name).read_text()


def oracle():
    rows = [line.split() for line in text("oracle.tsv").splitlines()]
    require([k for k,*_ in rows] == KEYS, "HDT roster")
    hashes = text("oracle.sha256").splitlines()
    require(hashes==text("audit.sha256").splitlines()==text("confirm.sha256").splitlines() and len(hashes)==len(KEYS), "decoded rows")
    for key,line in zip(KEYS,hashes):
        require(re.fullmatch(re.escape(key)+r" [a-f0-9]{64}",line),line)
    return {k:(int(n),count,total) for k,n,count,total in rows}


def deltas(lines, paths):
    fields = ("reads", "bytes", "hits", "ranks", "selects")
    require(len(lines)==2*len(paths), lines)
    totals = [0]*len(fields)
    records = iter(lines)
    for path in paths:
        snapshots = []
        for side in ("before","after"):
            line = next(records)
            _,phase,driver,*items = line.split()
            require((phase,driver)==(side,path),line)
            values = dict(item.split("=") for item in items)
            snapshots.append([int(values[k]) for k in fields])
        for i,(start,end) in enumerate(zip(*snapshots)):
            require(0<=start<=end,lines)
            totals[i] += end-start
    return totals


def events(label, mode, data, ref):
    log = text(label+mode+".err")
    require("sha256="+GRAPH in log and "edges=1253567798" in log, mode)
    builds = re.findall(r"^measure \S+/([A-Z0-9]+) \S+/([A-Z0-9]+) rows=\d+ edges=\d+ entries=(\d+) bytes=(\d+) ns=(\d+)$",log,re.M)
    require([(b,r) for b,r,*_ in builds]==[("P106","P31"),("P19","P625")],builds)
    for b,_,n,size,ns in builds:
        require((int(n),int(size))==SUPPORT[b] and int(ns)>0,builds)
    shape=mode.split("-")[1]
    records=iter(data)
    markers=[]
    walks=[]
    pilots=[]
    for line in log.splitlines():
        if line.startswith("guard_io "):
            walks.append(line)
        if line.startswith(("pilot guard=","guard size=","weight probe active","bridge_corrections active")):
            markers.append(line)
        if not line.startswith("decode "):
            continue
        _,name,n,decoder,*_=line.split()
        row=next(records)
        key=row["key"].removeprefix("transfer/")
        size,groups,_=ref[key]
        require(row["key"]==name and n==groups and (int(decoder)>0)==(int(n)>0),row)
        selected=SUPPORT[key.split("-")[0]][0]<=size
        expected=["bridge_corrections active"]
        if shape=="choose":
            expected.append(f"guard size={size} support_scan={str(selected).lower()}")
        if shape=="pilot" and not selected and size>=4096 and size*8>=SUPPORT[key.split("-")[0]][0]:
            require(len(markers)>=2,(key,markers))
            match=re.fullmatch(r"pilot guard=(\d+) groups=4096 original_ns=(\d+) probe_ns=(\d+) select=(true|false)",markers[1])
            require(match is not None,markers)
            guard,base,probe,decision=match.groups()
            selected=int(probe)<int(base)
            require(int(guard)==size and str(selected).lower()==decision and min(int(base),int(probe))>0,markers)
            pilots.append((key,selected,(int(base)+int(probe))/1e6))
            expected.append(markers[1])
        if shape=="hybrid" or (shape in ("choose","pilot") and selected):
            expected.append("weight probe active")
        require(markers==expected,(name,markers,expected))
        if label=="io":
            paths=["existing","probe"] if len(expected)>1 and expected[1].startswith("pilot ") else []
            paths.append("probe" if "weight probe active" in expected else "existing")
            result=" ".join(map(str,(key,shape,*deltas(walks,paths))))
            require(result in text("walks.txt").splitlines(),result)
            print(result)
            walks=[]
        markers=[]
    require(not walks and not markers and next(records,None) is None and "partial=" not in log,mode)
    if label=="io":
        return
    if pilots:
        print(label, "pilot prefix ms",round(sum(t for _,_,t in pilots),3),
              "probe votes",{k:sum(hit for key,hit,_ in pilots if key==k) for k in KEYS if any(p[0]==k for p in pilots)})
    rss,=re.findall(r"(\d+)  maximum resident set size",log)
    build=sum(int(b[-1]) for b in builds)/1e9
    elapsed=sum(int(r["ns"]) for r in data)/1e9
    if len(data)==30:
        times=sorted(int(r["ns"])/1e6 for r in data)
        by_pass=[sum(int(r["ns"]) for r in data if int(r["trial"])==t)/1e9 for t in range(3)]
        print("nearest rank ms",*[round(times[i],2) for i in (14,28,29)],
              "pass seconds",*[round(t,4) for t in by_pass])
    print(label, mode, len(data), "s", round(elapsed,4), "q/s",round(len(data)/elapsed,3),
          "build s",round(build,4),"incl build", round(len(data)/(elapsed+build),3),
          "rss",rss,"peak",max(int(r["peak"]) for r in data))


def verify(label, modes, repeats, ref, answers):
    data=list(csv.DictReader(text(label+".tsv").splitlines(),delimiter="\t"))
    require(len(data)==len(KEYS)*len(modes)*repeats,label)
    times={k:{m:[] for m in modes} for k in KEYS}
    for i,row in enumerate(data):
        request,pos=divmod(i,len(modes))
        t,j=divmod(request,len(KEYS))
        key=KEYS[j]
        mode=modes[(j+t+pos)%len(modes)]
        require((row["key"],row["mode"])==("transfer/"+key,mode),row)
        require((row["trial"],row["pos"])==(str(t),str(pos)),row)
        require(row["state"]=="ok" and int(row["ns"])>0 and 0<int(row["peak"])<=1<<20,row)
        require(row["spill"]=="0" and re.fullmatch(r"\d+:\d+:[0-9a-f]{64}",row["answer"]),row)
        require(row["answer"].split(":")[:2]==list(ref[key][1:]),row)
        if label=="audit":
            answers[key]=row["answer"]
        require(row["answer"]==answers[key],row)
        times[key][mode].append(int(row["ns"])/1e6)
    for m in modes:
        events(label,m,[r for r in data if r["mode"]==m],ref)
    return times


def retrospective(times, drivers):
    costs = {}
    for line in text("walks.txt").splitlines():
        key, shape, reads, size, hits, ranks, selects = line.split()
        costs[key, "decode-"+shape+"-1024"] = (
            int(size), int(hits)+int(reads), int(ranks)+int(selects))
    for index, metric in enumerate(("bytes","lookups","rank+select")):
        misses = {}
        for key in KEYS:
            chosen = min(drivers, key=lambda m: costs[key,m][index])
            best = min(median(times[key][m]) for m in drivers)
            gap = median(times[key][chosen])-best
            if gap:
                misses[key] = gap
        print("retrospective",metric,len(KEYS)-len(misses),round(sum(misses.values()),2),list(misses))


def main():
    ref=oracle()
    answers={}
    verify("audit",["audit-choose-1024"],1,ref,answers)
    require(len(text("walks.txt").splitlines())==3*len(KEYS),"walk count")
    print("case mode reads bytes hits ranks selects")
    verify("io",["decode-control-1024","decode-hybrid-1024","decode-pilot-1024"],1,ref,answers)
    verify("confirm",["audit-pilot-1024"],1,ref,answers)
    modes=["decode-"+m+"-1024" for m in ("control","hybrid","choose")]
    times=verify("compare",modes,3,ref,answers)
    retrospective(times,modes[:2])
    print("case guard-size existing-ms probe-ms choose-ms selected best-median")
    for key in KEYS:
        vals=[median(times[key][m]) for m in modes]
        selected=SUPPORT[key.split("-")[0]][0]<=ref[key][0]
        print(key,ref[key][0],*[round(x,3) for x in vals],
              "probe" if selected else "existing","probe" if vals[1]<vals[0] else "existing")

    modes=["decode-"+m+"-1024" for m in ("choose","pilot","control")]
    times=verify("follow",modes,3,ref,answers)
    print("case choose-ms pilot-ms existing-ms")
    for key in KEYS:
        print(key,*[round(median(times[key][m]),3) for m in modes])


if __name__=="__main__":
    main()
