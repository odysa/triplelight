"""Predict all distinct physical source words inspected per predicate."""
from collections import Counter, defaultdict
from functools import reduce
from operator import or_

import join_model
import page_check


def words(bits):
    return (bits+63)//64


def packed(n,max_value):
    return 5+8*words(n*max_value.bit_length())


def axis_cost(labels):
    return 8+packed(len(labels),max(labels)-min(labels)+1-len(labels))


def band_width(pairs,rows,columns):
    """Recompute serialized width for every admissible band height."""
    n = len(pairs)
    chunks = words(n)
    def size(bits):
        bands = 1+((rows-1)>>bits)
        entries = len({(x>>bits,y) for x,y in pairs})
        inverse = min(11 + 8 * (words(entries*((bands-1).bit_length()+k)) +
                                  words(((n-1)>>k)*(columns-1).bit_length()))
                      for k in range((n-1).bit_length()+1))
        return (2 + packed(bands,n-bands) + packed(bands,entries-bands)
                + packed(columns,entries-columns) + packed(entries,columns-1)
                + inverse + packed(chunks,entries) + 8*chunks*(1+bits))
    return min(range(1+min(10,(rows-1).bit_length())),key=size)


def scan(edges,rows,columns,ranks,planes):
    labels = sorted({x for x,_ in edges})
    objects = {y for _,y in edges}
    xrank = {x:i for i,x in enumerate(labels)}
    domain = [rows.get(x,0) for x in labels]
    codomain = {y:columns.get(y,0) for y in objects}
    selected = reduce(or_,codomain.values(),0)
    active = {m&selected for m in domain}-{0}
    charged = 1+axis_cost(labels)
    if any(domain):
        charged += axis_cost(objects)
    if not active:
        return charged
    pairs = [(xrank[x],y) for x,y in edges]
    b = band_width(pairs,len(labels),len(objects))
    ranks.update(projected=len(active),
                 row_labels=sum(bool(m&selected) for m in domain),
                 column_labels=sum(bool(m&c) for m in active for c in codomain.values()),
                 route_writes=sum((m&codomain[y]).bit_count()
                                  for m,y in {(domain[x]&selected,y) for x,y in pairs}))
    planes.update(projected=1,row_labels=sum(map(bool,domain)),column_labels=sum(map(bool,codomain.values())),
                  terminals=words(len(pairs)),budget=b*words(len(pairs)))
    order = sorted(pairs,key=lambda p:(p[0]>>b,p[1],p[0]))
    groups = 1+((len(labels)-1)>>b)
    tags = len({(x>>b,y) for x,y in pairs})
    charged += 1+packed(groups,len(edges)-groups)+packed(tags,len(objects)-1)
    for start in range(0,len(order),64):
        chunk = order[start:start+64]
        union = reduce(or_,(codomain[y] for _,y in chunk),0)
        loaded = set()
        deliveries = set()
        for x,y in chunk:
            # A source plane is needed iff an occupied dyadic interval
            # has two nonempty halves and distinguishes active owners.
            lowest = b
            for k in range(b):
                bottom = (x>>(k+1))<<(k+1)
                if bottom+(1<<k)>=len(labels):
                    continue
                owners = {m&union for m in domain[bottom:bottom+(2<<k)]}
                if len(owners)>1:
                    loaded.add(k)
                    lowest = min(lowest,k)
            deliveries.add((lowest,x>>lowest,y,domain[x]&codomain[y]))
        planes.update(planes=len(loaded),route_writes=sum(m.bit_count() for _,_,_,m in deliveries))
        charged += 8*(1+len(loaded))
    return charged


def registry(source,queries):
    stars = {(s,a):[] for s,p,_,r in queries for a in (p,r)}
    for s,p,o in join_model.triples(source):
        if (s,p) in stars:
            stars[s,p].append(o)
    rows = defaultdict(Counter)
    columns = defaultdict(Counter)
    tasks = defaultdict(list)
    for i,(s,p,q,r) in enumerate(queries):
        xs = [x for x in stars[s,p] if (x,q) not in stars]
        if xs and stars[s,r]:
            tasks[q].append((xs,stars[s,r]))
            for x in xs:
                rows[q][x] |= 1<<i
            for y in stars[s,r]:
                columns[q][y] |= 1<<i
    return rows,columns,tasks


def forecast(source,queries,n,cap,mode):
    rows,columns,_ = registry(source,queries)
    ranks = Counter(projected=0,row_labels=0,column_labels=0,terminals=0,planes=0,budget=0,route_writes=0)
    planes = ranks.copy()
    with source.open("rb") as data:
        for leaf in page_check.adaptive(data,n,cap,mode,Counter()):
            candidates = defaultdict(list)
            for x,q,y in leaf:
                if q in rows:
                    candidates[q].append((x,y))
            for q,edges in candidates.items():
                scan(edges,rows[q],columns[q],ranks,planes)
    return dict(many_ranks=ranks,many_planes=planes)
