"""Two checks without the distinct-only ledger.

For the same feasible certificates let M(q) be the minimum E + qU.
The minimum U cannot exceed floor((M(16)-M(4))/12). Concavity gives
ceil((2M(1)+M(4))/3) <= M(2) <= 2M(1)-M(0). Integer slopes at 4 also
give M(2) <= M(4) - 2 ceil((M(16)-M(4))/12).

For each measured case, construct two finite sets of anonymous integer
bills (E,U), E >= U > 0. Both sets contain the observed bill and agree
with all four sampled minima. Their distinct optimum attains the upper
bound. The two sets attain opposite ends of the M(2) interval. Thus
prices alone do not narrow either bound in this arithmetic model. No
claim about the realizability of these artificial sets by a graph.
"""
from hashlib import sha256
import json


def require(condition):
    if not condition:
        raise ValueError('inconsistent mixed prices')


def envelope(costs, delivered, unique):
    """Certify the largest possible minimum U and the endpoints for M(2)."""
    require(set(costs) == {0, 1, 4, 16})
    require(all(type(x) is int and x > 0 for x in (*costs.values(), delivered, unique)))
    a,b,c,d = (costs[q] for q in (0,1,4,16))
    at_four = (d-c+11)//12
    at_sixteen = (d-c)//12
    extra = (c-b+2)//3
    # Keep the billed cost fixed at a sampled weight and choose an integer
    # slope. The extra line touches weight 1 and realizes the lower endpoint.
    high = [(delivered,unique), (a,b-a), (c-4*at_four,at_four), (d-16*at_sixteen,at_sixteen)]
    low = high + [(b-extra,extra)]
    cell_cap = min(unique, at_sixteen)
    lo = (2*b+c+2)//3
    hi = min(delivered+2*unique, 2*b-a, c-2*at_four)
    for bills, value in ((low,lo),(high,hi)):
        require(all(e >= u > 0 for e,u in bills))
        require(min(u for _,u in bills) == cell_cap)
        for q, target in (costs | {2:value}).items():
            require(min(e+q*u for e,u in bills) == target)
    return cell_cap, lo, hi


def check_frontier(order, old):
    from bench.vldb.crj.prefixes import prices
    name = 'mixed/wdbench.jsonl'
    raw = (prices.CUTS / name).read_bytes()
    require(sha256(raw).hexdigest() == prices.PINS[name])
    points, charged = {}, {}
    for line in raw.splitlines():
        row = json.loads(line)
        arm, key = k = (row['model'], row['id'])
        q = row['alpha']
        require(q in (1, 4, 16) and row['beta'] == 1)
        source = old[arm][key]
        price, = [p for p,w in prices.PRICES.items() if w == (q, 1)]
        bill, memo = prices.join(source, row, price)
        pair = memo['events'], memo['items']
        require(charged.setdefault(k, pair) == pair)
        series = points.setdefault(k, {0:source['bound']['lower']})
        require(q not in series)
        series[q] = bill['historical_opt']
    require(len(charged) == 2 * len(order))
    lines = []
    for arm in ('paired','meeting'):
        paid = unique = upper = lo = hi = 0
        for pos,key in enumerate(order,1):
            e,u = charged[arm,key]
            costs = points[arm,key]
            cap, left, right = envelope(costs, e, u)
            require(cap == (costs[16]-costs[4])//12 and right == 2*costs[1]-costs[0])
            if pos == 7:
                require((u, costs[4], costs[16], cap) == (202,1097,2273,98))
            unique += u
            upper += cap
            paid += e+2*u
            lo += left
            hi += right
        require(unique > 4*upper and paid > 2*hi)
        lines.append(f'| {arm} | {unique}/{upper} | {paid} | {lo}–{hi} |')
    return '\n'.join(lines)
