"""Offline mutation controls and an independent finite enumeration of price witnesses."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mixed
import replay

REPO = replay.HERE.parents[2]


class TestEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.order, cls.old = replay.history(REPO)
        cls.receipt = json.loads((replay.HERE/'receipt.json').read_bytes())

    def test_public_rebuild(self):
        table = replay.run(REPO)
        self.assertIn('| Ten | 668034/410929 | 666578/409593 | 218097/38149 | 217989/38149 |',table)
        self.assertIn('| Nine | 19780/12179 | 19420/11835 | 2681/1359 | 2680/1359 |',table)

    def test_price_reversals(self):
        from bench.vldb.crj.prefixes import prices
        bills = prices.catalog()
        def pair(keys, axis):
            return [sum(bills[arm,k]['prices']['events'][axis] for k in keys) for arm in replay.ARMS]
        p,m = pair(self.order,'paid')
        a,b = pair(self.order,'historical_opt')
        self.assertEqual((p-m,a-b),(1456,1336))
        self.assertGreater(m*a,p*b)
        x,y = (bills[arm,self.order[8]]['memo'] for arm in replay.ARMS)
        self.assertEqual((x['events']-y['events'],y['items']-x['items']),(8,2))

    def test_mixed_only(self):
        from bench.vldb.crj.prefixes import prices
        read = Path.read_bytes
        def forbid_pure(path):
            self.assertNotEqual(path,prices.CUTS/'wdbench.jsonl')
            return read(path)
        with patch.object(Path,'read_bytes',forbid_pure), patch.object(prices,'catalog',side_effect=AssertionError):
            lines = replay.run(REPO, mixed_only=True)
        self.assertIn('218097/44731',lines)
        self.assertIn('217989/44831',lines)

    def test_mutations(self):
        for change in (
            lambda r: r['grid'].reverse(),
            lambda r: r['caps']['primary'].reverse(),
            lambda r: r['attested'].update(boots=2),
            lambda r: r['folds']['frames']['standard'].update(paired=r['folds']['frames']['expanded']['paired']),
            lambda r: r['folds']['answers'].update(high=r['folds']['answers']['primary']),
        ):
            item = deepcopy(self.receipt)
            change(item)
            with self.assertRaises(ValueError):
                replay.validate(item,self.order,self.old)

    def test_multiplicity_survives_shared_tapes(self):
        old = deepcopy(self.old)
        a,b = (old['meeting'][self.order[i]] for i in (3,7))
        self.assertEqual(a['trace_sha256'], b['trace_sha256'])
        a['rows'] = b['rows']
        with self.assertRaises(ValueError):
            replay.validate(self.receipt,self.order,old)

    def test_coverage(self):
        coverage = replay.coverage(self.order,self.old)
        self.assertEqual([len(coverage[p,c][0] & coverage[p,c][1]) for p,c,_ in replay.GRID],[9,9,10,9])
        a,t = coverage['expanded','primary']
        b,s = coverage['standard','high']
        self.assertEqual(t-a,b-s)
        self.assertEqual(len(t-a),1)

    def test_no_individual_identities(self):
        files = [p for p in replay.HERE.iterdir() if p.suffix in ('.json','.py','.md')]
        raw = b''.join(p.read_bytes() for p in files)
        for history in self.old.values():
            for key,h in history.items():
                for value in (key,h['typed'][1],h['trace_sha256'],h['demand_sha256']):
                    self.assertFalse(value.encode() in raw)


def enumerate_bound(costs, observed_e, observed_u):
    # Every weight needs one attaining bill. Enumerate all integral choices on
    # its equality line and retain only those above every measured minimum.
    maximum_u, maximum_two = [], []
    for q, value in costs.items():
        feasible = []
        for u in range(1, value//(q+1)+1):
            e = value-q*u
            if all(e+j*u >= price for j,price in costs.items()):
                feasible.append((e,u))
        maximum_u.append(max(u for e,u in feasible))
        maximum_two.append(max(e+2*u for e,u in feasible))
    # A further unmeasured bill may attain a smaller cost at weight 2.
    # Scan the finite triangle bounded by the observed price at 2.
    observed = observed_e+2*observed_u
    lowest = min(e+2*u for u in range(1, observed//3+1)
                 for e in range(u, observed-2*u+1)
                 if all(e+j*u >= value for j,value in costs.items()))
    return min(observed_u,*maximum_u), lowest, min(observed,*maximum_two)


class TestPriceBound(unittest.TestCase):
    def test_all_small_menus(self):
        bills = [(e,u) for e in range(1,5) for u in range(1,e+1)]
        count = 0
        for mask in range(1,1 << len(bills)):
            menu = [bill for i,bill in enumerate(bills) if (mask>>i)&1]
            costs = {q:min(e+q*u for e,u in menu) for q in (0,1,4,16)}
            for e,u in menu:
                self.assertEqual(mixed.envelope(costs,e,u),enumerate_bound(costs,e,u))
                count += 1
        self.assertEqual(count,5120)

    def test_bad_bill(self):
        with self.assertRaises(ValueError):
            mixed.envelope({0:4,1:5,4:9,16:20},4,1)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--repo',type=Path,default=replay.HERE.parents[2])
    REPO = cli.parse_args().repo
    unittest.main(argv=[sys.argv[0]],verbosity=2)
