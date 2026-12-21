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


if __name__=="__main__":
    unittest.main()
