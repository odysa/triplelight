"""Deterministic CRJ event model, independent of engine and storage."""
from itertools import permutations, product
import json


def require(ok):
    if not ok:
        raise AssertionError("reorder invariant")


def fifo(adj, root):
    # Root is expanded once. Only an actual edge marks its positive arrival.
    queue = [root]
    known = {root}
    events, hits = [], [0]
    for x in queue:
        for y in sorted(adj[x]):
            events.append((x, y))
            hits.append(hits[-1] | (1 << y))
            if y not in known:
                known.add(y)
                queue.append(y)
        events.append((x, None))
        hits.append(hits[-1])
    return events, hits


def graph(n, edges):
    a, b = ([set() for _ in range(n)] for _ in range(2))
    reach = [0] * n
    for s, t in edges:
        a[s].add(t)
        b[t].add(s)
        reach[s] |= 1 << t
    for k in range(n):
        for i in range(n):
            if reach[i] >> k & 1:
                reach[i] |= reach[k]
    return [fifo(a, x) for x in range(n)], [fifo(b, x) for x in range(n)], reach


def layout(rows):
    left = sorted({x for x, _ in rows})
    right = sorted({y for _, y in rows})
    return ({x:i for i,x in enumerate(left)}, {y:i for i,y in enumerate(right)},
            max(len(left), len(right)))


def sweeps(rows):
    # Re-read an immutable input. No list of distinct pairs in this generator.
    a, b, m = layout(rows)
    for c in range(m):
        for x, y in rows:
            if (a[x] + b[y]) % m == c:
                yield x, y


def cartesian(left, right):
    # Generate directly from the axes in exactly max(m,n) matchings.
    a, b = sorted(set(left)), sorted(set(right))
    if len(a) > len(b):
        for x, y in cartesian(b, a):
            yield y, x
        return
    for c in range(len(b)):
        for i, x in enumerate(a):
            yield x, b[(c-i)%len(b)]


def solve(g, tape, mixed):
    F, R, reach = g
    f, r = [0]*len(F), [0]*len(R)
    paid = {}
    for s,t in tape:
        if (s,t) in paid:
            continue
        left, right = F[s], R[t]
        steps = []
        while True:
            x, y = left[1][f[s]], right[1][r[t]]
            yes = bool((x >> t & 1) or (y >> s & 1) or (mixed and (x & y)))
            if yes or f[s] == len(left[0]) or r[t] == len(right[0]):
                require(yes == bool(reach[s] >> t & 1))
                break
            steps.append((left[0][f[s]], right[0][r[t]]))
            f[s] += 1
            r[t] += 1
        paid[s,t] = steps
    work = sum(f) + sum(r)
    require(work == 2*sum(map(len, paid.values())))
    return work, f, r, paid



def without_pairs(g, rows, mixed, stream):
    # Stable answer replay with zero per-pair directory. The graph tapes
    # are precomputed in this test harness only.
    F, R, reach = g
    f, r = [0]*len(F), [0]*len(R)
    def status(x, y):
        a,b=F[x][1][f[x]],R[y][1][r[y]]
        if (a>>y&1) or (b>>x&1) or (mixed and (a&b)):
            return True
        if f[x]==len(F[x][0]) or r[y]==len(R[y][0]):
            return False
        return None
    for x,y in stream:
        while status(x,y) is None:
            f[x]+=1
            r[y]+=1
    for x,y in rows:
        require(status(x,y) == bool(reach[x]>>y&1))
    return sum(f)+sum(r),f,r

def flipped(record):
    work, f, r, paid = record
    return work, r, f, {(t,s):[(b,a) for a,b in events] for (s,t), events in paid.items()}


def paircheck(g, gt, tape, mixed):
    a = solve(g, tape, mixed)
    b = solve(gt, ((y,x) for x,y in tape), mixed)
    require(flipped(a) == b)
    require(list(flipped(a)[3]) == list(b[3]))
    c = solve(g, sweeps(tape), mixed)
    d = solve(g, sweeps(tape[::-1] + tape), mixed)
    e = solve(gt, sweeps([(y,x) for x,y in tape[::-1]]), mixed)
    # Equality of dictionaries ignores interleaving, compares every per-key event.
    require(c == d and flipped(c) == e)
    replay=tape[::-1]+tape
    require(without_pairs(g,replay,mixed,sweeps(replay))==c[:3])
    swap = solve(g, reversed(tape), mixed)
    require(max(a[0],swap[0]) <= 2*min(a[0],swap[0]))
    return a[0], swap[0], c[0]


def exhaustive():
    checks = equal = tight = 0
    for n in (2,3):
        population = list(product(range(n), repeat=2))
        if n == 2:
            orders = [list(p) for k in range(1,5) for p in permutations(population,k)]
        else:
            orders = [population, population[::2]+population[1::2],
                      [(0,2),(0,1),(1,2),(2,2),(0,2)],
                      [(0,2),(1,2)], [(0,2),(0,1),(1,2)]]
        for mask in range(1 << (n*n)):
            edges = [e for k,e in enumerate(population) if mask >> k & 1]
            g = graph(n, edges)
            gt = graph(n, [(b,a) for a,b in edges])
            for tape in orders:
                for mixed in (False,True):
                    u,v,_ = paircheck(g,gt,tape,mixed)
                    checks += 1
                    equal += u == v
                    tight += max(u,v) == 2*min(u,v)
    return dict(graphs=528,checks=checks,equal=equal,sharp=tight)


def products():
    for m,n in product(range(1,9),repeat=2):
        a,b = list(range(m)),list(range(n))
        seq = list(cartesian(a+a,b+b))
        require(len(seq)==m*n and set(seq)==set(product(a,b)))
        for lo in range(0,len(seq),min(m,n)):
            block=seq[lo:lo+min(m,n)]
            require(all(len(set(v))==len(block) for v in zip(*block)))
        reference=list(sweeps(list(product(a,b))))
        for lo in range(0,len(seq),min(m,n)):
            end=lo+min(m,n)
            require(set(seq[lo:end])==set(reference[lo:end]))
    return 64


def fixture(n, edges, tape):
    g = graph(n, edges)
    gt = graph(n, [(b,a) for a,b in edges])
    return {kind:paircheck(g,gt,tape,kind=='meeting') for kind in ('direct','meeting')}


def examples():
    star=fixture(3,[(0,2),(1,2)],[(1,2),(0,2)])
    path=fixture(3,[(0,1),(1,2)],[(0,2),(0,1),(1,2)])
    neg=fixture(6,[(4,5)],[(0,2),(0,3),(1,2)])
    for r in [star,neg]:
        require(all(cost[:2]==(2,4) for cost in r.values()))
    require(path['meeting'][:2]==(2,4))
    # Two physical PSO lead orders, with the same ticket graph.
    # Triples x link k and k dst y. Inner key is hidden after projection.
    link, dst = [(0,4),(1,3)],[(3,2),(4,2)]
    left = [(x,y) for x,k in sorted(link) for j,y in dst if k==j]
    right = [(x,y) for j,y in sorted(dst) for x,k in link if k==j]
    require(left==right[::-1] and right==[(1,2),(0,2)])
    # N disjoint copies. Permit b pending at the boundary, then prioritize
    # the second half on those b copies. Both extreme formulas are attained.
    n=16
    edges=[(3*i+j,3*i+2) for i in range(n) for j in [0,1]]
    g=graph(3*n,edges)
    extremal=[]
    for b in range(n+1):
        def queue(good):
            first=[(3*i+int(good),3*i+2) for i in range(n)]
            other=[(3*i+int(not good),3*i+2) for i in range(n)]
            return first[:n-b]+other+first[n-b:]
        expected=(4*n-2*b,2*n+2*b)
        for mixed in (False,True):
            require(tuple(solve(g,queue(v),mixed)[0] for v in (False,True))==expected)
        if b in (0,1,4):
            extremal.append((b,*expected))
    return dict(columns=['given','reversed','color'],positiveStar=star,
                properMeeting=path,negativePath=neg,pending16=extremal)



def obstruction(roles, s, low, high, k):
    # Embed the old roles in the same relative ID order with room for
    # private leaves. All added IDs are distinct from all old roles.
    before=range(k-1)
    pred_low=range(k-1,2*(k-1))
    pred_high=range(2*(k-1),3*(k-1))
    between=range(3*(k-1)+low+1,3*(k-1)+low+2*k)
    def label(x):
        return 3*(k-1)+x+(2*k-1 if x>low else 0)
    x,y,z = label(s), label(low), label(high)
    edges = [(x,i) for i in before]+[(x,y)]
    edges += [(x,i) for i in between]+[(x,z)]
    edges += [(i,y) for i in pred_low]+[(i,z) for i in pred_high]
    g=graph(label(max(roles))+1,edges)
    f,r,_=g
    require(f[x][0][k-1]==(x,y) and f[x][0][3*k-1]==(x,z))
    require(r[y][0][k-1]==(y,x) and r[z][0][k-1]==(z,x))
    return g, label


def separate():
    # Compare every pair of permutations, with and without diagonal
    # tickets. Orient a conflicting incident pair onto a common left root.
    conflict=commute=diagonal=checks=0
    for axes in [([0,1],[2,3]),([0,1],[0,1]),([0,1],[1,2])]:
        tickets=list(product(*axes))
        roles=set(axes[0]+axes[1])
        data={}
        all_orders=list(permutations(tickets))
        for i,P in enumerate(all_orders):
            for Q in all_orders[i+1:]:
                witness=None
                for x in P:
                    for y in P:
                        if P.index(x)<P.index(y) and Q.index(x)>Q.index(y):
                            if x[0]==y[0] or x[1]==y[1]:
                                witness=(x,y)
                                break
                    if witness:
                        break
                if witness is None:
                    commute+=1
                    continue
                conflict+=1
                x,y=witness
                rev=x[0]!=y[0]
                root=x[int(rev)]
                lo,hi=sorted([x[1-int(rev)],y[1-int(rev)]])
                diagonal+=int(root in (lo,hi))
                bad,good=(P,Q) if x[1-int(rev)]==lo else (Q,P)
                for k in (9,41):
                    key=root,lo,hi,k
                    if key not in data:
                        data[key]=obstruction(roles,root,lo,hi,k)
                    g,label=data[key]
                    def lift(tape):
                        return [(label(a[int(rev)]),label(a[1-int(rev)])) for a in tape]
                    for mixed in (False,True):
                        large=solve(g,lift(bad),mixed)[0]//2
                        small=solve(g,lift(good),mixed)[0]//2
                        require(large>=2*k and small<=k+len(tickets)-2)
                        checks+=1
    return dict(conflict=conflict,commuting=commute,diagonalConflict=diagonal,checks=checks)

if __name__=='__main__':
    print(json.dumps(dict(examples=examples(),tests=exhaustive(),products=products(),obstruction=separate()),
                     sort_keys=True,indent=2))
