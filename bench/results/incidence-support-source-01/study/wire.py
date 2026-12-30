"""Fixed-width stream commitments and independently checked endpoint statistics."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
from struct import Struct

MODES = ("s", "o", "dual")
ROLES = {"s": ("s",), "o": ("o",), "dual": ("s","o")}
WIDTH = {"s":16, "o":16, "dual":24}
REAL = dict(predicates=8604, triples=1253567798, s=825288511, o=369686747)
HISTORICAL = {"s": (92498623,1247334109), "o": (305877616,540114549)}
ENDPOINTS = 364795285
BLOCK = 3 << 20
INTERVAL = 32*BLOCK
MAXERR = 1 << 20


def need(ok, message):
    if not ok:
        raise ValueError(message)


def hash_arg(x):
    need(type(x) is str and len(x)==64 and all(a in "0123456789abcdef" for a in x),
         "expected lowercase SHA-256")
    return x


def decimal(x):
    need(x.isascii() and x.isdigit() and 1<=len(x)<=39, "unsigned decimal")
    v = int(x)
    need(str(v)==x and v < 1<<64, "noncanonical integer")
    return v


def bounds(mode, facts):
    if mode=="dual":
        upper = facts["s"]+facts["o"]
        if facts==REAL:
            lower = max(facts[s]+ENDPOINTS-HISTORICAL[s][0] for s in ("s","o"))
            return lower,upper
        return max(facts["s"],facts["o"]),upper
    return facts[mode], facts[mode]


class Commit:
    """One SHA-256 pass. A digest snapshot every 96 MiB localizes disagreement."""
    def __init__(self):
        self.n = 0
        self.h = sha256()
        self.prefixes = []

    def consume(self, source, max_bytes):
        # Reader is blocking. A short result need not mark EOF.
        buf = bytearray(min(BLOCK,max_bytes+1))
        view = memoryview(buf)
        while True:
            part = min(len(buf), INTERVAL-self.n%INTERVAL, max_bytes+1-self.n)
            got = source.readinto(view[:part])
            if not got:
                return
            self.h.update(view[:got])
            self.n += got
            need(self.n <= max_bytes, "stdout limit")
            if self.n%INTERVAL == 0:
                self.prefixes.append(self.h.hexdigest())

    def record(self):
        return dict(bytes=self.n,sha256=self.h.hexdigest(),prefixes=self.prefixes)


def fingerprint(data):
    stream = Commit()
    stream.consume(BytesIO(data),len(data))
    return stream.record()


def commitment(stream, n):
    need(set(stream)=={"bytes","sha256","prefixes"} and type(stream["bytes"]) is int and
         stream["bytes"]==n and type(stream["prefixes"]) is list, "stream extent")
    need(len(stream["prefixes"])==n//INTERVAL, "prefix count")
    for item in [stream["sha256"], *stream["prefixes"]]:
        hash_arg(item)
    if n and n%INTERVAL==0:
        need(stream["prefixes"][-1]==stream["sha256"], "last prefix")


def tiny_truth(data):
    # The two projections must agree with the literal degree map in
    # identical unsigned numeric order, including terms at u64 boundaries.
    edges = list(Struct("<QQII").iter_unpack(data["dual"]))
    need(edges and all(s or o for _,_,s,o in edges), "dual zero")
    need(all(a[:2]<b[:2] for a,b in zip(edges,edges[1:])), "dual order")
    sides = {}
    for side, field in (("s",2),("o",3)):
        picked = [(row[0],row[1],row[field]) for row in edges if row[field]]
        pairs = [(x,p) for x,p,_ in picked]
        need(pairs==list(Struct("<QQ").iter_unpack(data[side])), "side projection")
        degree = Counter()
        fan = Counter(x for x,p in pairs)
        for x,p,d in picked:
            degree[p] += d
        stats = (len(degree),sum(degree.values()),len(fan),len(pairs),
                 sum(d for x,p,d in picked if fan[x]>1),max(fan.values()))
        sides[side] = stats
        if side=="s":
            left = degree
        else:
            need(degree==left, "per-predicate totals")
    p,n = sides["s"][:2]
    return dict(predicates=p,triples=n,s=sides["s"][3],o=sides["o"][3]), sides


def role(values, side, facts):
    p,n,k,r,t,m = values
    need((p,n,r)==(facts["predicates"],facts["triples"],facts[side]), "role identity")
    need(1<=k<=r<=n and 1<=m<=min(p,r-k+1) and t<=n, "role bounds")
    if facts==REAL:
        need((k,t)==HISTORICAL[side],"historical key and shared-tail counts")
    if m==1:
        need(k==r and t==0, "unshared role")
    else:
        x = r-k
        lower = max((x+m-2)//(m-1),k-(n-t))
        upper = min(k,x-m+2,t-x)
        if t<n:
            upper = min(upper,k-1)
        need(lower<=upper, "impossible shared mass")
    return dict(predicates=p,triples=n,keys=k,pairs=r,shared_triples=t,max_fanout=m)


def integer_row(row, prefix, names):
    cols = names.split()
    need(row[:len(prefix)]==list(prefix) and len(row)==len(cols)+len(prefix),"wrong record")
    return dict(zip(cols,map(decimal,row[len(prefix):]),strict=True))


def parse(arm, mode, stderr, stream, facts):
    need(stderr.endswith(b"\n") and b"\r" not in stderr and len(stderr)<=MAXERR,"stderr framing")
    lines = [line.split("\t") for line in stderr.decode("ascii").split("\n")[:-1]]
    sides = {}
    for side in ROLES[mode]:
        need(lines and len(lines[0])==8 and lines[0][:2]==["role",side],"role order")
        sides[side] = role(tuple(map(decimal,lines.pop(0)[2:])),side,facts)
    need(lines,"missing wire")
    row = integer_row(lines.pop(0),("wire",mode),"records bytes")
    low,high = bounds(mode,facts)
    need(low<=row["records"]<=high and row["bytes"]==row["records"]*WIDTH[mode],"wire extent")
    commitment(stream,row["bytes"])
    if arm=="seg":
        info = reference(lines,mode,facts)
    else:
        need(arm=="coarse","unknown decoder")
        info = candidate(lines,mode,facts,sides,row)
    return dict(roles=sides,wire=row,accounting=info,stream=stream)


def reference(lines,mode,f):
    need(len(lines)==1, "oracle record count")
    m = integer_row(lines[0],("heap",),"frames max_live_rows peak_requested_payload_bytes S E O")
    need(m["frames"]==m["max_live_rows"]==f["predicates"] and
         0<m["peak_requested_payload_bytes"]<350<<20,"oracle heap")
    need(m["S"]==(f["triples"] if mode!="o" else 0) and
         m["E"]==m["O"]==(f["o"] if mode!="s" else 0),"oracle decode")
    return m


def paired(a,b):
    need(a["roles"]==b["roles"] and a["wire"]==b["wire"],"different reported counts")
    left,right = a["stream"], b["stream"]
    for i,(x,y) in enumerate(zip(left["prefixes"],right["prefixes"],strict=True)):
        need(x==y, f"first unequal prefix ending at byte {(i+1)*INTERVAL}")
    need(left==right,"final digest mismatch")


def reconcile(records,facts):
    for mode in MODES:
        paired(records["seg",mode],records["coarse",mode])
    dual = records["coarse","dual"]
    for side in ("s","o"):
        single = records["coarse",side]
        need(single["roles"][side]==dual["roles"][side],"dual marginal mismatch")
        need(single["accounting"][side]==dual["accounting"][side],"dual cost drift")
    union = dual["wire"]["records"]
    overlap = facts["s"]+facts["o"]-union
    return dict(roles=dual["roles"],union=union,intersection=overlap,
                s_only=facts["s"]-overlap,o_only=facts["o"]-overlap,
                verified_sha256={m:records["seg",m]["stream"]["sha256"] for m in MODES})


PLANS = ("fixed","gap","adaptive","book","degree","locator","tile","drop8")


def gamma(n):
    return 2*n.bit_length()-1


def price(row,side,plan):
    d = integer_row(row,("size",side,plan),
                    "keys pairs pages dir_bytes key_bytes micro_bytes payload_bits padding_bits table_bytes total_bytes")
    n,k,p = d["keys"],d["pairs"],d["pages"]
    need(n<=k and bool(n)==bool(k) and p==(n+63)//64 and d["dir_bytes"]==16*p+8,"page count")
    need(n//64+int(n%64>1)<=d["key_bytes"]<=p+8*(n-p), "key encoding")
    need(2*(n//64+int(n%64>8))<=d["micro_bytes"]<=29*p, "checkpoint encoding")
    bits = d["payload_bits"]+d["padding_bits"]
    need(d["padding_bits"]<=7*p and bits%8==0 and bool(bits)==bool(n),"page padding")
    need(128+d["dir_bytes"]+d["key_bytes"]+d["micro_bytes"]+bits//8+d["table_bytes"]==
         d["total_bytes"],"total bytes")
    return d


def check_prices(side,f,fan,codes,reuse):
    keys = sum(v["keys"] for v in fan)
    pairs = f[side]
    table = 16*f["predicates"]
    for plan,data in codes.items():
        if plan=="drop8":
            a,b = data["keys"],data["pairs"]
            removed = min(8,f["predicates"])
            need(0<=a<=keys and keys-a<=sum(x["keys"] for x in fan if x["k"]<=8),"thin keys")
            need(removed<=pairs-b<=removed*keys and b<=a*(f["predicates"]-removed),"thin role")
        else:
            need((data["keys"],data["pairs"],data["key_bytes"])==
                 (keys,pairs,codes["fixed"]["key_bytes"]),"same projected support")
        if plan=="book":
            extra = data["table_bytes"]-table-4*4096
            need(reuse["occupied"]<=extra<=40*reuse["occupied"],"book charge")
        else:
            need(data["table_bytes"]==table,"predicate table")
    bits = {name:data["payload_bits"] for name,data in codes.items()}
    headers = sum(gamma(r["k"])*r["keys"] for r in fan)
    need(bits["fixed"]==headers+(f["predicates"]-1).bit_length()*pairs,"fixed-width payload")
    need(bits["gap"]>=headers+pairs,"gap payload")
    auto = bits["adaptive"]
    need(headers+3*keys<=auto<=bits["fixed"]+3*keys and bits["book"]<=auto,"list choices")
    need(bits["degree"]>=auto+keys and 0<=bits["locator"]-auto<=29*pairs,"auxiliary bits")
    anchor = bits["degree"] if side=="s" else auto
    need(0<=bits["tile"]-anchor<=bits["locator"]-auto,"locator sharing")


def profile(rows,side,f,stats):
    fan,tags = [],[]
    while rows and rows[-1][0]=="fan":
        r = integer_row(rows.pop(),("fan",side),"k keys triples")
        need((fan[-1]["k"] if fan else 0)<r["k"]<=stats["max_fanout"] and
             r["keys"]>0 and r["triples"]>=r["k"]*r["keys"],"fan sequence")
        fan.append(r)
    need(fan and fan[-1]["k"]==stats["max_fanout"] and sum(r["keys"] for r in fan)==stats["keys"]
         and sum(r["k"]*r["keys"] for r in fan)==stats["pairs"]
         and sum(r["triples"] for r in fan)==stats["triples"]
         and sum(r["triples"] for r in fan if r["k"]>1)==stats["shared_triples"],"fan totals")
    while rows and rows[-1][0]=="tag":
        r = integer_row(rows.pop(),("tag",side),"tag keys first last holes")
        need((tags[-1]["tag"] if tags else -1)<r["tag"]<16 and
             r["first"]>>60==r["last"]>>60==r["tag"] and r["keys"]>0 and
             r["last"]-r["first"]+1==r["keys"]+r["holes"],"term coverage")
        tags.append(r)
    need(sum(r["keys"] for r in tags)==stats["keys"],"term totals")
    need(len(rows)>=1+len(PLANS),"missing role details")
    reuse = integer_row(rows.pop(),("reuse",side),"adjacent hits occupied units")
    eligible = sum(r["keys"] for r in fan if 2<=r["k"]<=16)
    need(reuse["adjacent"]<stats["keys"] and reuse["hits"]+reuse["occupied"]<=eligible
         and reuse["occupied"]<=4096 and (reuse["occupied"] or not reuse["hits"]),"reuse")
    need(2*f[side]-f["triples"]<=reuse["units"]<=f[side] and
         (reuse["units"]==f[side])==(f[side]==f["triples"]),"unit pairs")
    codes = {plan:price(rows.pop(),side,plan) for plan in PLANS}
    check_prices(side,f,fan,codes,reuse)
    return dict(fan=fan,tags=tags,reuse=reuse,size=codes)


def candidate(lines,mode,facts,sides,wire):
    pending = lines[::-1]
    result = {side:profile(pending,side,facts,sides[side]) for side in ROLES[mode]}
    if mode!="dual":
        need(not pending,"unexpected diagnostics")
        return result
    need(len(pending)==3,"dual records")
    both = integer_row(pending.pop(),("cross",),"both_keys both_pairs equal_lists")
    x,y = both["both_keys"],both["both_pairs"]
    need(x<=min(s["keys"] for s in sides.values()) and
         y<=x*min(s["max_fanout"] for s in sides.values()) and
         both["equal_lists"]<=min(x,y),"cross counts")
    count = sum(s["keys"] for s in sides.values())-x
    if facts==REAL:
        need(count==ENDPOINTS,"TLNODE01 distinct endpoint count")
    need(facts["s"]+facts["o"]-y==wire["records"],"union size")
    joint = {tag:price(pending.pop(),"dual",tag) for tag in ("separate","edit")}
    separate,edited = joint.values()
    for entry in joint.values():
        need(entry["keys"]==count and entry["pairs"]==wire["records"]
             and entry["key_bytes"]==separate["key_bytes"]
             and entry["table_bytes"]==16*facts["predicates"],"joint support")
    base = sum(result[s]["size"]["adaptive"]["payload_bits"] for s in ROLES["dual"])
    need(separate["payload_bits"]==2*count+base and
         2*count<=edited["payload_bits"]<=separate["payload_bits"],"cross bit charges")
    result["joint"] = dict(cross=both,size=joint)
    return result


def tiny_counts(records,wires):
    # Build literal projected maps by key, never invoking either reader.
    rows = list(Struct("<QQII").iter_unpack(wires["dual"]))
    result = records["coarse","dual"]["accounting"]
    by_role = {}
    for side,i in (("s",2),("o",3)):
        observed = result[side]
        groups = {}
        totals = Counter()
        for row in rows:
            if row[i]:
                groups.setdefault(row[0],{})[row[1]] = row[i]
                totals[row[1]] += row[i] if side=="s" else 1
        by_role[side] = groups
        bins = Counter(len(v) for v in groups.values())
        mass = Counter()
        tags = {}
        for key,group in groups.items():
            mass[len(group)] += sum(group.values())
            tags.setdefault(key>>60,[]).append(key)
        need(observed["fan"]==[dict(k=k,keys=bins[k],triples=mass[k]) for k in sorted(bins)],
             "literal fanout")
        need(observed["tags"]==[dict(tag=k,keys=len(ids),first=ids[0],last=ids[-1],
                                      holes=ids[-1]-ids[0]+1-len(ids)) for k,ids in tags.items()],
             "literal tag")
        lists = list(groups.values())
        need(observed["reuse"]["adjacent"]==sum(x.keys()==y.keys() for x,y in zip(lists,lists[1:]))
             and observed["reuse"]["units"]==sum(r[i]==1 for r in rows),"literal reuse")
        omit = set(sorted(totals,key=lambda p:(-totals[p],p))[:8])
        survivors = [len(group.keys()-omit) for group in lists]
        removed = observed["size"]["drop8"]
        need((removed["keys"],removed["pairs"])==(sum(k>0 for k in survivors),sum(survivors)),
             "literal drop8")
        fixed = sum((totals[p]-1).bit_length() for group in lists for p in group)
        block = sum((totals[p]-1).bit_length() for a in range(0,len(lists),64)
                    for p in set().union(*lists[a:a+64]))
        codes = observed["size"]
        bits = {plan:t["payload_bits"] for plan,t in codes.items()}
        need(bits["locator"]-bits["adaptive"]==fixed and
             bits["tile"]-bits["degree" if side=="s" else "adaptive"]==block,"literal locators")
    left,right = by_role.values()
    overlap = left.keys()&right.keys()
    need(result["joint"]["cross"]==dict(
        both_keys=len(overlap),both_pairs=sum(bool(s and o) for _,_,s,o in rows),
        equal_lists=sum(left[x].keys()==right[x].keys() for x in overlap)),
        "literal joint coverage")
