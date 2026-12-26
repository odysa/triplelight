"""Ordered public graph challenges. No input tapes or engine code are imported."""
from dataclasses import dataclass
from itertools import product

MAX = (1 << 64)-1
RATES = {"quarter": (1,4), "equal": (1,1), "double": (2,1)}


@dataclass(frozen=True)
class Graph:
    name: str
    arcs: tuple
    roots: tuple
    goal: int = 999
    star: bool = False
    known: bool = True
    others: tuple = ()


@dataclass(frozen=True)
class Request:
    graph: Graph
    rate: str
    meeting: bool
    reverse: bool
    inverse: bool

    @property
    def strategy(self):
        evidence = "meeting" if self.meeting else "direct"
        direction = "reverse" if self.reverse else "forward"
        return f"union-composite-{self.rate}-{evidence}-{direction}"

    @property
    def key(self):
        return f"{self.graph.name}-{self.strategy}-i{int(self.inverse)}"

    @property
    def pairs(self):
        g = self.graph.goal
        return tuple((g,x) if self.reverse else (x,g) for x in self.graph.roots)

    @property
    def triples(self):
        transpose = self.reverse != self.inverse
        active = tuple((y,8,x) if transpose else (x,8,y) for x,y in self.graph.arcs)
        return active + self.graph.others


def repeated(name, arcs, roots, **kwargs):
    # Duplicate the first and the last root. Original row ordinals are evidence.
    return Graph(name, tuple(sorted(arcs)), (*roots,roots[0],roots[-1]), **kwargs)


def goals(vertices):
    return {(x,999) for x in vertices}


def graphs():
    hub = {(10,20),(11,20),(20,21),(21,999)}
    yield repeated("floor",hub|{(1,20),(2,20)},(10,11))
    yield repeated("ceil",hub|{(x,20) for x in range(1,10)},(10,11))
    decoys = goals(range(1,8))
    yield repeated("meet",hub|decoys,(10,11))
    yield repeated("root",hub|decoys|goals([12]),(10,11,12))
    yield repeated("resume",hub|decoys|goals([12,200])|{(13,200)},(10,11,12,13))

    # Root 11 can meet on 60 while another selected key is pending.
    # Root 12 needs that key, so speculative watermark writes are detectable.
    shared = {(10,20),(10,50),(11,20),(11,60),(12,20),(20,200),(200,999)}
    shared |= goals([1,2,3,50,51,52,53,60,*range(100,131)])
    yield repeated("start",shared|goals([4,54])|{(11,40),(12,40)},(10,11,12))
    yield repeated("interior",shared|{(20,210)},(10,11,12))

    yield repeated("skip", {(1,2),(3,2),(3,50),(50,999)}|goals(range(10,41)), (1,2,3,10))
    yield repeated("maximum", {(1,200),(2,200),(200,MAX),(MAX,999)}|goals(range(3,16)), (1,2))
    yield repeated("drain", {(10,20),(10,21),(11,20),(11,22),(21,999)}|goals([1,2]), (10,11,21))
    yield repeated("cycle", {(10,20),(20,999),(999,30),(30,999),(11,12)}, (999,10,11,12))

    # More than one closure owner. Later pivots can skip multiple lists
    # and exhaust or hit a direct target. A failed '+' self return cannot publish.
    owners = {(20,21),(21,20),(22,20),(23,20),(23,22),(23,24),
              (24,20),(24,25),(25,999),(26,22),(26,20),(26,26)}
    yield repeated("owners", owners|goals(range(70,125)), (20,22,21,26,23,24,999,25))
    yield repeated("identity", {(999,90),(13,999),(20,20),(20,21)}, (20,999,13,21), star=True)
    yield repeated("absent", {(20,21)}, (20,999,21),star=True)
    yield repeated("other_domain", {(20,21)}, (20,999,21),star=True,others=((88,77,999),))
    yield repeated("missing", (), (20,999,21),star=True,known=False,others=((999,77,40),))
    yield repeated("known_empty", (), (20,999,21),others=((88,77,999),))
    # After two full words the quarter price is 8+4/5. R at rank nine
    # waives a fresh START. A real fee on that canceled quote changes
    # the next decision from selected-only to an exact tie.
    signed = {(10,50),(11,50),(50,61),(50,62),(50,63)}
    signed |= goals([*range(1,9),25,50,70])
    yield repeated("fee_boundary",signed,(10,11,25,70))


def requests():
    for graph in graphs():
        for rate,meet,reverse,inverse in product(RATES, (False,True), (False,True), (False,True)):
            yield Request(graph,rate,meet,reverse,inverse)
