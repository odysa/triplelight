"""Exhaustive assignment checks, including noncyclic peer permutations."""
from itertools import permutations, product
from random import Random
import unittest

import route_check as routes


def physical(labels):
    groups=[]
    offset=0
    for row in labels:
        groups.append([(offset+j,offset+j,v) for j,v in enumerate(row)])
        offset+=len(row)
    return groups


def score(groups,cuts):
    runs=routes.runs(groups,cuts)
    return len(runs),routes.hops(runs)


def candidate(labels):
    groups=physical(labels)
    arcs=routes.options(labels)
    cuts=routes.optimum(labels,arcs)
    fast=routes.rotations(labels)
    return score(groups,cuts),score(groups,fast)


class Routes(unittest.TestCase):
    def test_arbitrary_permutations_and_repeated_labels(self):
        labels=[tuple(x for x in range(3) if mask&(1<<x)) for mask in range(1,8)]
        total=smaller=shorter=0
        for m in range(1,5):
            for rows in product(labels,repeat=m):
                positions=physical(rows)
                before=score(positions,[0]*m)
                oracle=min(score(p,[0]*m) for p in product(*(permutations(g) for g in positions)))
                best,quick=candidate(rows)
                self.assertEqual(best,oracle)
                self.assertEqual(quick[0],oracle[0])
                self.assertLessEqual(before[0],2*oracle[0]-1)
                total+=1
                smaller+=best[0]<before[0]
                shorter+=best[1]<quick[1]
        self.assertEqual((total,smaller,shorter),(2800,1016,1178))

    def test_boundary_automaton_independent_cyclic_cut_cost(self):
        # Keep all possible last values and whether the final
        # selected position was also last in physical order.
        seed=Random(363849)
        for _ in range(700):
            rows=[sorted(seed.sample(range(60),seed.randint(1,9)))
                  for _ in range(seed.randint(1,32))]
            states={(0,False):(1,0)}
            for row in rows:
                following={}
                for j,x in enumerate(row):
                    key=row[j-1],bool(j)
                    following[key]=min((r+int(y>x)+int(j!=0),h+int(y<=x and (split or bool(j))))
                                        for (y,split),(r,h) in states.items())
                states=following
            best,quick=candidate(rows)
            self.assertEqual(best,min(states.values()))
            self.assertEqual(best[0],quick[0])
            self.assertLessEqual(best[1],quick[1])

    def test_interior_peers_can_require_a_long_chain(self):
        # Each interior peer has exactly two values. Its higher one
        # equals the threshold left by the preceding peer.
        for m in range(1,128):
            rows=[[m]]+[[i-1,i] for i in reversed(range(1,m+1))]+[[0]]
            self.assertEqual(routes.options(rows)[0],(m+1,[1]*m))
            self.assertEqual(candidate(rows)[0],(m+1,m+1))
            self.assertEqual(len(rows),m+2)

    def test_online_planning_ledger_for_each_small_graph(self):
        labels=[tuple(x for x in range(3) if mask&(1<<x)) for mask in range(1,8)]
        for m in range(1,5):
            for rows in product(labels,repeat=m):
                groups=physical(rows)
                n=sum(map(len,groups))
                arcs=routes.options(rows)
                natural=score(groups,[0]*m)[0]
                cuts=routes.optimum(rows,arcs)
                chains=routes.runs(groups,cuts)
                jumps=routes.hops(chains)
                old,probes,_=routes.tables(groups,rows,arcs,2,n,chains,jumps,natural)
                new,_,_=routes.token_price(rows,n,natural,len(chains),cuts)
                self.assertLess(new,old+probes)
                self.assertLessEqual(new,20*n)

    def test_tight_queue_width_and_terminal_register(self):
        rows=[[21-i+2*j for j in range(i+1)] for i in range(22)]
        old=routes.token_price(rows,253,22,22,[0]*22)
        # 1 + ... + 20 nonterminal states read in the validation pass.
        self.assertEqual(old,(12*210,231+253,2*32*16+253))
        for final,length in (([0],22),([41],2)):
            values=rows+[final]
            cuts=routes.optimum(values,routes.options(values))
            self.assertEqual(score(physical(values),cuts),(22,length))
            cost=routes.token_price(values,254,23,22,cuts)
            self.assertEqual(cost[2],2*32*16+3*254)

    def test_retained_jumps_and_archive_digests(self):
        from pathlib import Path
        import axis_panel

        def archives(path):
            header,*events=axis_panel.records(path)
            return [(r["case"],r["k"],r["layout"],r["image_sha256"],header["data"][r["case"]]["dump_sha256"])
                    for r in events if r.get("task")=="build"]

        root=Path(__file__).resolve().parent/"evidence"
        trials={}
        shared=0
        from collections import Counter, defaultdict
        pairs=defaultdict(Counter)
        for path in sorted(root.glob("routes-*-v43.jsonl.gz")):
            for key,cost in routes.compare(axis_panel.records(path),"direct",routes.MODES).items():
                pairs[key].update(cost)
            if "-splits-" not in path.name:
                name=path.stem.replace("routes-","ordered-").replace("v43","v42")
                before=archives(root/name)
                self.assertEqual(archives(path),before)
                shared+=len(before)
            for r in axis_panel.replay(path):
                key=r["case"],r["k"],r["layout"]
                self.assertNotIn(key,trials)
                trials[key]=r
        self.assertEqual((len(trials),shared),(132,114))
        for kind,q in (("scan",792),("peek",15_840)):
            self.assertEqual(sum(row[kind]["queries"] for row in trials.values()),q)
            for r in trials.values():
                baseline=r[kind]
                one=r["rotated"][kind]
                two=r["minimum"][kind]
                self.assertEqual(one["intervals"],two["intervals"])
                self.assertLessEqual(two["intervals"],baseline["intervals"])
                self.assertLessEqual(two["jumps"],one["jumps"])
        expected={
            ("scan","rotated"):(792,246,18,114,126),
            ("scan","minimum"):(792,246,0,246,126),
            ("peek","rotated"):(15840,2715,188,113,291),
            ("peek","minimum"):(15840,2715,4,2711,291),
        }
        for key,cost in expected.items():
            self.assertEqual(tuple(pairs[key][k] for k in ("calls","active","less","more","intervals")),cost)
        idle=trials["idle",128,"occurrences"]
        self.assertEqual(idle["rotated"]["scan"]["jumps"],49_152)
        self.assertEqual(idle["minimum"]["scan"]["jumps"],0)
        self.assertEqual(trials["split",128,"occurrences"]["minimum"]["scan"]["jumps"],49_152)
        citation=trials["citations",128,"occurstrict"]
        self.assertGreater(citation["minimum"]["scan"]["comparisons"],
                           citation["rotated"]["scan"]["comparisons"])

    def test_retained_one_pass_routes(self):
        from collections import Counter, defaultdict
        from pathlib import Path
        import axis_panel

        def archives(path):
            header,*events=axis_panel.records(path)
            return [(r["case"],r["k"],r["layout"],r["image_sha256"],header["data"][r["case"]]["dump_sha256"])
                    for r in events if r.get("task")=="build"]

        def structural(data):
            return {k:v for k,v in data.items() if not k.endswith("_ns")}

        def pairwise(path):
            reference=None
            for rec in axis_panel.records(path):
                _,_,mode=rec.get("task","").partition("_")
                if mode=="minimum":
                    reference=rec["events"]
                if mode!="forward":
                    continue
                for old,new in zip(reference,rec["events"],strict=True):
                    for k in ("chosen","intervals","refills","comparisons","updates",
                              "natural","splits","jumps","followed","span","steps"):
                        self.assertEqual(old["walk_"+k],new["walk_"+k])
                    setup=old["walk_setup_reads"]
                    self.assertEqual(new["walk_setup_reads"],0)
                    self.assertEqual(old["walk_packed_reads"],setup+new["walk_packed_reads"])
                    self.assertLessEqual(new["walk_table_reads"],20*new["walk_chosen"])
                    delta=old["local_read_bytes"]-new["local_read_bytes"]
                    self.assertEqual(delta,setup+old["walk_table_reads"]-new["walk_table_reads"])
                    self.assertEqual(delta>0,new["walk_natural"]>0)
                reference=None

        root=Path(__file__).resolve().parent/"evidence"
        builds=0
        counts=defaultdict(Counter)
        for path in sorted(root.glob("forward-*-v44.jsonl.gz")):
            old=root/path.name.replace("forward-","routes-").replace("v44","v43")
            self.assertEqual(archives(path),archives(old))
            pairwise(path)
            for arm,values in routes.compare(axis_panel.records(path),"minimum",("forward",)).items():
                counts[arm[0]].update(values)
            for r,prior in zip(axis_panel.replay(path),axis_panel.replay(old),strict=True):
                builds+=1
                for task in ("scan","peek"):
                    self.assertEqual(structural(r[task]),structural(prior[task]))
                    for mode in routes.MODES:
                        self.assertEqual(structural(r[mode][task]),structural(prior[mode][task]))
                    fast,reference=(r[m][task] for m in ("forward","minimum"))
                    self.assertEqual(fast["setup_reads"],0)
                    self.assertLessEqual(fast["table_reads"],20*fast["chosen"])
                    self.assertLessEqual(fast["after_local_read_bytes"],reference["after_local_read_bytes"])
        self.assertEqual(builds,132)
        for task,calls,active in (("scan",792,246),("peek",15_840,2_715)):
            totals=counts[task]
            self.assertEqual((totals["calls"],totals["active"],totals["less"],totals["more"]),
                             (calls,active,active,0))


if __name__=="__main__":
    unittest.main()
