"""Independent overlay of endpoint membership on the physical layer trace."""
from collections import Counter

from block_model import bits
from panel import require


class AxisRoutes:
    def __init__(self):
        self.labels=set()
        self.work=Counter(vertices=0,slots=0,links=0,groups=0,retained=0,lookups=0,
                          probes=0,hits=0,ranks=0,emitted=0)

    def add(self,physical,opened):
        for k in bits(opened):
            if physical[k]:
                xs,ys,n,_,_=physical[k]
                self.labels.update(xs)
                self.labels.update(ys)
                self.work.update(slots=len(xs)+len(ys),retained=n,groups=1)
        self.work["vertices"]=len(self.labels)

    def execute(self,physical,selected,graph,frontier):
        for k in bits(selected):
            if physical[k]:
                xs,ys,_,_,_=physical[k]
                self.work.update(probes=len(xs)+len(ys),
                                 hits=len(xs&frontier[0])+len(ys&frontier[1]))
        for side,queries in enumerate(frontier):
            targets=set()
            for x in queries:
                targets.update(graph[side].get(x,()))
            self.work.update(lookups=len(queries),emitted=len(targets),
                             ranks=sum(len(graph[side].get(x,())) for x in queries))

    def result(self):
        return dict(self.work)


def verify(plan,cost,forecast):
    direct=forecast["label"]["routes"]
    require(direct["hits"]<=direct["slots"]*cost["rounds"] and
            direct["vertices"]<=direct["slots"]<=2*direct["retained"] and
            direct["hits"]<=direct["probes"],"owner bounds")
    expected=direct.copy()
    if plan=="route_local":
        expected={key:0 for key in direct}
    elif plan=="route_links":
        expected.update(probes=direct["hits"],links=direct["slots"])
    elif plan=="route_packed":
        expected.update(ranks=0)
    else:
        require(plan=="route_handles","unknown route")
    for k,v in expected.items():
        require(cost[k]==v,f"{plan} {k} {cost[k]} vs {v}")
