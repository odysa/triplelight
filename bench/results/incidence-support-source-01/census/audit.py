"""Independent tiny-image reconstruction audit. Never route the live graph here."""
from collections import Counter,defaultdict
from hashlib import sha256
from pathlib import Path
from struct import iter_unpack,pack
import json
import sys
from codec import Labels,PLANS,check,decode,encode


def wire(edges):
    counts = defaultdict(lambda:[0,0])
    for x,p,y in sorted(set(edges)):
        counts[x,p][0] += 1
        counts[y,p][1] += 1
    return b"".join(pack("<QQII",x,p,*counts[x,p]) for x,p in sorted(counts))


def unpack(raw):
    check(0<len(raw)<=4<<20 and len(raw)%24==0,"small dual wire required")
    sides = [defaultdict(dict),defaultdict(dict)]
    totals = [Counter(),Counter()]
    objects = Counter()
    prev = None
    for x,p,s,o in iter_unpack("<QQII",raw):
        check((prev is None or prev<(x,p)) and s+o,"unordered or empty")
        prev = (x,p)
        for i,d in enumerate((s,o)):
            if d:
                sides[i][x][p] = d
                totals[i][p] += d
        objects[p] += int(o!=0)
    check(totals[0]==totals[1],"predicate totals")
    roster = [(p,v,objects[p]) for p,v in sorted(totals[0].items())]
    order = {p:i for i,(p,_,_) in enumerate(roster)}
    views = []
    for r,side in enumerate(sides):
        pos = Counter()
        rows = {}
        for x,values in side.items():
            labels = tuple(order[p] for p in values)
            counts = tuple(values.values())
            slots = tuple(pos[p] for p in values)
            rows[x] = labels,counts,slots
            for p,n in values.items():
                pos[p] += n if r==0 else 1
        views.append(rows)
    return roster,views


def expected(role,plan,views,roster):
    if role=="dual":
        return {x:tuple(side[x][0] if x in side else () for side in views)
                for x in sorted(set(views[0])|set(views[1]))}
    source = views[int(role=="o")]
    if plan!="drop8":
        return source
    labels = Labels(roster,role)
    hidden = set(labels.index[:8])
    active = {}
    for x,(ids,counts,slots) in source.items():
        retained = tuple(v for v in zip(ids,counts,slots,strict=True) if v[0] not in hidden)
        if retained:
            active[x] = tuple(zip(*retained,strict=True))
        rest = tuple(p for p in ids if p in hidden)
        check(sorted(rest+(active[x][0] if x in active else ()))==list(ids),"omitted labels")
    return active


def replay(raw):
    roster,views = unpack(raw)
    lines = []
    outputs = []
    encodings = {}
    def row(*parts):
        return "\t".join(map(str,parts))
    for side,source in zip(("s","o"),views,strict=True):
        fan = defaultdict(Counter)
        tags = defaultdict(list)
        last = None
        adjacent = units = pairs = shared = 0
        for x,(labels,counts,_) in source.items():
            d = len(labels)
            pairs += d
            shared += sum(counts)*int(d>1)
            fan[d].update(keys=1,mass=sum(counts))
            tags[x>>60].append(x)
            units += counts.count(1)
            adjacent += int(last==labels)
            last = labels
        lines.append(row("role",side,len(roster),sum(c[1] for c in roster),
                         len(source),pairs,shared,max(fan)))
        for d,v in sorted(fan.items()):
            outputs.append(row("fan",side,d,v["keys"],v["mass"]))
        for tag,xs in sorted(tags.items()):
            outputs.append(row("tag",side,tag,len(xs),xs[0],xs[-1],xs[-1]-xs[0]+1-len(xs)))
        data = []
        for plan in PLANS[:8]:
            source_rows = expected(side,plan,views,roster)
            blob,ledger,book = encode(roster,side,plan,source_rows)
            encoded = sha256(blob).hexdigest()
            rr,ss,scheme,got = decode(blob)
            check((roster,side,plan)==(rr,ss,scheme) and list(got)==list(source_rows),
                  "roundtrip roster")
            for x,(labels,counts,slots) in source_rows.items():
                want_counts = counts if plan=="degree" or (plan=="tile" and side=="s") else ()
                want_slots = slots if plan in ("locator","tile") else ()
                check(got[x]==(labels,want_counts,want_slots),("roundtrip",side,plan,x))
            if plan=="book":
                outputs.append(row("reuse",side,adjacent,book.hits,len(book.book),units))
            encodings[side+"_"+plan] = [len(blob),encoded]
            data.append(row("size",side,plan,*ledger))
        outputs.extend(data)
    lines.append(row("wire","dual",len(raw)//24,len(raw)))
    overlap = set(views[0])&set(views[1])
    counts = sum(len(set(views[0][x][0])&set(views[1][x][0])) for x in overlap)
    equal = sum(views[0][x][0]==views[1][x][0] for x in overlap)
    outputs.append(row("cross",len(overlap),counts,equal))
    for plan in PLANS[8:]:
        both = expected("dual",plan,views,roster)
        blob,ledger,_ = encode(roster,"dual",plan,both)
        check(decode(blob)==(roster,"dual",plan,both),"dual roundtrip")
        encodings["dual_"+plan] = [len(blob),sha256(blob).hexdigest()]
        outputs.append(row("size","dual",plan,*ledger))
    answer = ("\n".join(lines+outputs)+"\n").encode("ascii")
    return answer,encodings


def examples():
    high = (1<<64)-1
    yield "unit", [(0,0,high)]
    yield "maximum", [(0,high,0),(high,high,high)]
    yield "sparse", [(x,p,y) for x,p,y in (
        (0,0,0),(0,0,high),(0,1,high),(1,1,high),(high,high,high),
        (high,1,0),(high,0,high),(0,high,high))]
    # 65+ keys, sparse 64-bit gaps, a very unequal popularity profile,
    # repeated support sets, rank gaps, both locator types and joint edits.
    rows = set()
    ids = [*range(15),1<<20,*range((1<<60)+2,(1<<60)+77),high-1,high]
    pred = [k*1523 for k in range(48)]+[high]
    for i,key in enumerate(ids):
        for p in (3,15,18,31,37):
            rows.add((key,pred[p],key))
        if i%9==0:
            rows.add((key,pred[7],ids[(i+2)%len(ids)]))
        if i%2==0:
            rows.add((key,pred[15],ids[(i+5)%len(ids)]))
    for i,p in enumerate(pred):
        rows.add((ids[1],p,ids[(13*i)%len(ids)]))
    yield "fan",rows


def verify(path,ledger):
    check(path.stat().st_size<=4<<20 and ledger.stat().st_size<=1<<20,
          "audit limited to synthetic miniature")
    report,encodings = replay(path.read_bytes())
    actual = ledger.read_bytes()
    if report!=actual:
        for expected,observed in zip(report.splitlines(),actual.splitlines()):
            check(expected==observed,(expected,observed))
        raise ValueError("receipt differs in length or terminators")
    return dict(encodings=encodings,receipt_sha256=sha256(report).hexdigest())


if __name__=="__main__":
    if len(sys.argv)==3:
        print(json.dumps(verify(Path(sys.argv[1]),Path(sys.argv[2])),sort_keys=True))
    else:
        check(len(sys.argv)==1,"expected zero or two arguments")
        stats = {}
        for name,edges in examples():
            packed = wire(edges)
            receipt,plans = replay(packed)
            stats[name] = dict(triples=len(set(edges)),wire_bytes=len(packed),
                               receipt_sha256=sha256(receipt).hexdigest(),layouts=plans)
        print(json.dumps(stats,indent=2,sort_keys=True))
