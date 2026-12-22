"""Enumerate all tiny causal histories and all legal one-slot leases with discrete fill widths."""
from collections import Counter
from itertools import accumulate
from random import Random
import unittest

from causal import Controller, Demand, MAX, Policy
from history_limits import decode, opportunity, potential, sightings, witness
from history_study import Funded, Ring, WINDOWS, anonymous, collect
from test_lifetime import fixture


def enumerate_leases(keys, widths, gates, capacity):
    values = [0, 0, 0]

    def visit(t, hits, saved, copied):
        if t == len(keys):
            values[0] = max(values[0],hits)
            values[1] = max(values[1],saved)
            values[2] = max(values[2],saved-copied)
            return
        visit(t+1,hits,saved,copied)
        if gates[t]:
            for size in range(1,min(widths[t],capacity)+1):
                score = count = 0
                for j in range(t+1,len(keys)):
                    if keys[j] == keys[t]:
                        count += 1
                        score += min(size,widths[j])
                        visit(j+1,hits+count,saved+score,copied+size)

    visit(0,0,0,0)
    return values


class History(unittest.TestCase):
    def test_anonymous_and_ring(self):
        rng = Random(4198)
        keys = [rng.randrange(15) for _ in range(300)]
        axis = list(accumulate([0]+[rng.randrange(1,27) for _ in range(30)]))
        requests = fixture([(k*2,k*2+2) for k in keys], keys, 4096)
        ids, widths = decode(anonymous(axis, requests))
        self.assertEqual(Counter(Counter(ids).values()), Counter(Counter(keys).values()))
        self.assertEqual(widths, [axis[2*k+2]-axis[2*k] for k in keys])
        for h in WINDOWS:
            expected = [keys[max(0,i-h):i].count(k) for i,k in enumerate(keys)]
            ring = Ring(h)
            self.assertEqual(ring.charge, 8*h+8)
            self.assertEqual([ring.observe(k) for k in keys], expected)
            self.assertEqual(sightings(ids,h), expected)
        with self.assertRaises(ValueError):
            ring.observe(MAX)
        with self.assertRaises(ValueError):
            decode([(0,1),(1,1),(2,1)])

    def test_relaxation_and_capacities(self):
        rng = Random(12540)
        for _ in range(180):
            n, cap = rng.randrange(2,8), rng.randrange(1,5)
            keys = [rng.randrange(3) for _ in range(n)]
            widths = [rng.randrange(1,6) for _ in range(n)]
            gates = [rng.choice([True,False]) for _ in range(n)]
            expected = enumerate_leases(keys,widths,gates,cap)
            potential_hits = potential(keys,gates)["max_hits"]
            value = opportunity(keys,widths,gates,cap)
            self.assertEqual([potential_hits, value["saved"], value["net"]], expected)
        # Full initial capture costs too much. Four bytes suffice
        # to attain gross savings of 4+3 and net savings of 3.
        self.assertEqual(opportunity([1]*3,[6,4,3],[True]*3,6),dict(saved=7,net=3))

    def test_missed_gate_preserves_lease(self):
        axis = [0,32,64,93,125]
        keys = [0,0,1,0]
        jobs = fixture([(k*2,k*2+2) for k in keys],keys,2048)
        ring = Ring(1)
        p = Policy(900-ring.charge, "whole", "last", "free", "open")
        state = Controller(p)
        rows = [state.step(Funded(axis,j,ring.charge,ring.observe(j.plan.origin) >= 1)) for j in jobs]
        self.assertEqual([r.action for r in rows], ["idle","fill","hold","hit"])
        self.assertEqual(rows[-1].saved, 64)
        table = collect(axis, jobs, 1, {})
        self.assertEqual(table["seen"], [0,1,0,0])

    def test_empty_pressure_and_witness_steps(self):
        axis = [0,500,1000]
        req, = fixture([(0,2)], [0], 1400)
        self.assertEqual(Demand(axis,req).upper, 1)
        self.assertEqual(Funded(axis,req,520,False).upper, 2)
        with self.assertRaises(ValueError):
            witness([(0,1,0,0,500,79),(2,3,0,0,80,115)],100,10)
        valid = witness([(0,1,0,0,50,100),(2,3,0,0,70,70)],100,10)
        self.assertEqual(valid,dict(saved=120,copied=150,net=-30,minimum=0,final=70))
