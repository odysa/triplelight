"""In-memory rejection probes and independent exhaustive checks on short vectors."""
from collections import Counter
from copy import deepcopy
from itertools import product
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import bounds
from metadata import need
import prices
import receipts


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return 1
    raise AssertionError("accepted a mutated record")


def change(base, path, value):
    tokens = path.split(".")
    node = base
    for key in tokens[:-1]:
        node = node[int(key)] if isinstance(node,list) else node[key]
    k = int(tokens[-1]) if isinstance(node,list) else tokens[-1]
    node[k] = node[k]+1 if value is None else value


def corrupt_receipts(data,pins,prior):
    n = 0
    for path,value in (
        ("real.registration.prefix_bytes",None),
        ("real.registration.order",["o","s","dual"]),
        ("real.registration.binaries.seg","1"*64),
        ("real.registration.prior","f"*64),
        ("mini.expected.predicates",None),
        ("real.streams.s.prefixes.0","8"*64),
        ("real.streams.o.prefixes",[]),
        ("real.streams.dual.prefixes.280","d"*64),
        ("real.streams.s.sha256","e"*64),
        ("real.streams.dual.bytes",None),
        ("real.workers.seg-s.child.user_us",None),
        ("real.workers.seg-o.supervisor.minor_faults",None),
        ("real.workers.coarse-s.wall_ns",None),
        ("real.workers.coarse-dual.exit",1),
        ("mini.workers.seg-dual.exit",2),
        ("real.heaps.s.2",None),
        ("real.heaps.o.4",None),
        ("real.heaps.dual.3",None),
        ("real.roles.o.pairs",None),
        ("real.roles.s.shared_triples",None),
    ):
        # Copy only the selected stage, leaving the pinned original untouched.
        key,rest = path.split(".",1)
        d = {**data,key:deepcopy(data[key])}
        change(d[key],rest,value)
        n += reject(receipts.audit,d,pins,prior)
    mini = deepcopy(data["mini"])
    mini["workers"]["reject-bad-axis.seg"]["exit"] = 0
    n += reject(receipts.faults,mini,pins["mini"])
    for reader in ("seg","coarse"):
        edited = deepcopy(pins)
        edited["real"][reader+"-dual.receipt"] = "0"*64
        n += reject(receipts.audit,data,edited,prior)
    return n


def corrupt_prices(tiny):
    n = 0
    for path in ("roles.o.max_fanout","roles.s.shared_triples","profiles.o.tags.0.1",
                 "profiles.s.fan.0.2","profiles.o.fan.0.0","profiles.s.fan.1.1",
                 "profiles.s.size.adaptive.pages","profiles.o.size.degree.total_bytes",
                 "profiles.o.size.book.padding_bits","profiles.s.size.tile.dir_bytes",
                 "profiles.joint.cross.both_keys","profiles.joint.cross.both_pairs",
                 "profiles.joint.cross.equal_lists"):
        changed = deepcopy(tiny)
        change(changed,path,20000)
        n += reject(prices.verify,changed)
    # Preserve the total identity while invalidating the field model.
    for role,plan,column in (("o","fixed","payload_bits"),("s","adaptive","key_bytes"),
                             ("o","degree","table_bytes"),("joint","separate","payload_bits")):
        changed = deepcopy(tiny)
        row = changed["profiles"][role]["size"][plan]
        row[column] += 8 if column=="payload_bits" else 1
        row["total_bytes"] += 1
        n += reject(prices.verify,changed)
    return n


def exhaustive_capacity():
    # For each aligned pair try every subset of k paired positions. The
    # best unconstrained matching cannot be worse than any given alignment.
    n = 0
    vectors = list(product(range(1,4),repeat=3))
    for a,b in product(vectors,repeat=2):
        x,y = (bounds.cumulative(Counter(v))[1:] for v in (a,b))
        levels = [min(s,t) for s,t in zip(x,y)]
        aligned = sorted((min(i,j) for i,j in zip(a,b)),reverse=True)
        desc = [min(i,j) for i,j in zip(sorted(a,reverse=True),sorted(b,reverse=True))]
        for k in range(4):
            limit = bounds.cap(levels,k)
            need(sum(aligned[:k]) <= limit == sum(desc[:k]),"fanout bound")
            n += 1
    return n


def exhaustive_degrees():
    # Every pair of ordered length-three vectors in this domain includes
    # all permutations of a shared prefix, hence all alignments.
    vectors = {}
    for v in product(range(1,5),repeat=3):
        if v.count(1)>1 or max(v)<3:
            continue
        shape = (3,v.count(1),sum(v),max(v))
        lo,hi = bounds.equal_degree_mass(*shape)
        need(lo <= sum(x*x for x in v) <= hi,"star range")
        vectors[v] = bounds.degree_envelope(*shape)
    n = 0
    for (u,a),(v,b) in product(vectors.items(),repeat=2):
        for k in range(4):
            actual = sum(x*y for x,y in zip(u[:k],v[:k]))
            need(k <= actual <= bounds.common_product(a,b,k),"shared product")
            n += 1
    return n


def tests(data,pins,prior):
    return dict(rejected_receipts=corrupt_receipts(data,pins,prior),
                rejected_model_changes=corrupt_prices(data["mini"]),
                fanout_cases=exhaustive_capacity(), degree_cases=exhaustive_degrees())


if __name__ == "__main__":
    print(tests(*receipts.load()))
