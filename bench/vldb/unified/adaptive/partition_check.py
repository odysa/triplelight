"""Independent cut and raw support census for paired Boolean products."""
from collections import Counter
from functools import lru_cache

from panel import require
from reach_oracle import Network
import transmit_check

POLICIES=("classes","lanes","cover")
SHAPES=("dense","complete","interval","planes","coupled","patched")
COMMON=("parts","ranks","active","classes","columns","updates","splits")
CHOSEN=("chosen","row_terms","hybrid","strict","deposits","tests","frozen")


@lru_cache(maxsize=8192)
def stars(classes):
    """Equal support classes, then unit min-cut via a residual network."""
    full=0
    for x in classes:
        full|=x
    support={tuple(x for x in classes if x>>i&1) for i in range(full.bit_length())}
    support.discard(())
    net=Network()
    for label in classes:
        net.add("source",label,1)
    degrees=Counter()
    for column in sorted(support):
        net.add(column,"sink",1)
        for row in column:
            net.add(row,column,len(classes)+1)
            degrees[row]+=1
    minimum,reachable=net.solve()
    rows=set(classes)-reachable
    mandatory=support & reachable
    require(minimum==len(rows)+len(mandatory),"residual cut")
    require(all(all(x in rows for x in c) for c in support-mandatory),"missing incidence")
    return len(support),rows,mandatory,degrees


def price(freq,d,common,bills):
    if not freq:
        return
    columns,selected,forced,degrees=stars(tuple(sorted(freq)))
    common["classes"]+=len(freq)
    common["columns"]+=columns
    common["active"]+=sum(freq.values())
    for policy,rows,cols in [("classes",freq,0),("lanes",(),columns),("cover",selected,len(forced))]:
        parts=len(rows)+cols
        bill=bills[policy]
        bill["chosen"]+=parts
        bill["row_terms"]+=len(rows)
        bill["tests"]+=d*parts
        bill["deposits"]+=sum(v*(1 if x in rows else degrees[x]) for x,v in freq.items())
        bill["hybrid"]+=int(bool(rows and cols))
        bill["strict"]+=int(parts<min(columns,len(freq)))
        if policy=="cover":
            bill["frozen"]+=cols


def recognize(p,fragments):
    def record(begin,predicate,kind,tag,edges):
        if predicate!=p:
            return
        require(begin not in fragments,"repeated predicate matrix")
        ranks=[set(v) for v in zip(*edges)]
        splits=0
        if kind=="planes":
            high=len(ranks[1-(tag&1)])-1
            # Count distinct nonempty high-bit prefixes before each split.
            splits=sum(1+(high>>j) for j in range(1,high.bit_length()+1))
        fragments[begin]=(kind,splits,edges,ranks)
    return record


def add(fragment,front,common,bills):
    kind,splits,edges,ranks=fragment
    common["parts"]+=1
    common[kind]+=len(edges)
    common["splits"]+=splits
    for side in range(2):
        demand=front[side]
        masks=Counter(demand[x] for x in ranks[side] if x in demand)
        updates={pair[1-side] for pair in edges if pair[side] in demand}
        common["updates"]+=len(updates)
        common["ranks"]+=len(ranks[side])
        common["contacts"]+=sum(pair[side] in demand for pair in edges)
        price(masks,len(ranks[1-side]),common,bills)


def predict(common,bill):
    counts={k:common[k] for k in COMMON}
    counts["rows"]=[common[s] for s in SHAPES]
    counts.update({k:bill[k] for k in CHOSEN})
    # Logical initialization and updates of heap vectors on the 64-bit build.
    counts["writes"]=(24*common["ranks"]+8*(common["active"]+common["columns"])
                      +33*common["classes"]+40*bill["chosen"]+32*bill["deposits"])
    return {"factor_"+key:value for key,value in counts.items()}


def forecast(src,tree,cap,request,layout,plans,index,fragments):
    totals={mode:(Counter(),{plan:Counter() for plan in POLICIES}) for mode in plans}

    def visit(mode,front,opened):
        for begin in opened:
            if begin in fragments:
                add(fragments[begin],front,*totals[mode])

    prediction=transmit_check.forecast(src,tree,cap,request,layout,plans,index,visit)
    for mode,steps in prediction["methods"].items():
        common,bills=totals[mode]
        prior=steps["transfer"]["funded"]
        require(common["contacts"]==prior["ordinary"],"missing ordinary contacts")
        steps["transfer"]={"funded":prior}
        for plan,bill in bills.items():
            record=dict(prior,ordinary=0,decoded=prior["selected_events"],**predict(common,bill))
            steps["transfer"][plan]=record
    return prediction
