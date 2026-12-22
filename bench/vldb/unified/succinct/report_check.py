"""A85. Charge every retained-plane inverse to paid group reads."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from credit_check import CASES, SHAPES, build_env, material
from evidence import DUMPS, RESULTS, require
from observed_check import OUT as OBSERVED, audit as observed
from root_check import GRANT, emit, keys
from sparse_check import launch
from transport_panel import digest

PIN = "836325c62c22cd868df5f991a8c11c2acbe0c96f"
OUT = RESULTS/"report-a85"
ARMS = ("off","eager","match","quarter")
LIMITS = (1,31,64,128,512,1024,2048,4096,8192,16384,32768,65536)
LAYOUTS = ("off","compose","moved")
OPTIONS = dict(TL_SUCCINCT_FOLD_CARRY="both",TL_SUCCINCT_FOLD_CREDIT="both",
               TL_SUCCINCT_PREFIX_BIND="reserve",TL_SUCCINCT_TERMINAL_GATHER="carry",
               TL_SUCCINCT_ROOT_CREDIT="observe")


def requests(rows):
    pso=sorted((p,s,o) for s,p,o in rows)
    predicates=sorted({p for p,s,o in pso})
    fixed=predicates if len(predicates)<=5 else [predicates[0],predicates[-1]]
    for order,prefix,tape in [("spo",None,rows),("pso",None,pso),
                              *(("pso",p,pso) for p in fixed)]:
        query=tape if prefix is None else [r for r in tape if r[0]==prefix]
        goals=[]
        for limit in (*[k for k in LIMITS if k<len(query)],len(query)):
            wanted=query[:limit]
            goals.append([limit,len({r[:2] for r in wanted}),len({r[order.index("p")] for r in wanted})])
        payload=keys(tape)
        yield dict(order=order,prefix=prefix,hits=len(query),goals=goals,
                   tape=sha256(payload).hexdigest()),payload


def record(graph,args,*,pin=PIN,role=None,packet=None,checkpoint=None,allowance=None):
    rows=material(graph,args.data)
    n,s=len(rows),len({r[0] for r in rows})
    with tempfile.TemporaryDirectory() as tmp,(args.output/f"{graph}.jsonl").open("x") as fp:
        ids,image=Path(tmp)/"rows",Path(tmp)/"image"
        ids.write_bytes(keys(rows))
        pos=keys(sorted((p,o,s) for s,p,o in rows))
        tag={} if role is None else {"role":role}
        query=OPTIONS if role is None else dict(OPTIONS,TL_SUCCINCT_ROLE=role)
        if packet is not None:
            tag["packet"]=packet
            query=dict(query,TL_SUCCINCT_PACKET=packet)
        if checkpoint is not None:
            tag["checkpoint"]=checkpoint
            query=dict(query,TL_SUCCINCT_CHECKPOINT=checkpoint)
        if allowance is not None:
            tag["allowance"]=allowance
            query=dict(query,TL_SUCCINCT_QUERY_BYTES=str(allowance))
        emit(fp,dict(**tag,pin=pin,graph=graph,edges=n,source=digest(ids),
                     unsigned=digest(args.unsigned),moved=digest(args.moved),
                     driver=digest(args.driver)))
        cases=list(requests(rows))
        for mode in LAYOUTS:
            if mode=="moved":
                source="staged"
                config=build_env(graph)
                launch([args.moved,f"@{ids}",str(n),"1","build",image],b"",config,fp)
            else:
                source="seeded"
                config=dict(TL_SUCCINCT_RANK="support",TL_SUCCINCT_PIVOT="multi",
                            TL_SUCCINCT_TERMINAL=mode)
                cmd=[args.unsigned,"build",str(n),str(s),str(GRANT>>20),"-",ids,image]
                launch(cmd,pos,config,fp)
            emit(fp,dict(mode=mode,source=source,config=config,image=digest(image),
                         length=image.stat().st_size))
            for desc,payload in cases:
                emit(fp,desc)
                fixed="*" if desc["prefix"] is None else str(desc["prefix"])
                limits=",".join(str(g[0]) for g in desc["goals"])
                cmd=[args.driver,source,desc["order"],image,str(n),str(GRANT),fixed,limits,"full"]
                for raw in launch(cmd,payload,query,fp):
                    emit(fp,json.loads(raw))
            image.unlink()


def check(row,base,goal,cap,*,checkpoint=None):
    require((row["limit"],row["groups"],row["predicates"])==tuple(goal),row)
    require(row["rows"]==goal[0] and row["pass"]==row["cpu_ns"]==row["wall_ns"]==0,row)
    t=row["trace"]
    require(len(t)==28 and t[8]==row["groups"] and t[7]<=cap,row)
    q,paid,rent,max_row,peak,held,n,used,delivered,denied,pending,billed=row["offer"]
    require(all(type(x)is int and x>=0 for x in (*row["offer"],*t,row["reads"])),row)
    require(q>=paid and peak>=held>=4*n and max_row<=rent<=base["reads"],row)
    require(denied<=1 and pending<=t[16] and billed+used<=row["groups"],row)
    extra = 0
    if checkpoint is not None:
        require(checkpoint in ("callback","remaining","fit"),checkpoint)
        calls,accepted,skip,group=row["events"]
        require(all(type(x)is int and x>=0 for x in row["events"]),row)
        require(accepted<=calls<=accepted+1 and accepted+delivered<=row["rows"],row)
        require(skip<=accepted and (not skip or used),row)
        if row["buy"] in ("match","quarter"):
            require(max_row<=group<=rent,row)
        else:
            require(not any(row["events"]),row)
        extra = int(skip>0)
    else:
        require("events" not in row,row)
    if checkpoint in ("remaining","fit"):
        state,first,end,maximum,count,upper,floor,active,kept=row["range"]
        require(all(type(x)is int and x>=0 for x in row["range"]),row)
        require(state in (0,1,2),row)
        if state==1:
            require(row["buy"] in ("match","quarter") and used and not denied,row)
            require(first<end<=n and end-first<=count<=maximum<n,row)
            require(paid<=upper<=floor<=q,row)
            require(kept==4*count<=held and 8*count<=active<=peak,row)
            require(row["sorted"]>=count,row)
            held,peak=kept,active
        elif state==2:
            require(end==first+1 and not any(row["range"][3:]),row)
            require(row["buy"] in ("match","quarter") and not used and not denied,row)
        else:
            require(not any(row["range"]),row)
    else:
        require("range" not in row,row)
    require(paid+rent<=row["reads"] and used<=delivered+1+extra,row)
    require(delivered<=row["rows"] and used<=n,row)
    require(row["reads"]<=base["reads"]+paid,row)
    mode=row["buy"]
    if mode=="off":
        require(not any(row["offer"]),row)
    if not used:
        require(not paid and not delivered and not pending,row)
        require(all(row[k]==base[k] for k in ("reads","sorted","buffered","trace")),row)
    else:
        require(not denied and 0<held<=peak<=t[7] and pending==t[16]-t[17],row)
        if mode=="eager":
            require(rent==0 and billed==0,row)
        else:
            factor={"match":1,"quarter":4}[mode]
            require(factor*q<=rent<=factor*q+max_row,row)
            require(factor*row["reads"]<=(factor+1)*base["reads"],row)


def moved_reference(graph):
    folder=RESULTS/"credit-a69"
    info=json.loads((folder/f"{graph}.json").read_text())
    with (folder/f"{graph}.csv").open() as fp:
        records={int(r["slot"]):r for r in csv.DictReader(fp) if r["window"]=="refund"}
    return info,records


def audit(graph,folder,data=None,*,pin=PIN,role=None,packet=None,checkpoint=None,allowance=None):
    info,previous=moved_reference(graph)
    root,prior=(None,None)
    if graph in DUMPS:
        root,_,prior,_=observed(graph,OBSERVED)
    sources=None
    if graph not in DUMPS or data:
        sources=[r for r,_ in requests(material(graph,data))]
    visits={}
    with (folder/f"{graph}.jsonl").open() as fp:
        stream=map(json.loads,fp)
        h=next(stream)
        require((h["pin"],h["graph"],h["edges"],h["source"])==
                (pin,graph,info["edges"],info["inputs"]),h)
        require(h.get("role")==role and h.get("packet")==packet and h.get("checkpoint")==checkpoint,h)
        require(h.get("allowance")==allowance,h)
        require(all(len(bytes.fromhex(h[k]))==32 for k in ("driver","unsigned","moved")),h)
        descriptions=[]
        for mode in LAYOUTS:
            image=next(stream)
            signed=mode=="moved"
            src="staged" if signed else "seeded"
            require((image["mode"],image["source"])==(mode,src),image)
            require(len(bytes.fromhex(image["image"]))==32,image)
            if signed:
                require((image["config"],image["image"],image["length"])==
                        (info["build"],info["image"],info["bytes"]),image)
            elif root:
                require(image["image"]==root[mode]["image"],image)
            if mode==LAYOUTS[0]:
                # The graph determines the number of fixed scopes.
                with (folder/f"{graph}.jsonl").open() as scan:
                    descriptions=[r for r in map(json.loads,scan) if "goals" in r]
                require(len(descriptions)%len(LAYOUTS)==0,graph)
                descriptions=descriptions[:len(descriptions)//len(LAYOUTS)]
                if sources is not None:require(sources==descriptions,graph)
                require(3<=len(descriptions)<=7,graph)
                require([(d["order"],d["prefix"]) for d in descriptions[:2]]==
                        [("spo",None),("pso",None)],graph)
                require(descriptions[0]["tape"]==h["source"],graph)
                require(all(d["hits"]==h["edges"] for d in descriptions[:2]),graph)
                fixed=[d["prefix"] for d in descriptions[2:]]
                require(fixed==sorted(set(fixed)) and None not in fixed,graph)
                require(all(d["order"]=="pso" and d["tape"]==descriptions[1]["tape"]
                            for d in descriptions[1:]),graph)
                for d in descriptions:
                    wanted=[k for k in LIMITS if k<d["hits"]]+[d["hits"]]
                    require([a[0] for a in d["goals"]]==wanted,d)
            for desc in descriptions:
                require(next(stream)==desc,desc)
                order,prefix=desc["order"],desc["prefix"]
                receipt=next(stream)
                require((receipt["order"],receipt["source"],receipt["image"],receipt["matches"])==
                        (order,src,image["length"],desc["hits"]),receipt)
                cap=GRANT-(3<<20)-32*desc["hits"]-(1+int(signed))*image["length"]
                if allowance is not None:
                    require(type(allowance) is int and 0<allowance<=cap,receipt)
                    cap=allowance
                require(receipt["scratch"]==cap and receipt["grant"]==GRANT,receipt)
                for goal in desc["goals"]:
                    for window in (("refund",) if signed else ("off","refund")):
                        key=(mode,order,prefix,goal[0],window)
                        require(key not in visits,key)
                        batch={}
                        for policy in ARMS:
                            row=next(stream)
                            require(row["window"]==window and row["buy"]==policy,row)
                            batch[policy]=row
                            check(row,batch["off"],goal,cap,checkpoint=checkpoint)
                        visits[key]=batch
                        for policy in ("match","quarter"):
                            x,y=batch["eager"]["offer"],batch[policy]["offer"]
                            require((x[0],x[4:7])==(y[0],y[4:7]),key)
                            if y[7]:
                                if checkpoint in ("remaining","fit") and batch[policy]["range"][0]==1:
                                    upper,floor=batch[policy]["range"][5:7]
                                    require(y[1]<=upper<=floor,key)
                                    if x[7]:
                                        require(floor<=x[1],key)
                                    else:
                                        # A smaller reservation can fit a cap that excludes
                                        # the whole inverse. The uncapped control must also
                                        # be checked by the fit study.
                                        require(checkpoint=="fit" and allowance and x[9],key)
                                else:
                                    require(x[7] and x[1]==y[1],key)
                        if prior and not signed and role is None:
                            old=prior[mode].get((order,prefix,goal[0],src,window))
                            if old:require(old["read_bytes"]==batch["off"]["reads"],(key,old,batch["off"]))
            if signed and role is None:
                for i,(ordinal,limit) in enumerate(CASES):
                    order="spo" if ordinal==0 else "pso"
                    prefix=descriptions[-1]["prefix"] if limit=="last" else None
                    n=int(previous[i]["rows"])
                    key=(mode,order,prefix,n,"refund")
                    require(visits[key]["off"]["reads"]==int(previous[i]["read_bytes"]),key)
        require(next(stream,None) is None,"excess evidence")
    return visits


def summary(graph,visits):
    print(graph,len(visits)*len(ARMS),"checks")
    for mode in LAYOUTS:
        counts=[0]*3
        worst=(1,None)
        for key,arms in visits.items():
            if key[0]!=mode or key[4]!="refund":continue
            x,y=arms["off"]["reads"],arms["match"]["reads"]
            counts[1+(y>x)-(y<x)]+=1
            if x and y/x>worst[0]:worst=(y/x,key)
        print(graph,mode,"matched",counts,worst)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph",choices=SHAPES)
    for k in ("data","output","unsigned","moved","driver"):
        parser.add_argument("--"+k,type=Path)
    args=parser.parse_args()
    if args.output:
        if not all((args.data,args.unsigned,args.moved,args.driver)):parser.error("missing workers")
        args.output.mkdir(exist_ok=True)
    for graph in (args.graph,) if args.graph else SHAPES:
        if args.output:record(graph,args)
        summary(graph,audit(graph,args.output or OUT,args.data))
