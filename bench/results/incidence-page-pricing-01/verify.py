"""Finite falsification checks on generated tiny binary relations only.

No matrix routines, probe planner or oracle from the other packets are used.
One bit of an integer represents one binary weight matrix when checking all
weight choices at once. Unknown entries are addressed in row-major order.
"""
from functools import cache
from itertools import combinations, product
from sys import argv


def require(ok, tag):
    if not ok:
        raise ValueError(tag)


def members(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length()-1
        mask ^= bit


def cells(rows, cols, n):
    return sum(1 << (i*n+j) for i in members(rows) for j in members(cols))


def margins(a, m, n):
    rows = tuple(((a >> (i*n)) & ((1 << n)-1)).bit_count() for i in range(m))
    cols = tuple(sum((a >> (i*n+j)) & 1 for i in range(m)) for j in range(n))
    return rows, cols


def slack(r, c, k):
    return sum(min(k, x) for x in c) - sum(r[:k])


def pieces(m, n):
    groups = {}
    for a in range(1 << (m*n)):
        r, c = margins(a, m, n)
        if r != tuple(sorted(r, reverse=True)) or c != tuple(sorted(c, reverse=True)):
            continue
        if min(c) == 0 or max(c) == m or min(slack(r,c,k) for k in range(1,m)) <= 0:
            continue
        groups.setdefault((r,c), []).append(a)
    return groups


def corners(r, c):
    m = len(r)
    for k in range(1, m):
        if slack(r, c, k) != 1 or r[k-1] <= r[k]:
            continue
        yield (1 << k)-1, sum(1<<j for j,d in enumerate(c) if d>=k), k, True
        yield (1 << m)-(1<<k), sum(1<<j for j,d in enumerate(c) if d<=k), k, False


@cache
def equal_scores(a, b, size):
    # Exact direct scores for every binary W. No switch criterion used here.
    return sum(1 << w for w in range(1 << size)
               if (a & w).bit_count() == (b & w).bit_count())


@cache
def observation(fillings, hidden, size):
    # Every indistinguishable pair constrains the possible score vectors.
    possible = (1 << (1 << size))-1
    for a, b in combinations(fillings, 2):
        if not (a^b) & ~hidden:
            possible &= equal_scores(a & ~b, b & ~a, size)
    return possible


def additive(r, c, i, j, m, n):
    first = (1 << (r*n+c)) | (1 << (i*n+j))
    second = (1 << (r*n+j)) | (1 << (i*n+c))
    return equal_scores(first, second, m*n)


def small():
    groups = plans = tests = 0
    for m,n in ((2,2), (2,3), (3,2), (3,3)):
        all_weights = (1 << (1 << (m*n)))-1
        for (r,c), fillings in pieces(m,n).items():
            groups += 1
            rectangles = list(corners(r,c))
            for u,v,k,high in rectangles:
                region = cells(u,v,n)
                for a in fillings:
                    defect = (region & (~a if high else a)).bit_count()
                    require(defect <= 1, ("defect",r,c,k,high,a))
            for u,v in product(range(1<<m),range(1<<n)):
                plans += 1
                tests += 1 << (m*n)
                actual = observation(tuple(fillings),cells(u,v,n),m*n)
                predicted = all_weights
                inside = any(not u & ~x and not v & ~y for x,y,_,_ in rectangles)
                if u and v and not inside:
                    i0, j0 = next(members(u)), next(members(v))
                    for i,j in product(members(u), members(v)):
                        if i!=i0 and j!=j0:
                            predicted &= additive(i0,j0,i,j,m,n)
                require(actual == predicted, ("score",r,c,u,v))
    print("small",groups,plans,tests,sep="\t")


def page_predictions(r, c, rows, cols, paid):
    m, n = len(rows), len(cols)
    all_weights = (1 << (1 << (m*n)))-1
    if all(not b & ~paid for b in rows) or all(not b & ~paid for b in cols):
        return all_weights
    for u,v,_,_ in corners(r,c):
        required = page_union(b for i,b in enumerate(rows) if not (u >> i)&1)
        required |= page_union(b for j,b in enumerate(cols) if not (v >> j)&1)
        if not required & ~paid:
            return all_weights
    possible = 0
    for i0,j0 in product(range(m),range(n)):
        fixed = all_weights
        for i,j in product(range(m),range(n)):
            if i0==i or j0==j:
                continue
            for p,q in product(members(rows[i]),members(cols[j])):
                if not paid & ((1<<p) | (1<<q)):
                    fixed &= additive(i0,j0,i,j,m,n)
        possible |= fixed
    return possible


def page_union(items):
    paid = 0
    for b in items:
        paid |= b
    return paid


def pages():
    layouts = [((1,2,4),(1,2,4)), ((3,5,6),(9,17,18)),
               ((1,3,2),(12,20,16)), ((0,3,5),(7,0,8)),
               ((7,12,17),(11,22,25)), ((1,1,3),(4,4,8))]
    plans = intervals = 0
    for (r,c),fillings in pieces(3,3).items():
        for rows,cols in layouts:
            for u,v,k,high in corners(r,c):
                for p in range(5):
                    I = [i+1 for i,b in enumerate(rows) if (b>>p)&1]
                    J = [c[j] for j,b in enumerate(cols) if (b>>p)&1]
                    free = all((u>>i)&1 for i,b in enumerate(rows) if (b>>p)&1)
                    free &= all((v>>j)&1 for j,b in enumerate(cols) if (b>>p)&1)
                    expected = (max(I,default=0)<=k<=min(J,default=3) if high
                                else max(J,default=0)<=k<min(I,default=4))
                    require(free==expected,("interval",r,c,k,p,high))
                    intervals += 1
            for paid in range(32):
                u = sum(1<<i for i,b in enumerate(rows) if b & ~paid)
                v = sum(1<<j for j,b in enumerate(cols) if b & ~paid)
                actual = observation(tuple(fillings),cells(u,v,3),9)
                predicted = page_predictions(r,c,rows,cols,paid)
                require(actual==predicted, ("page",r,c,rows,cols,paid))
                plans += 1
    print("pages",len(layouts),plans,plans*512,intervals,sep="\t")


def graph_masks(n):
    edges = list(combinations(range(n), 2))
    for mask in range(1<<len(edges)):
        yield [e for i,e in enumerate(edges) if (mask>>i)&1]


def frontier(menus):
    # Each list of menu items is a piece. Only page union costs are used.
    suffix = [0]*(len(menus)+1)
    for t in reversed(range(len(menus))):
        suffix[t] = suffix[t+1] | page_union(menus[t])
    best, left, width = {0:0}, 0, 0
    for t,menu in enumerate(menus):
        left |= page_union(menu)
        boundary = left & suffix[t+1]
        width = max(width,boundary.bit_count())
        after = {}
        for bought,total in best.items():
            for required in menu:
                carry = (required|bought) & boundary
                cost = total + (required & ~bought).bit_count()
                after[carry] = min(after.get(carry,cost),cost)
        best = after
    return best[0],width


def high_low():
    # All fillings for the four-by-four degree-only piece. Unlike the
    # symbolic argument this does not rely on an explicit matching witness.
    d = (3,3,2,2)
    rows = [[b for b in range(16) if b.bit_count()==x] for x in d]
    fillings = []
    for slots in product(*rows):
        a = sum(b << (4*i) for i,b in enumerate(slots))
        if margins(a,4,4)==(d,d):
            score = sum(d[i]*d[j] for i,j in product(range(4),repeat=2) if (a>>(4*i+j))&1)
            fillings.append((a,score))
    for u,v in product(range(16),repeat=2):
        known = 65535 ^ cells(u,v,4)
        answers = {}
        exact = True
        for a,score in fillings:
            key = a & known
            exact &= answers.setdefault(key,score)==score
        expected = any(not (side & group) for side in (u,v) for group in (3,12))
        require(exact==expected, ("degree",u,v))
    return len(fillings)


def hard():
    from itertools import permutations
    n = 4
    matrices = [sum(1<<(i*n+j) for i,j in enumerate(p)) for p in permutations(range(n))]
    count = 0
    for edges in graph_masks(n):
        w = sum((1<<(u*n+v)) | (1<<(v*n+u)) for u,v in edges)
        covers = []
        for paid in range(1<<n):
            missing = ((1<<n)-1)^paid
            known = (1<<(n*n))-1 ^ cells(missing,missing,n)
            answers = {}
            exact = True
            for a in matrices:
                key = a & known
                score = (a&w).bit_count()
                exact &= answers.setdefault(key,score)==score
            cover = all(paid & ((1<<u)|(1<<v)) for u,v in edges)
            require(exact==cover,("permutation",w,paid))
            if cover:
                covers.append(paid.bit_count())
        # The degree-only Vertex Cover chain has two row alternatives and
        # two private two-page column alternatives per edge.
        menus = [(1<<u,1<<v,3<<(n+4*i),3<<(n+4*i+2)) for i,(u,v) in enumerate(edges)]
        require(frontier(menus)[0]==min(covers),("chain",edges))
        degree = [sum(v in edge for edge in edges) for v in range(n)]
        if min(degree)==0:
            continue
        count += 1
        # The local class condition above is checked exhaustively for D=2.
        # For D=3 the comparison below tests its page-price consequence.
        D = [max(2,d) for d in degree]
        menu = [[0,0,0,0] for _ in range(n)]
        for e,(u,v) in enumerate(edges):
            for label in range(2):
                page = 1<<(2*e+label)
                menu[u][label] |= page
                menu[v][1-label] |= page
        next_bit = 2*len(edges)
        for v,d in enumerate(degree):
            for arm in range(4):
                extra = D[v]-d if arm<2 else D[v]
                menu[v][arm] |= ((1<<extra)-1)<<next_bit
                next_bit += extra
        union_min = min(page_union(choice).bit_count() for choice in product(*menu))
        cut = max(sum(((x>>u)^(x>>v))&1 for u,v in edges) for x in range(1<<n))
        require(union_min == sum(D)-cut == frontier(menu)[0], ("cut",edges))
    # Unit-price adjacent boundary counterexample. X=1,Y=2,W=4.
    tiny = [(1,24,96,384),(3,4,1536,6144),(2,24576,98304,393216)]
    greedy = page_union(min(menu,key=int.bit_count) for menu in tiny).bit_count()
    require(greedy==3 and frontier(tiny)==(2,1),"adjacent")
    print("hard",high_low(),1<<(n*(n-1)//2),count,greedy,*frontier(tiny),sep="\t")


if __name__=="__main__":
    {"small":small,"pages":pages,"hard":hard}[argv[1]]()
