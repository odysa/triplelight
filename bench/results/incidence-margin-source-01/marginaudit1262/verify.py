"""Exhaustive margin audit. Usage: python3 -IBS -Werror verify.py tiny|full|family|MxN."""
from collections import Counter
from functools import cache
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import interchanges
import implementation
from observations import Projections, classes, fillings, partition, require, ties
from proposal import Planner, covered


def tariff(values):
    costs = tuple(sum(v for i,v in enumerate(values) if p>>i&1) for p in range(1<<len(values)))
    return costs, sorted(range(len(costs)),key=costs.__getitem__)


@cache
def binary(d):
    return tuple(tariff(values) for values in product((0,1),repeat=d))


def check_price(table, truth, choices):
    cost, order = table
    optimal = next(p for p in order if truth>>p&1)
    # Local minima tie to the numerically least mask. Disjoint probe sets
    # ensure this is the same tie rule as minimizing over all global masks.
    picked = sum(min(options,key=cost.__getitem__) for options in choices)
    require(picked==optimal, "wrong minimum", choices,picked,optimal,cost[picked],cost[optimal])
    return picked


@cache
def all_binary(d,truth,choices):
    for table in binary(d):
        check_price(table,truth,choices)
    return 1<<d


def decode(planner, a, b, p, matrices, edges):
    for matrix,positions in zip(matrices,edges,strict=True):
        expected = Counter((a[i],b[j]) for i,j in positions)
        actual = planner.recover(a,b,p,matrix)
        require(actual==expected, "answer reconstruction", a,b,p,matrix,expected,actual)


def check_case(rows, cols, matrices, stats, fingerprint, family=False):
    m,n = len(rows),len(cols)
    d = m+n
    model = Projections(rows,cols,matrices)
    plan = Planner(rows, cols)
    interchanges.inspect(plan,matrices,model.edges,stats)
    stats.update(margins=1, completions=len(matrices), buckets=model.buckets,
                 ambiguous=model.ambiguous, nonsingleton=model.nonsingleton,
                 observations=len(matrices)*(1<<d))
    prices = [rows+cols, tuple((x+1)*(1 if i<m else 7) for i,x in enumerate(rows+cols)),
              tuple((i%3)*(10**28+i) for i in range(d))]
    tariffs = list(map(tariff,prices))
    truths = {}
    tie_pairs = [(partition(rows),partition(cols))] if family else product(ties(m),ties(n))
    for a,b in tie_pairs:
        truth = model.universal(a,b)
        choices = plan.choices(a,b)
        predicted = covered(d,choices)
        require(truth==predicted, "safe mask mismatch",rows,cols,a,b,choices,hex(truth^predicted))
        reduced = plan.choices(a,b,strict=True)
        require(covered(d,reduced)==truth,"strict-drop reduction",rows,cols,a,b,reduced)
        truths[a,b] = truth
        stats['tie_pairs'] += 1
        stats['symbolic_mask_checks'] += 1<<d
        stats['safe_mask_checks'] += truth.bit_count()
        if not family:
            stats['binary_minimizers'] += all_binary(d,truth,choices)
        witnesses = [check_price(t,truth,choices) for t in tariffs]
        stats['extra_minimizers'] += len(witnesses)
        for variant,(price,table) in enumerate(zip(prices,tariffs,strict=True)):
            implementation.validate(rows,cols,matrices,a,b,price,table,variant,truth)
            stats['compressed_plans'] += 1
        if d<=4:
            for price,table in zip(product((0,1),repeat=d),binary(d),strict=True):
                implementation.validate(rows,cols,matrices,a,b,price,table,2,truth)
                stats['compressed_plans'] += 1
        if d<=6:
            masks = {sum(v) for v in product(*choices)}
        else:
            masks = {witnesses[0]}
        for p in masks:
            decode(plan,a,b,p,matrices,model.edges)
            stats['reconstructed'] += len(matrices)
        fingerprint.update(repr((rows,cols,a,b,hex(truth),witnesses)).encode('ascii'))
    # Direct signed integer answers use original edge positions only.
    values = [(rows,cols)] if family else (
        (v[:m],v[m:]) for v in product((-1,0,1),repeat=d)
    )
    for a,b in values:
        answers = model.answers(a,b)
        observed = model.safe(answers)
        require(observed==truths[partition(a),partition(b)],"numeric truth",rows,cols,a,b)
        stats['direct_answers'] += len(answers)
        stats['numeric_mask_checks'] += 1<<d
    if family:
        truth, = truths.values()
        full = (1<<d)-1
        left = (1<<m)-1
        cost,order = tariffs[0]
        result = {}
        for name,allowed in [('both',full),('rows',left),('columns',full^left)]:
            best = next(p for p in order if not p&~allowed and truth>>p&1)
            result[name] = [cost[best],best]
        t = m-2
        separate = t+3 if t>=3 else 4
        require([v[0] for v in result.values()]==[4,separate,separate],"separation",t,result)
        return result


def profiles(mode):
    if mode in ('tiny','full'):
        cap = 2 if mode=='tiny' else 4
        sizes = list(product(range(cap+1),repeat=2))
        if mode=='full':
            sizes.extend([(2,5),(5,2),(3,5),(5,3)])
        yield from sizes
    elif mode!='family':
        m,n = map(int,mode.split('x'))
        require(0<=m and 0<=n and m+n<=8, "expected MxN with M+N <= 8")
        yield m,n


def run(mode):
    stats = Counter()
    fingerprint = sha256()
    for m,n in profiles(mode):
        groups = classes(m,n)
        stats['grids'] += 1
        stats['infeasible'] += implementation.rejected(m,n,groups)
        stats['labeled_matrices'] += 1<<(m*n)
        for (r,c),matrices in groups.items():
            check_case(r,c,matrices,stats,fingerprint)
    if mode=='tiny':
        for r,c in [((1,)*4,(3,1)),((1,)*5,(4,1))]:
            mats = fillings(r,c)
            interchanges.inspect(Planner(r,c),mats,Projections(r,c,mats).edges,stats)
    family = {}
    if mode in ('full','family'):
        for t in (2,3,4,5):
            vector = (t+1,)+(t,)*(t-1)+(1,1)
            matrices = fillings(vector,vector)
            family[t] = dict(completions=len(matrices),
                optima=check_case(vector,vector,matrices,stats,fingerprint,True))
    if mode=='full':
        require(stats['strict_overlap'] and stats['touching_thresholds'] and stats['multi_piece'],
                "structural coverage")
    return dict(profile=mode,planner=implementation.PIN,giant=implementation.giant(),stats=stats,signature=fingerprint.hexdigest(),family=family)


if __name__=='__main__':
    mode, = sys.argv[1:]
    print(json.dumps(run(mode),sort_keys=True,separators=(',',':')))
