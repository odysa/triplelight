"""Verify the V5 worker transcript and publish ordered pages and numeric witnesses."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import subprocess
import sys


HERE=Path(__file__).resolve().parent
TOTAL={"155":3798059560441,"158":368869491}
EDGES=(8531447,3127958)
IRI=("http://www.wikidata.org/prop/direct/P106","http://www.wikidata.org/prop/direct/P279")
GRAPH=1253567798
PIN="4caa878aa210b6646ea15f329fc5373fa186128f57670386b5ba360ac2236bca"
FIXED=[dict(id=k,limit=127,offset=start) for k,n in TOTAL.items()
       for start in (0,n//2,n-127,n-17,n+29)]


def need(ok,message):
    if not ok:
        raise ValueError(message)


def wire(value):
    return (json.dumps(value,ensure_ascii=True,sort_keys=True,allow_nan=False,
                       separators=(",",":"))+"\n").encode("ascii")


def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        while True:
            data=f.read(1<<20)
            if not data:
                break
            h.update(data)
    return h.hexdigest()


def save(path, value):
    with path.open("xb") as f:
        f.write(wire(value))


def unique(pairs):
    d=dict(pairs)
    need(len(d)==len(pairs),"duplicate JSON key")
    return d


def cases(raw,wraps):
    need(len(raw)<=16384,"oversized cases")
    seq=json.loads(raw.decode("ascii"),object_pairs_hook=unique)
    need(type(seq) is list and 1<=len(seq)<=64,"batch size")
    for q in seq:
        need(type(q) is dict and set(q)=={"id","offset","limit"} and
             q["id"] in TOTAL and type(q["offset"]) is int and 0<=q["offset"]<1<<63 and
             type(q["limit"]) is int and 1<=q["limit"]<=128,"invalid request")
    if wraps:
        need(seq==FIXED,"wrap enrollment requires the fixed panel")
    return seq


def request(seq):
    return "".join(f"{q['id']}\t{q['offset']}\t{q['limit']}\n" for q in seq).encode("ascii")


def uint(s):
    need(re.fullmatch(r"0|[1-9][0-9]{0,38}",s) and int(s)<1<<128,"invalid unsigned integer")
    return int(s)


def fields(data):
    need(data.endswith(b"\n") and len(data)<=64<<20, "invalid transcript length")
    lines=iter(data[:-1].decode("utf8").split("\n"))

    def pop(key,count,numeric=True):
        parts=next(lines,"").split("\t")
        need(parts[0]==key and len(parts)==count+1,"expected record "+key)
        return list(map(uint,parts[1:])) if numeric else parts[1:]
    return pop,lines


def header(pop,seq,wraps):
    version,graph,p,q,cache=pop("B",5)
    need(version==1 and graph==GRAPH and cache==64 and (p>>60)==(q>>60)==1 and p<q,"header")
    predicates=(p,q)
    relations=[]
    for predicate,n in zip(predicates,EDGES):
        row=pop("A",8,False)
        key,length,groups,degree,capacity,other=map(uint,row[:6])
        need((key,length)==(predicate,n) and 1<=groups<=n and 1<=degree<=n and groups*degree>=n
             and 0<=other<=n and 12*n<=capacity<1<<32,"predicate metadata")
        need(all(re.fullmatch("[a-f0-9]{64}",v) for v in row[6:]),"stream digest")
        relations.append(dict(predicate=key,edges=n,centers=groups,max_degree=degree,arrays=capacity,
                              non_iri_edges=other,pso_sha256=row[6],pos_sha256=row[7]))
    left,right,shared,links=pop("J",4)
    need([left,right]==list(TOTAL.values()) and 1<=shared<=min(d["centers"] for d in relations)
         and links==4*sum(d["centers"] for d in relations),"degree product or links")
    out=list(seq)
    boundaries=[]
    for k,n in TOTAL.items():
        for side in range(2):
            a,s,offset=pop("W",3,False)
            need(a==k and uint(s)==side,"orientation sequence")
            if offset=="-":
                need(not wraps,"requested wrap not found")
                continue
            start=uint(offset)
            need(start+3>=n//2 and start+127<=n,"not a deep full wrap")
            block=dict(id=k,limit=127,offset=start)
            if wraps and block not in out:
                out.append(block)
            boundaries.append(dict(**block,page_first=side))
    for i,c in enumerate(out):
        need(pop("C",4)==[i,int(c["id"]),c["offset"],c["limit"]],"different enrollment")
    meta=dict(triples=graph,totals=TOTAL,relations=relations,shared_centers=shared,link_bytes=links,
              cache_mib=cache,boundaries=boundaries)
    return predicates,out,meta


def terms(lines):
    # T records have variable count. V is the following fixed-size summary.
    found={}
    previous=(-1,b"")
    for line in lines:
        row=line.split("\t")
        if row[0]=="V":
            need(len(row)==4,"verification metadata")
            n,a,d=map(uint,row[1:])
            need(n==len(found),"term count")
            return found,a,d
        need(len(row)==3 and row[0]=="T","invalid dictionary record")
        idx=uint(row[1])
        val=row[2]
        spelling=f"<{val}>".encode("utf8")
        need(idx>>60==1 and idx>previous[0] and spelling>previous[1] and len(spelling)<=4098 and
             re.match(r"[A-Za-z][A-Za-z0-9+.-]*:",val) and
             not re.search(r'[\x00-\x20<>"{}|^\\\x60\x7f]',val),"IRI spelling or order")
        found[idx]=val
        previous=(idx,spelling)
    raise ValueError("missing verification block")


def fixed(table,key,value):
    need(table.setdefault(key,value)==value,"inconsistent rank address")


def ordered(table):
    by_pred={}
    for (pred,address),pair in sorted(table.items()):
        need(pred not in by_pred or by_pred[pred]<pair,"address order disagrees with sorted key")
        by_pred[pred]=pair


def parse(raw,seq,wraps):
    pop,lines=fields(raw)
    predicates,expanded,stats=header(pop,seq,wraps)
    names,n_addr,n_degrees=terms(lines)
    need(tuple(names[k] for k in predicates)==IRI,"predicate mismatch")
    pso,pos,tail,seen={},{},{},{}
    pairs,degrees=set(),set()
    used=set(predicates)
    lexical,numeric=[],[]
    total_rows=0
    for i,c in enumerate(expanded):
        key=c["id"]
        q=int(key=="158")
        size=min(c["limit"],max(0,TOTAL[key]-c["offset"]))
        final=dict(**c,total=TOTAL[key],pages=[])
        ids=dict(**c,total=TOTAL[key],pages=[])
        for first in range(2):
            rows,values,witness=[],[],[]
            outer,inner=q*first,q*(1-first)
            for j in range(size):
                a,b,l,x,y,z,ord0,begin,degree,local=pop("R",10)
                rank=c["offset"]+j
                need((a,b,l)==(i,first,j) and ord0<EDGES[outer] and 0<=local<degree and
                     begin+degree<=EDGES[inner] and local<=rank,"row index or physical rank")
                s,t=(x,z) if first==0 else (z,x)
                need(degree<=stats["relations"][inner]["max_degree"],"invalid degree")
                fixed(pso,(outer,ord0),(s,y))
                fixed(pos,(inner,begin+local),(y,t))
                fixed(tail,(inner,y),(begin,degree))
                fixed(seen,(key,first,rank),(ord0,begin,degree,local,x,y,z))
                pairs.update([(0,x,y),(q,z,y)])
                degrees.add((inner,y,degree))
                used.update((x,y,z))
                values.append([x,y,z])
                rows.append([names[x],names[y],names[z]])
                witness.append([ord0,begin,degree,local])
            for offset in range(1,size):
                prev,cur=witness[offset-1:offset+1]
                if prev[3]+1==prev[2]:
                    need(cur[0]>prev[0] and cur[3]==0,"missing outer transition")
                else:
                    need(cur[:3]==prev[:3] and cur[3]==prev[3]+1,"wrong inner continuation")
            if wraps and dict(**c,page_first=first) in stats["boundaries"]:
                need(witness[0][3]+3==witness[0][2] and witness[3][3]==0 and
                     witness[3][0]>witness[0][0],"wrap does not cross after three rows")
            total_rows+=size
            final["pages"].append(dict(page_first=first,rows=rows))
            ids["pages"].append(dict(page_first=first,rows=values,witness=witness))
        if key=="155":
            need([r[::-1] for r in ids["pages"][0]["rows"]]==ids["pages"][1]["rows"] and
                 ids["pages"][0]["witness"]==ids["pages"][1]["witness"],"self-star asymmetry")
        lexical.append(final)
        numeric.append(ids)
    ordered(pso)
    ordered(pos)
    need(used==set(names) and n_addr==len(pairs) and n_degrees==len(degrees),"unverified terms or edges")
    count,returned,arrays,output=pop("Z",4)
    need((count,returned)==(len(expanded),total_rows) and next(lines,None) is None,"footer")
    need(arrays==sum(t["arrays"] for t in stats["relations"])+stats["link_bytes"] and
         output>=returned*24,"allocation accounting")
    stats.update(terms=len(names),verified_edges=n_addr,verified_degrees=n_degrees,
                 arrays_bytes=arrays,hit_capacity_bytes=output,cases=count,projected_rows=returned)
    return {"expanded.json":expanded,"pages.json":lexical,"ids.json":numeric,"stats.json":stats}


def stamp(path):
    need(path.is_file() and path.resolve(strict=True)==path,"expected direct regular file "+path.name)
    s=path.stat()
    return [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns]


def snapshot(store,full):
    path=HERE/"graph.json"
    need(digest(path)==PIN,"graph pin")
    manifest=json.loads(path.read_bytes())
    files=manifest["files"]
    need({p.name for p in store.iterdir()}==set(files),"unexpected snapshot inventory")
    stamps={}
    hashes={}
    for name,ref in files.items():
        item=store/name
        before=stamp(item)
        need(before[2]==ref["size"],"wrong file size "+name)
        if name in ("spo","pso","pos","osp"):
            with item.open("rb") as f:
                header=f.read(24)
                need(header==b"RDFIDX05"+GRAPH.to_bytes(8,"little")+(256).to_bytes(8,"little"),
                     "unexpected V5 header "+name)
        if full or name=="MANIFEST":
            hashes[name]=digest(item)
            need(hashes[name]==ref["sha256"],"different "+name)
        need(before==stamp(item),"unstable file "+name)
        stamps[name]=before
    return stamps,hashes


def run(a):
    binary=a.binary.resolve(strict=True)
    src=a.cases.resolve(strict=True)
    store=a.store.resolve(strict=True)
    out=a.output.resolve()
    need(not out.is_relative_to(store) and not out.is_relative_to(HERE),"separate output")
    need(0<a.timeout<=7200,"timeout out of range")
    need(src.stat().st_size<=16384,"cases oversized")
    raw=src.read_bytes()
    seq=cases(raw,a.wraps)
    out.mkdir(mode=0o700)
    proc={"version":"v5-rank-proof-01","ok":False}
    try:
        exe_stamp=stamp(binary)
        exe_sha=digest(binary)
        if a.binary_sha:
            need(a.binary_sha==exe_sha,"binary pin mismatch")
        inv,sha=snapshot(store,a.full_hash)
        req=request(seq)
        argv=[str(binary),str(store)]+(["--wraps"] if a.wraps else [])
        work=out/"scratch"
        work.mkdir(mode=0o700)
        env=dict(PATH="/usr/bin:/bin",TMPDIR=str(work),TRIPLELIGHT_SCRATCH_DIR=str(work),
                 RAYON_NUM_THREADS="1",LC_ALL="C",LANG="C",TZ="UTC")
        plan=dict(argv=argv,env=env,cases_sha256=hashlib.sha256(raw).hexdigest(),cases=seq,
                  sha256=sha,inventory=inv,worker=exe_sha,worker_stamp=exe_stamp,timeout=a.timeout,
                  source=digest(Path(__file__).resolve()),registration=PIN)
        save(out/"launch.json",plan)
        (out/"input.tsv").write_bytes(req)
        proc["launch"]=digest(out/"launch.json")
        with (out/"raw.tsv").open("xb") as stdout,(out/"worker.stderr").open("xb") as stderr:
            result=subprocess.run(argv,cwd=work,env=env,input=req,stdout=stdout,stderr=stderr,
                                  timeout=a.timeout,check=False)
        proc["exit"]=result.returncode
        units=1 if sys.platform=="darwin" else 1024
        proc["child_peak_rss_bytes"]=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss*units
        need(result.returncode==0,"worker failed, see worker.stderr")
        need(not any(work.iterdir()) and (out/"worker.stderr").stat().st_size==0,"unexpected worker output")
        need(stamp(binary)==exe_stamp and digest(binary)==exe_sha,"worker drift")
        need(snapshot(store,False)[0]==inv,"snapshot drift")
        need(src.read_bytes()==raw,"input drift")
        need((out/"raw.tsv").stat().st_size<=64<<20,"worker output exceeded bound")
        outputs=parse((out/"raw.tsv").read_bytes(),seq,a.wraps)
        for name,obj in outputs.items():
            save(out/name,obj)
        proc["ok"]=True
        print("cases",len(outputs["expanded.json"]),"projected rows",outputs["stats.json"]["projected_rows"],
              "peak RSS bytes",proc["child_peak_rss_bytes"])
    except Exception as exc:
        proc["error"]=type(exc).__name__+" "+str(exc)[:500]
        raise
    finally:
        proc["files"]={f.name:digest(f) for f in sorted(out.iterdir()) if f.is_file()}
        save(out/"receipt.json",proc)
        for name in ("expanded.json","pages.json","ids.json","stats.json","receipt.json"):
            if (out/name).is_file():
                print(digest(out/name),name)


if __name__=="__main__":
    os.umask(0o077)
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ("binary","store","cases","output"):
        cli.add_argument(key,type=Path)
    cli.add_argument("--wraps",action="store_true")
    cli.add_argument("--binary-sha")
    cli.add_argument("--timeout",type=int,default=900)
    cli.add_argument("--full-hash",action="store_true",help="also hash all snapshot files before opening")
    run(cli.parse_args())
