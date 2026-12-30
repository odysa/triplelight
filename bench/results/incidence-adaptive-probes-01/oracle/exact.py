"""Decision-tree oracle by complete binary realizations. No margin optimizer is imported."""
from collections import Counter, defaultdict
from functools import cache
from hashlib import sha256
from itertools import combinations
import json
import sys


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def packed(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def spectrum(counts):
    return sorted(counts.items())


def matrices(rows, cols, supplied=None):
    """Enumerate labeled row subsets while respecting outstanding column capacities."""
    def visit(i, owed, prefix):
        if i == len(rows):
            if not any(owed):
                yield prefix
            return
        remaining = len(rows)-i
        mandatory = tuple(j for j,n in enumerate(owed) if n==remaining)
        available = tuple(j for j,n in enumerate(owed) if 0<n<remaining)
        needed = rows[i]-len(mandatory)
        if not 0 <= needed <= len(available):
            return
        for choice in combinations(available,needed):
            word = sum(1<<j for j in mandatory+choice)
            demand = tuple(n-((word>>j)&1) for j,n in enumerate(owed))
            yield from visit(i+1,demand,prefix+(word,))

    m,n = len(rows),len(cols)
    check(m+n<=(12 if supplied is None else 17) and sum(rows)==sum(cols), "dimension or degree sum")
    check(all(type(v) is int and 0<=v<=n for v in rows) and
          all(type(v) is int and 0<=v<=m for v in cols), "invalid degree")
    candidates = visit(0,cols,()) if supplied is None else supplied
    for index,r in enumerate(candidates):
        check(len(r)==m and all(0<=v<1<<n for v in r),"invalid labeled incidence")
        check(index<1024,"completion limit")
        c = tuple(sum(((x>>j)&1)<<i for i,x in enumerate(r)) for j in range(n))
        check(tuple(x.bit_count() for x in r+c)==rows+cols,"bad filling")
        edges = [(i,j) for i in range(m) for j in range(n) if r[i]>>j&1]
        yield r+c, sum(rows[i]*cols[j] for i,j in edges), sum(1<<(n*i+j) for i,j in edges)


class Worlds:
    """A state is precisely the bit set of completions agreeing with all past replies."""
    def __init__(self, rows, cols, supplied=None):
        self.m,self.n = len(rows),len(cols)
        self.price = rows+cols
        worlds = tuple(matrices(rows,cols,supplied))
        check(worlds and len(set(worlds))==len(worlds),"no or duplicate worlds")
        self.responses,self.answers,self.edges = zip(*worlds,strict=True)
        self.all = (1<<len(worlds))-1
        self.rows = (1<<len(rows))-1
        self.both = (1<<len(self.price))-1
        self.axes = {"rows": self.rows, "cols": self.both ^ self.rows,"both":self.both}
        self.partition = tuple(self.split(labels) for labels in zip(*self.responses,strict=True))
        self.totals = dict(self.split(self.answers))
        self.initial = tuple(self.cost(self.all,i,"dynamic") for i in range(len(self.price)))

    @staticmethod
    def split(values):
        groups = defaultdict(int)
        for index, response in enumerate(values):
            groups[response] |= 1<<index
        return tuple(sorted(groups.items()))

    def known(self, state):
        representative = (state & -state).bit_length()-1
        verdict = self.totals[self.answers[representative]]
        return state & ~verdict == 0

    def cost(self,state,i,fee):
        if fee=="whole":
            return self.price[i]
        if fee=="initial":
            return self.initial[i]
        if fee=="skip":
            return self.price[i] if len(self.children(state,i))>1 else 0
        check(fee=="dynamic","fee")
        always = -1
        for value,worlds in self.partition[i]:
            if state & worlds:
                always &= value
        return self.price[i]-always.bit_count()

    def children(self,state,i):
        return tuple(state & worlds for value,worlds in self.partition[i] if state&worlds)

    def ordered(self,schedule,fee,stop):
        costs = Counter()
        def walk(state,k,paid):
            if k==len(schedule) or (stop and self.known(state)):
                check(self.known(state),"insufficient schedule")
                costs[paid]+=state.bit_count()
                return
            i=schedule[k]
            price=self.cost(state,i,fee)
            for child in self.children(state,i):
                walk(child,k+1,paid+price)
        walk(self.all,0,0)
        return spectrum(costs)

    def optimize(self,axis,fee,average=False):
        """Solve exactly, then replay the resulting policy on every terminal leaf."""
        solved={}
        combine = sum if average else max

        def weight(state):
            return state.bit_count() if average else 1
        actions=sorted((i for i in range(len(self.price)) if self.axes[axis]>>i&1),
                       key=self.price.__getitem__)

        def solve(state):
            if self.known(state):
                return 0
            if state in solved:
                return solved[state][0]
            best = weight(state)*sum(self.price)+1
            selected = None
            for i in actions:
                price = weight(state)*self.cost(state,i,fee)
                if price>=best:
                    continue
                branch = self.children(state,i)
                if len(branch)<2:
                    continue
                subtotal = 0
                # A partial maximum or sum can already rule out a candidate.
                for part in sorted(branch,key=int.bit_count,reverse=True):
                    subtotal=combine((subtotal,solve(part)))
                    if price+subtotal>=best:
                        break
                if price+subtotal<best:
                    best,selected=price+subtotal,i
            check(selected is not None,"unresolved answer")
            check(len(solved)<200000,"state limit")
            solved[state]=best,selected
            return best

        optimum=solve(self.all)
        cost_counts=Counter()
        tree=sha256()
        def replay(state,tested,paid):
            if self.known(state):
                cost_counts[paid]+=state.bit_count()
                return 0
            claimed,i=solved[state]
            check(self.axes[axis]>>i&1 and not tested>>i&1,"illegal probe")
            fee_now=self.cost(state,i,fee)
            tree.update(packed([hex(state),i,fee_now]))
            branch=self.children(state,i)
            check(sum(branch)==state and len(branch)>1,"bad partition")
            seen=weight(state)*fee_now+combine(replay(s,tested|1<<i,paid+fee_now) for s in branch)
            check(claimed==seen,"Bellman replay mismatch")
            return seen

        check(replay(self.all,0,0)==optimum and sum(cost_counts.values())==len(self.answers),
              "incomplete tree")
        total = sum(price*n for price,n in cost_counts.items())
        check((total if average else max(cost_counts))==optimum,"policy cost")
        return dict(worst=max(cost_counts), total=total, states=len(solved),
                    first=solved.get(self.all,(0,None))[1],
                    costs=spectrum(cost_counts),tree=tree.hexdigest())

    def fixed(self):
        """A certificate must distinguish its completion from every unlike answer."""
        requirements=[set() for _ in self.answers]
        for j, value in enumerate(self.answers):
            for i in range(j):
                if self.answers[i]!=value:
                    diff=sum(1<<k for k,(a,b) in
                             enumerate(zip(self.responses[i],self.responses[j],strict=True)) if a!=b)
                    requirements[i].add(diff)
                    requirements[j].add(diff)
        joint=set().union(*requirements)
        masks=range(self.both+1)
        safe=[p for p in masks if all(p&diff for diff in joint)]
        result={}
        for fee,prices in (("whole",self.price),("initial",self.initial)):
            cost=[sum(c for i,c in enumerate(prices) if p>>i&1) for p in masks]
            order=sorted(masks,key=cost.__getitem__)

            @cache
            def cheapest(differences):
                return next(cost[p] for p in order if all(p&d for d in differences))

            result[fee]={axis:min((cost[p],p) for p in safe if not p&~allowed)
                         for axis,allowed in self.axes.items()}
            result[fee]["certificate"]=spectrum(Counter(cheapest(frozenset(u)) for u in requirements))

        def union(p):
            visible=sum(1<<(i*self.n+j) for i in range(self.m) for j in range(self.n)
                        if p>>i&1 or p>>(self.m+j)&1)
            return max((visible&edges).bit_count() for edges in self.edges)
        result['union']=min((union(p),p) for p in safe)
        return result


def run(rows,cols,schedule=None):
    worlds=Worlds(rows,cols)
    fixed=worlds.fixed()
    trials={}
    for fee in ("whole","initial","dynamic"):
        trials[fee]={axis:worlds.optimize(axis,fee) for axis in worlds.axes}
    for axis in worlds.axes:
        top=trials["whole"][axis]["worst"]
        base=trials["initial"][axis]["worst"]
        bottom=trials["dynamic"][axis]["worst"]
        check(top>=base>=bottom and top<=fixed["whole"][axis][0] and
              base<=fixed["initial"][axis][0],"price bounds")
    expected={fee:worlds.optimize("both",fee,True) for fee in ("whole","dynamic")}
    for fee,policy in expected.items():
        check(policy["total"]<=trials[fee]["both"]["total"],"expected objective")
    result=dict(expected=expected,rows=rows,cols=cols,count=len(worlds.answers),answers=spectrum(Counter(worlds.answers)),
                fixed=fixed,adaptive=trials)
    if schedule is not None:
        order={}
        for fee in ("whole","dynamic","skip"):
            order[fee]={"stop":worlds.ordered(schedule,fee,True),
                        "complete":worlds.ordered(schedule,fee,False)}
        result["prescribed"]=dict(order=schedule,read=order)
    return result


def main(profile):
    if profile=="tiny":
        return dict(zero=run((),(0,)),unique=run((2,1),(2,1)),
                    constant=run((1,1),(1,1)),stair=run((3,2,2,1),(3,2,2,1)))
    if profile=="seed":
        return run((5,4,4,1),(3,3,2,2,2,2),(3,4,5))
    if profile=="padding":
        return run((7,6,5,5,2),(5,4,4,3,3,3,3),(4,6,7))
    if profile=="boundary":
        return run((6,6,5,5,1),(4,4,3,3,3,3,3),(4,5,6))
    raise ValueError("expected tiny|seed|padding|boundary")


if __name__=="__main__":
    profile,=sys.argv[1:]
    sys.stdout.buffer.write(packed(main(profile))+b"\n")
