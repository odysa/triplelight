"""Independent rectangular partition price and complete image reconstruction."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile

from evidence import DUMPS, RESULTS, require
from joint_check import alphabet, width
from ordinal_check import FACTORS, audit_factors
from pivot_check import (PANEL as OLD, census, encode_plane, fixture as previous_fixture, price as single,
                         reassemble as previous_image, vector, visits)
from root_check import GRANT, audit_case, emit, keys
from sparse_check import checksum, entries, full, launch, mask_and_saving, samples
from transport_panel import digest

PIN = "4d3f584eedcdc6f7ed5d279424c97b959dc916a4"
OUT = RESULTS / "multi-a77"
PANEL = (*OLD,"hot-first","hot-last","hot-pair","uniform")
POLICIES = ("off","adaptive","balanced","multi")
ARMS = [(rank,pivot) for rank in ("off","support") for pivot in POLICIES]


def fixture(graph, data):
    if graph in OLD:
        return previous_fixture(graph, data)
    hot = {"hot-first": {0}, "hot-last": {1023}, "hot-pair": {0,1023}, "uniform": set()}[graph]
    return [(s, p, 13*s % 8209) for s in range(12289) for p in sorted(hot | {(s*953) % 1024})]


def choose(hist, rank, policy):
    p, m = len(hist), sum(hist)
    start = single(hist, rank, "off")
    if policy in ("off","adaptive") or p<3:
        result = single(hist,rank,policy if p>=3 else "off")
        return dict(result, depth=int(result["pivot"] is not None), lanes=p-result["half"])

    b = width(p)
    cap = b if policy == "balanced" else (8 if p<=256 else 15)
    prefix = [0]
    for x in hist:
        prefix.append(prefix[-1]+x)
    # Independent objective via explicit per-layer costs and all legal low
    # widths. The first tuple component selects the exact byte minimum.
    cost = lambda levels, mask: sum(vector(m, (mask>>i)&1) for i in range(levels+1))
    before = cost(b,start["mask"]) + 8*bool(start["mask"])
    best = (before, 0, 0, 0, 0, 0, 0)
    for j in range(1,b):
        k = 1<<j
        mask, _ = mask_and_saving(m,k,rank)
        for depth in range(2 if p&(p-1)==0 else 1,cap-j+1):
            lanes = (p-k+(1<<depth)-2)//((1<<depth)-1)
            window = lanes+p-k
            if window > p or width((window+lanes-1)//lanes)!=depth:
                continue
            active,t = min((v-prefix[i],i) for i,v in enumerate(prefix[window:]))
            charge = cost(j,mask)+16+depth*vector(active)
            best = min(best, (charge,-j,depth,t,active,mask,lanes))
    after, inv, d, t, active, mask, lanes = best
    if after >= before:
        return dict(start,depth=0,lanes=0)
    j = -inv
    payload = 8*((j-b)*((m+63)//64)+d*((active+63)//64))
    framing = 16-8*bool(start["mask"])
    return dict(half=1<<j, start=prefix[t], active=active, pivot=t, mask=mask, saving=before-after,
                delta=[payload,after-before-payload-framing,framing], depth=d, lanes=lanes)


def reconstruct(plain, build, labels, choice):
    if choice["depth"]<2:
        return previous_image(plain,build,labels,choice)
    offset = 8*build["projected"]
    m, p = len(labels), build["alphabet"][1]
    pos = offset+24
    for cardinality in build["alphabet"]:
        n, pos = alphabet(plain,pos)
        require(n == cardinality, cardinality)
    mask,t,d = choice["mask"],choice["pivot"],choice["depth"]
    k,r = choice["half"],choice["lanes"]
    j = width(k)
    header = struct.pack("<IHBBII",mask,t,j,d,choice["start"],choice["active"])
    out = bytearray(plain[:offset]+b"TLSUCC21"+header+plain[offset+8:pos])
    if mask&1:
        bits = plain[pos:pos+8*((m+63)//64)]
        out += bits+b"".join(samples(bits))
    else:
        out += plain[pos:pos+vector(m)]
    length = p-k+r
    active = [x-t for x in labels if t<=x<t+length]
    require(len(active) == choice["active"], choice)
    low = [x if x<t else x-p+k if x>=t+length else t+(x-t)%r for x in labels]
    for a in range(j):
        ordered = sorted(low,key=lambda x:x%(1<<a))
        out += encode_plane(ordered,a,bool(mask&(2<<a)))
    # Re-sort original local IDs by (high residue, column), independently
    # of the Rust order, without reusing an earlier packed level.
    for a in range(d):
        local = sorted(active,key=lambda x:((x//r)%(1<<a), x%r))
        out += encode_plane([x//r for x in local],a,False)
    out += plain[pos+(width(p)+1)*vector(m):-8]
    out += checksum(out)
    return out


def record(graph, args):
    rows = fixture(graph,args.data)
    labels,hist = census(rows)
    n,s = len(rows),len({row[0] for row in rows})
    with tempfile.TemporaryDirectory() as tmp, (args.output/f"{graph}.jsonl").open("x") as fp:
        spo,image = (Path(tmp)/name for name in ("rows","image"))
        spo.write_bytes(keys(rows))
        pos = keys(sorted((p,o,s) for s,p,o in rows))
        emit(fp,dict(pin=PIN,graph=graph,builder=digest(args.builder),driver=digest(args.driver),
                     spo=digest(spo),pos=sha256(pos).hexdigest(),hist=hist))
        cases = list(full(rows))
        seen = {}
        for rank,policy in ARMS:
            cmd = [args.builder,"build",str(n),str(s),str(GRANT>>20),"-",spo,image]
            env = dict(TL_SUCCINCT_PIVOT=policy,TL_SUCCINCT_RANK=rank)
            raw, = launch(cmd,pos,env,fp)
            build = json.loads(raw)
            body = image.read_bytes()
            if rank == policy == "off":
                plain = body
            spec = choose(hist,rank,policy)
            check = reconstruct(plain,build,labels,spec)
            sha = digest(image)
            reuse = seen.get(sha)
            emit(fp,dict(rank=rank,policy=policy,build=build,length=len(body),image=sha,
                         reconstructed=sha256(check).hexdigest(),spec=spec,reuse=reuse))
            require(body == check, (graph,rank,policy))
            if rank=="support" and reuse is None:
                visits(args,image,n,cases,fp,dict(TL_SUCCINCT_FOLD_CARRY="both"))
                seen[sha] = policy
            image.unlink()



def audit(graph, folder, data):
    import carry_check
    import pivot_check
    with (folder/f"{graph}.jsonl").open() as fp:
        records = entries(fp)
        header = next(records)
        require(header["graph"]==graph and header["pin"]==PIN,header)
        require(all(len(bytes.fromhex(header[k]))==32 for k in ("spo","pos","builder","driver")),graph)
        hist = header["hist"]
        require(all(type(x) is int and x>0 for x in hist),graph)
        old = queries = None
        if graph in OLD:
            _,old = pivot_check.audit(graph,pivot_check.OUT,data)
            previous,cursors = carry_check.audit(graph,carry_check.OUT,data)
            queries = {"off": previous, "adaptive": cursors["both"]}
            with (pivot_check.OUT/f"{graph}.jsonl").open() as baseline:
                original = json.loads(next(baseline))
                require(all(original[k]==header[k] for k in ("hist","spo","pos")),graph)
        expected = None
        if graph not in DUMPS or data:
            rows = fixture(graph,data)
            require(hist==census(rows)[1] and sha256(keys(rows)).hexdigest()==header["spo"],graph)
            require(sha256(keys(sorted((p,o,s) for s,p,o in rows))).hexdigest()==header["pos"],graph)
            expected = [desc for desc,_ in full(rows)]
        images,seen,tables = {},{},{}
        count = 0
        for rank,policy in ARMS:
            item = next(records)
            require((item["rank"], item["policy"])==(rank,policy),item)
            spec = choose(hist,rank,policy)
            require(item["spec"]==spec,item)
            build = item["build"]
            require(build["groups"]==sum(hist) and build["alphabet"][1]==len(hist),item)
            require(build["grant"]==GRANT and item["length"]==build["total"],item)
            require(build["total"]==sum(build[k] for k in ("payload","navigation","framing","replicas")),item)
            require(item["image"]==item["reconstructed"] and len(bytes.fromhex(item["image"]))==32,item)
            if old and policy in queries:
                former = old[rank,policy][0]
                require(all(item[k]==former[k] for k in ("build","image","length")),item)
            if policy != "off":
                predicted = dict(images[rank,"off"]["build"])
                for field,delta in zip(("payload","navigation","framing"),spec["delta"],strict=True):
                    predicted[field] += delta
                predicted["total"] -= spec["saving"]
                require(build==predicted,item)
                if not spec["depth"]:
                    require(item["image"]==images[rank,"off"]["image"],item)
                previous_arm = POLICIES[POLICIES.index(policy)-1]
                require(item["length"]<=images[rank,previous_arm]["length"],item)
            images[rank,policy] = item
            require(item["reuse"]==seen.get(item["image"]),item)
            if rank=="support":
                if item["reuse"] is None:
                    table = {}
                    descriptions = []
                    for _ in range(3):
                        desc = next(records)
                        descriptions.append(desc)
                        count += audit_case(records,item,desc,table,FACTORS,None)
                    if expected is None:
                        expected = descriptions
                    require(expected==descriptions,graph)
                    audit_factors(table,width(spec["half"]))
                    seen[item["image"]] = policy
                else:
                    table = tables[item["reuse"]]
                if queries and policy in queries:
                    require(table==queries[policy],(graph,policy,"legacy trace changed"))
                tables[policy] = table
        require(next(records,None) is None,graph)
        return images,tables,count


def summarize(data):
    print("checked",sum(v[-1] for v in data.values()))
    for graph,(images,tables,count) in data.items():
        item = images["support","multi"]
        spec = item["spec"]
        dims = width(spec["half"]),spec["depth"],spec["pivot"],spec["lanes"],spec["active"]
        n = item["build"]["distinct"]
        totals = [[tables[policy][order,None,n,"seeded","refund"]["read_bytes"] for policy in POLICIES]
                  for order in ("spo","pso")]
        sizes = [images["support",p]["length"] for p in POLICIES]
        print(graph,count,sizes,dims,totals)
    for policy in ("balanced","multi"):
        for control in ("off","adaptive"):
            worst = (0,None)
            counts = [0,0,0]
            for graph,(_,tables,_) in data.items():
                for key,row in tables[policy].items():
                    if key[-2:]!=("seeded","refund"):
                        continue
                    x,y=tables[control][key]["read_bytes"],row["read_bytes"]
                    counts[1+(y>x)-(y<x)]+=1
                    if y/x>worst[0]:
                        worst=y/x,(graph,key,x,y)
            print(policy,control,counts,worst)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", choices=PANEL)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--builder", type=Path)
    parser.add_argument("--driver", type=Path)
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args()
    if args.builder or args.driver:
        if not (args.builder and args.driver and args.graph):
            parser.error("recording needs one graph and both executables")
        args.output.mkdir(parents=True, exist_ok=True)
        record(args.graph,args)
    graphs = (args.graph,) if args.graph else PANEL
    summarize({g:audit(g,args.output,args.data) for g in graphs})


if __name__ == "__main__":
    main()
