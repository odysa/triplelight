"""The full native–reverse frontier over arbitrary peer permutations."""
from itertools import permutations, product
from random import Random
from unittest import TestCase

from test_routes import physical
import route_check
import turn_check as turn


def brute(groups):
    exact={}
    for arrangement in product(*(permutations(part) for part in groups)):
        q,h=turn.cost(arrangement)
        exact[q]=min(exact.get(q,h),h)
    return sorted(((q,v) for q,v in exact.items()
                   if all(v<w for p,w in exact.items() if p<q)),reverse=True)


class Turned(TestCase):
    def test_every_nondominated_bidirectional_tradeoff(self):
        alphabet=[tuple(x for x in range(3) if mask&(1<<x)) for mask in range(1,8)]
        total=0
        for m in range(1,5):
            for values in product(alphabet,repeat=m):
                groups=physical(values)
                curve=turn.Curve(values)
                self.assertEqual(curve.scores(),brute(groups))
                for a,expected in enumerate(curve.scores()):
                    self.assertEqual(turn.cost(turn.rotate(groups,curve.cuts(a))),expected)
                self.assertEqual(curve.cuts(len(curve.marginal)),
                                 route_check.optimum(values,curve.arcs))
                self.assertEqual(curve.select(3),0)
                total+=1
        self.assertEqual(total,2800)

    def test_discrete_allocation_against_all_joint_schedules(self):
        rng=Random(222101)
        tested=0
        for _ in range(400):
            curves=[turn.Curve([sorted(rng.sample(range(16),rng.randint(1,5)))
                    for _ in range(rng.randint(1,10))]) for _ in range(3)]
            costs=[(sum(c.penalties[a] for c,a in zip(curves,allocation,strict=True)),sum(allocation))
                   for allocation in product(*(range(len(c.paths)) for c in curves))]
            for budget in range(max(x[0] for x in costs)+1):
                selected,left=turn.allocate(curves,budget)
                self.assertEqual(max((v,-p) for p,v in costs if p<=budget),(sum(selected),left-budget))
                tested+=1
        self.assertGreater(tested,400)

    def test_every_possible_isolated_chain_price(self):
        for m in range(1,128):
            rows=[[m]]+[[i-1,i] for i in reversed(range(1,m+1))]+[[0]]
            curve=turn.Curve(rows)
            self.assertEqual(curve.marginal,[2*m+1])
            self.assertEqual(curve.select(2*m+1),0)
            self.assertEqual(curve.select(2*m+2),1)

    def test_price_can_evict_an_earlier_physical_choice(self):
        rows=route_check.PATTERNS["exchange"]
        curve=turn.Curve(rows)
        self.assertEqual(curve.marginal,[3,7])
        self.assertEqual(curve.paths[1][1],(2,))
        self.assertEqual(curve.paths[2][1],(0,3))
        self.assertEqual([curve.select(w) for w in (0,3,4,6,7,8,256)],[0,0,1,1,1,2,2])
        self.assertEqual(turn.Curve(route_check.PATTERNS["linked"]).marginal,[127])

    def test_native_extent_is_at_most_three_times_reverse_minus_two(self):
        # Every neighboring pair of chains shares an endpoint.
        for count in range(1,86):
            rows=[[count]]
            for i in reversed(range(1,count+1)):
                rows.extend(([i-1,i],[i-1]))
            curve=turn.Curve(rows)
            reverse,native=curve.scores()[-1]
            self.assertEqual((reverse,native),(count+1,3*count+1))
            self.assertEqual(native,3*reverse-2)
            self.assertEqual(curve.marginal,[3]*count)
