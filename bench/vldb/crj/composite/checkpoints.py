"""Read-only CRJ audit. Only fixture declarations are imported from the candidate."""
from pathlib import Path
from collections import Counter, defaultdict, deque
from copy import deepcopy
from math import gcd
import gzip
import hashlib
import json
import runpy


def same(left,right):
    return json.dumps(left,sort_keys=True)==json.dumps(right,sort_keys=True)

TOOLS = Path(__file__).resolve().parent
CAPTURE = TOOLS.parents[2] / "results/crj-composite-release-01"
BUNDLE = CAPTURE / "bundle"


def require(ok, label):
    if not ok:
        raise ValueError(label)


def digest(path):
    require(path.stat().st_size < 100000, "large input")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_build():
    receipt = BUNDLE/"receipt.json"
    require(digest(receipt) == "9853e9e185f343042c62d8fc99528b81188eb2ef1b912c6e58539edcb637bf8b", "receipt")
    record = json.loads(receipt.read_text())
    build = CAPTURE/"build.json"
    require(digest(build) == "17d3e91b1cad49af2fafb184eea3fee9034231ca62352ca42f21fa308e164025", "build")
    require(json.loads(build.read_text()) == record["build"], "identity")
    require(digest(BUNDLE/"meters.jsonl.gz")==record["gzip_sha256"], "meter archive")
    require(digest(TOOLS/"workloads.py")=="c306e04150a9f97907325cdf30d833dd5fb0005d0102f5f57840c875aef4a75a", "fixture source")
    require(record["build"]["commit"]=="f783b96cc222797b3076aea66e01b77586b4b284", "revision")
    require(record["build"]["tree"]=="b5b59527849ec8b843008e2bb70ca9dc33a07980", "source tree")
    require(record["build"]["binary_sha256"]=="756dbbce72af3d2fcb6efa09705c57cd62cf75bd8e12640ac589f712e7c31790", "executable identity")
    return record["streams"]


def stream(name, hashes):
    path=(BUNDLE if name=="meters" else TOOLS/"raw")/(name+".jsonl.gz")
    require(path.stat().st_size < 10000, "input size")
    if name != "meters":
        pins = json.loads((TOOLS/"pins.json").read_text())
        require(digest(path)==pins["archives"][path.name]["sha256"], "archive digest")
    sha=hashlib.sha256()
    with gzip.open(path) as f:
        for line in f:
            sha.update(line)
            yield json.loads(line)
    require(sha.hexdigest()==hashes[name], name+" stream")


def historical():
    require(digest(TOOLS/"pins.json")=="c8012c4e9d3b89058edb71e640d807fc0f9429c0fd8cf3d44ea9a941446ecb5b", "fixture pins")
    pins=json.loads((TOOLS/"pins.json").read_text())
    name="release.meters.jsonl.gz"
    source=TOOLS/"raw"/name
    require(digest(source)==pins["archives"][name]["sha256"], "historical meters")
    sha=hashlib.sha256()
    with gzip.open(source) as f:
        for line in f:
            sha.update(line)
            yield json.loads(line)
    require(sha.hexdigest()==pins["profiles"]["release"]["streams"]["meters"],"old meter stream")


def postings(arcs, root, owners):
    """FIFO and negative erasures. A skipped head is a zero-delivery entry."""
    todo=deque([root])
    seen={root}
    while todo:
        x=todo.popleft()
        if x in owners:
            yield (x,None),None,not todo,owners[x]
            continue
        left=None
        for y in sorted(arcs[x]):
            if y not in seen:
                seen.add(y)
                todo.append(y)
            yield (x,left),y,False,None
            left=y
        yield (x,left),None,not todo,None


def physical_graph(job):
    arcs,back=defaultdict(set),defaultdict(set)
    domain=set()
    for a,p,b in job.triples:
        domain.update((a,b))
        if p==8 and job.graph.known:
            s,t=(b,a) if job.inverse else (a,b)
            x,y=(t,s) if job.reverse else (s,t)
            arcs[x].add(y)
            back[y].add(x)
    return arcs,back,domain


def closure(arcs, x):
    todo=list(arcs[x])
    found=set(todo)
    while todo:
        for y in arcs[todo.pop()]-found:
            found.add(y)
            todo.append(y)
    return found


def denominators(job, arcs, opp, roots, p, q):
    """For every cutoff, table of intermediate prefix prices indexed by root and local paid rank."""
    k=p+q
    owners={}
    ordinary={}
    for x in roots:
        ordinary[x]=[(key,y) for key,y,_,skip in postings(arcs,x,owners) if skip is None]
        if x!=job.graph.goal and job.graph.goal not in closure(arcs,x):
            for z in closure(arcs,x)|{x}:
                owners[z]=x
    prices=defaultdict(list)
    cuts=[]
    reached=set()
    for j in range(len(opp)+1):
        if j and opp[j-1][1] is not None:
            reached.add(opp[j-1][1])
        used=set()
        f=0
        for x,word in ordinary.items():
            done=x in reached or j==len(opp)
            prices[x,0].append(k*j+p*f+q*len(used))
            for i,(key,y) in enumerate(word,1):
                if not done:
                    used.add(key)
                    f+=1
                    done=(y==job.graph.goal or (job.meeting and y in reached))
                prices[x,i].append(k*j+p*f+q*len(used))
            prices[x,None].append(k*j+p*f+q*len(used))
        cuts.append((j+f,j+len(used),k*j+p*f+q*len(used)))
    return cuts, {key:min(v) for key,v in prices.items()}


def audit(job, trace, answers, meter, failures=None):
    arcs,back,domain=physical_graph(job)
    g=job.graph.goal
    p,q={"quarter":(1,4),"equal":(1,1),"double":(2,1)}[job.rate]
    k=p+q
    ids=list(dict.fromkeys(job.graph.roots))
    pair=lambda x: [g,x] if job.reverse else [x,g]
    truth={x:g in closure(arcs,x) or (x==g and job.graph.star and g in domain) for x in ids}
    rows=[pair(x)+[i] for i,x in enumerate(job.graph.roots,1) if truth[x]]
    require(same(answers,{"case":job.key,"ok":True,"rows":rows}), "answer bag")
    one="r" if job.reverse else "f"
    other="f" if job.reverse else "r"
    zero=[x for x in ids if (x==g and job.graph.star) or not job.graph.known]
    active=[x for x in ids if x not in zero]
    # Include even a dominated END at a missing predicate to match the full
    # mathematical cutoff inventory. The executable needs no such delivery.
    opp=list(postings(back,g,{}))
    cuts,prices=denominators(job,arcs,opp,active,p,q)
    e,d,opt=map(min,zip(*cuts))
    scores=Counter(jobs=1,cuts=len(cuts),no_active_ends=(len(opp) if not active else 0),incompatible=int(p*e+q*d<opt),opt=opt,rows=len(rows))
    decision=[[0,*pair(x),"zero",truth[x]] for x in zero]
    events=[]
    skipped=[]
    opposite=set()
    owners={}
    keys=set()
    f=r=h=rounds=quotes=early=waived=0
    canceled=synthetic=visits=0
    for x in active:
        arrived=set()
        local=0
        pruned=False

        def verdict(drained=False):
            a=g in arrived
            b=x in opposite
            forward,reverse=(b,a) if job.reverse else (a,b)
            if forward:
                return "forward"
            if reverse:
                return "reverse"
            if drained or r==len(opp):
                return "seal" if drained and pruned else "exhaust"
            if job.meeting and arrived.intersection(opposite):
                return "meet"
            return None

        done=verdict()
        if not done:
            for key,y,drained,owner in postings(arcs,x,owners):
                if owner is not None:
                    pruned=True
                    skipped.append([rounds,*pair(x),key[0],owner,int(not drained)])
                    if drained:
                        done="seal"
                        break
                    continue
                rounds+=1
                debt=p*f+q*len(keys)-k*r
                quote=0<debt<=q and key[1] is None
                quotes+=int(quote)
                next_price=debt+p+q*int(key not in keys)
                steps=one if next_price<k else one+other if next_price==k else other+one
                strict=next_price>k
                early+=int(strict)
                for index,side in enumerate(steps):
                    last=index==len(steps)-1
                    if side==one:
                        visits+=int(key[1] is None)
                        synthetic+=int(key[1]==2**64-1)
                        h+=int(local==0)
                        local+=1
                        f+=1
                        keys.add(key)
                        if y is not None:
                            arrived.add(y)
                        events.append([rounds,*pair(x),side,x,local,y,drained])
                    else:
                        okey,z,final,_=opp[r]
                        synthetic+=int(okey[1]==2**64-1)
                        if z is not None:
                            opposite.add(z)
                        r+=1
                        events.append([rounds,*pair(x),side,g,r,z,final])
                    now=verdict(drained and (side==one or not strict))
                    if strict and not last and now:
                        waived+=1
                        canceled+=int(quote)
                    pending=strict and not last and not now
                    prefix=prices[x,None if now else local]
                    selected=p*f+q*len(keys)
                    excess=selected+k*r-2*prefix
                    require(selected<=prefix,"selected prefix price")
                    require(k*r<=prefix+((k-gcd(p,q)) if pending else 0),"opposite prefix price")
                    scores["checkpoints"]+=1
                    scores["pending"]+=int(pending)
                    scores["midpoint_excess"]+=int(excess>0)
                    if excess>0 and failures is not None:
                        failures.append(dict(job=job.key,root=x,round=rounds,local=local,f=f,u=len(keys),r=r,
                                             rate=job.rate,meeting=job.meeting,surplus=excess,price=selected+k*r,
                                             prefix_opt=prefix,full_opt=opt))
                    if last or strict and now:
                        done=now
                        break
                if done:
                    break
        require(bool(done),"no decision")
        if done in ("exhaust","seal") and x!=g and r!=len(opp):
            for z in arrived|{x}:
                owners.setdefault(z,x)
        decision.append([rounds,*pair(x),done,truth[x]])
    expected={"v":76,"composite_h":h,"skips":skipped,"strategy":job.strategy,
              "plus":not job.graph.star,"inverse":job.inverse,"predicate_known":job.graph.known,
              "pairs":[pair(x) for x in ids],"zero":[[*pair(x),truth[x]] for x in zero],
              "events":events,"decisions":decision}
    for field in expected:
        require(same(trace[field],expected[field]),"trace "+field)
    require(trace.keys()==expected.keys(), "trace fields")
    summary=dict(p=p,q=q,h=h,f=f,u=len(keys),r=r,early=early,waived=waived,quotes=quotes)
    for field,value in summary.items():
        require(same(meter["composite_"+field],value),"meter "+field)
    require(meter["strategy"]==job.strategy and meter["eligible"] and not meter["fallback"]
            and not meter["trace_omitted"] and meter["events"]==f+r and meter["rounds"]==rounds,
            "meter fields")
    require(meter["seeks"]==f+r-synthetic,"synthetic ends")
    require(meter["posting_visits"]==meter["posting_commits"]==visits,"posting openings")
    require(meter["edges"]==sum(ev[6] is not None for ev in events),"edge count")
    require(meter["list_ends"]==sum(ev[6] is None for ev in events),"end count")
    require(p*f+q*len(keys)<=opt and k*r<=opt<=p*f+q*len(keys)+k*r,"final bounds")
    weight=p*f+q*len(keys)+k*r
    scores.update(dict(tight=int(weight==2*opt and opt>0),zero_price=int(opt==0),
                       extra_quote_unit_over=int(weight+quotes>2*opt),
                       extra_canceled_unit_over=int(weight+canceled>2*opt)))
    scores.update(dict(quoted_then_waived=canceled,synthetic=synthetic,visits=visits,rounds=rounds,f=f,u=len(keys),r=r,quotes=quotes,strict=early,
                       waived=waived,skips=len(skipped),cost=p*f+q*len(keys)+k*r))
    return scores

def main():
    hashes=verify_build()
    require(digest(TOOLS/"pins.json")=="c8012c4e9d3b89058edb71e640d807fc0f9429c0fd8cf3d44ea9a941446ecb5b", "fixture pins")
    jobs=runpy.run_path(str(TOOLS/"workloads.py"))["requests"]()
    totals=Counter()
    fees={}
    failures=[]
    tests=set()
    deltas=Counter()
    for job,t,a,m,old in zip(jobs,stream("trace",hashes),stream("answers",hashes),stream("meters",hashes),historical(),strict=True):
        require(m.keys()==old.keys(),"historical meter schema")
        deltas.update(k for k,v in m.items() if not same(v,old[k]))
        try:
            stats=audit(job,t,a,m,failures)
        except Exception:
            print("Failed job",job.key)
            raise
        if stats["extra_quote_unit_over"]:
            fees.setdefault(job.rate,dict(job=job.key,cost=stats["cost"],opt=stats["opt"],
                                          quotes=stats["quotes"],waived=stats["waived"]))
        totals.update(stats)
        def negative(label, mutate):
            if label in tests:
                return
            clone=deepcopy((t,a,m))
            mutate(*clone)
            try:
                audit(job,*clone)
            except ValueError as err:
                require(str(err)==label,"unexpected rejection")
                tests.add(label)
                return
            raise ValueError("accepted "+label)
        if stats["skips"]:
            negative("trace skips",lambda t,a,m:t["skips"][0].__setitem__(4,0))
        if stats["waived"]:
            negative("meter waived",lambda t,a,m:m.update(composite_waived=0))
        if stats["strict"]>stats["waived"]:
            negative("trace events",lambda t,a,m:t["events"].pop())
        if a["rows"]:
            negative("answer bag",lambda t,a,m:a["rows"].pop())
        if stats["quotes"]:
            negative("meter quotes",lambda t,a,m:m.update(composite_quotes=0))
        if job.inverse:
            negative("trace inverse",lambda t,a,m:t.update(inverse=False))
        if "trace plus" not in tests:
            negative("trace plus",lambda t,a,m:t.update(plus=int(t["plus"])))
        if stats["synthetic"]:
            negative("synthetic ends",lambda t,a,m:m.update(seeks=m["events"]))
    require(deltas.keys() <= {"scheduler_ns","probe_ns","peak_bytes","watermark_bytes","union_bytes"},"stable meter drift")
    require(len(tests)==8,"mutations")
    require(totals["jobs"]==432 and totals["cuts"]==14184,"coverage")
    collected=json.loads((CAPTURE/"summary.json").read_text())
    require(collected["status"]=="matched-pinned-receipt","verification status")
    for key,field in [("records","jobs"),("checked_cuts","cuts"),("incompatible","incompatible")]:
        require(collected[key]==totals[field],"run "+field)
    for key,field in [("events","checkpoints"),("output_rows","rows"),("skipped_vertices","skips"),
                      ("composite_early","strict"),("composite_quotes","quotes"),("composite_waived","waived"),
                      ("composite_f","f"),("composite_u","u"),("composite_r","r"),("rounds","rounds")]:
        require(collected["counts"][key]==totals[field],"count "+field)
    for key,field in [("tight","tight"),("free","zero_price"),("cost","cost"),("opt","opt")]:
        require(sum(g[key] for g in collected["groups"].values())==totals[field],"group "+field)
    table={}
    for name in sorted({f["rate"] for f in failures}):
        rows=[f for f in failures if f["rate"]==name]
        table[name]={"count":len(rows),"cases":len(set(f["job"] for f in rows)),
                     "max_surplus":max(f["surplus"] for f in rows),
                     "example":max(rows,key=lambda f:f["price"]/f["prefix_opt"])}
    result={"meter_deltas":dict(deltas),"quote_excess_examples":fees,"independent":dict(totals),"rejected":sorted(tests),"interrupted":table}
    print(json.dumps(result,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
