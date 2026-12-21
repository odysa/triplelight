"""Reconstruct batched rank probes and exact per-axis charges from raw IDs."""
from collections import Counter, defaultdict

import page_check
import planes_model
from panel import require
from signature_model import clip
from sweep_model import minimum


class Axis:
    def __init__(self,labels):
        self.ids = sorted(set(labels))
        self.count = len(self.ids)
        self.width = (self.ids[-1]-self.ids[0]+1-self.count).bit_length()
        self.sweep = 13+8*((self.width*self.count+63)//64)

    def read(self,i):
        return 9+8*int(self.width>0)+8*int(i*self.width%64+self.width>64)

    def rank(self,key,in_bounds):
        actual = 13
        n = self.count
        if self.width and key>self.ids[0]:
            lo,hi = 0,n
            low = 13+17*((n+1).bit_length()-1+int(in_bounds))
            while lo<hi:
                i = (lo+hi)//2
                actual += self.read(i)
                if self.ids[i]<key:
                    lo = i+1
                else:
                    hi = i
        else:
            lo = max(0,key-self.ids[0])
            low = 13+int(lo<n)*(17 if self.width else 9)
        if lo<n:
            actual += self.read(lo)
        require(actual>=low,"probe floor")
        return low,actual

    def lookups(self,owners,in_bounds,cost):
        lower = direct = unique = 0
        for key,mask in owners.items():
            price,actual = self.rank(key,in_bounds)
            lower += price*mask.bit_count()
            direct += actual*mask.bit_count()
            unique += actual
            cost.update(merged=mask.bit_count()-1)
        if self.sweep<=lower:
            cost.update(swept_axes=1,axis_floor=lower,axis_charge=self.sweep,direct=direct)
        else:
            cost.update(axis_floor=direct,axis_charge=unique,direct=direct)


def part(edges,requests,entry,hybrid):
    rows = Axis(x for x,_ in edges)
    cols = Axis(y for _,y in edges)
    candidates = Counter()
    targets = Counter()
    for i,(xs,ys) in enumerate(requests):
        for x in clip(xs,rows.ids[0],rows.ids[-1]):
            candidates[x] |= 1<<i
        if set(xs).intersection(rows.ids):
            for y in ys:
                targets[y] |= 1<<i
    head = 4+rows.read(0)+rows.read(rows.count-1)
    before = head*len(requests)
    cost = Counter(direct=before,axis_floor=before,axis_charge=head)
    rows.lookups(candidates,True,cost)
    cols.lookups(targets,False,cost)
    if (cost["axis_floor"]-cost["axis_charge"]>=entry.length and set(targets).intersection(cols.ids)):
        estimate = Counter()
        price = planes_model.scan(edges,candidates,targets,Counter(),estimate)
        charged = price-rows.sweep-cols.sweep
        require(0<charged<=entry.length,"matrix bound")
        hybrid.update(leaf_charge=charged,replacements=1)
    return cost


def forecast(source,queries,n,cap,mode,leaves):
    _,_,tasks = planes_model.registry(source,queries)
    total = Counter(direct=0,axis_floor=0,axis_charge=0,swept_axes=0,merged=0)
    hybrid = Counter(leaf_charge=0,replacements=0)
    with source.open("rb") as data:
        subsets = page_check.adaptive(data,n,cap,mode,Counter())
        for values,(_,entry) in zip(subsets,leaves,strict=True):
            if n<=cap:
                entry = entry._replace(low=(0,)*3,high=((1<<64)-1,)*3)
            blocks = defaultdict(list)
            for x,q,y in values:
                if q in tasks:
                    blocks[q].append((x,y))
            for q,edges in blocks.items():
                if entry.low[1]==entry.high[1] and minimum(tasks[q],entry)>=entry.length:
                    continue
                requests = []
                for xs,ys in tasks[q]:
                    selected = clip(xs,entry.low[0],entry.high[0])
                    endpoints = clip(ys,entry.low[2],entry.high[2])
                    if selected and endpoints:
                        requests.append((selected,endpoints))
                if requests:
                    total.update(part(edges,requests,entry,hybrid))
    direct = total.pop("direct")
    return dict(direct=direct,many_coalesce=dict(total,leaf_charge=0,replacements=0),
                many_hybrid={**total,**hybrid})


def compare(plans,model):
    old,coalesced,hybrid = (r["events"][0] for r in plans)
    require(old["bytes"]==coalesced["bytes"]==hybrid["bytes"],"file cover")
    require(old["local_read_bytes"]-coalesced["local_read_bytes"]==
            model["direct"]-coalesced["axis_charge"],"exact probe savings")
    for plan in (coalesced,hybrid):
        require(plan["axis_charge"]+plan["leaf_charge"]<=plan["axis_floor"]<=model["direct"],
                "rank lower bound")
        require(plan["local_read_bytes"]-plan["leaf_charge"]<=coalesced["local_read_bytes"],
                "changed fallback matrix")
        require(plan["local_read_bytes"]<=old["local_read_bytes"],"nominal read regression")
