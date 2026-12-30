"""Exact tiny fixed-list oracle based solely on observed postings and answers.

Rows and columns retain input labels. Bit i in a probe mask buys row i, and
bit m+j buys column j. Cell bits in completions use the index i*n+j.
"""
from itertools import combinations
import json
import sys


def require(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def completions(rows, columns):
    """Enumerate all binary fillings, using only row subsets and capacities."""
    m,n=len(rows),len(columns)
    require(all(type(x) is int and 0<=x<=n for x in rows),"row degree")
    require(all(type(x) is int and 0<=x<=m for x in columns),"column degree")
    require(sum(rows)==sum(columns),"degree sums")
    left=list(columns)
    def visit(i,bits):
        if i==m:
            if not any(left):
                yield bits
            return
        forced=[j for j,c in enumerate(left) if c==m-i]
        optional=[j for j,c in enumerate(left) if 0<c<m-i]
        take=rows[i]-len(forced)
        if not 0<=take<=len(optional):
            return
        for tail in combinations(optional,take):
            cell_mask=bits
            for j in (*forced,*tail):
                left[j]-=1
                cell_mask|=1<<(i*n+j)
            yield from visit(i+1,cell_mask)
            for j in (*forced,*tail):
                left[j]+=1
    yield from visit(0,0)


def lines(m,n):
    return [sum(1<<(i*n+j) for j in range(n)) for i in range(m)] + [
        sum(1<<(i*n+j) for i in range(m)) for j in range(n)]


def subset_sums(numbers, combine):
    values=[0]
    for value in numbers:
        values+=[combine(old,value) for old in values]
    return values


class Projection:
    """The answer side has no knowledge of cuts, pivots or score structure."""
    def __init__(self, rows, columns):
        self.m,self.n=len(rows),len(columns)
        require(self.m+self.n<=12,"tiny oracle supports at most 12 labeled lists")
        self.worlds=tuple(completions(rows,columns))
        require(bool(self.worlds),"infeasible degrees")
        self.visible=subset_sums(lines(self.m,self.n),int.__or__)

    def evaluate(self, cells, moduli=None):
        """cells[i][j] is an integer or a tuple of integer coordinates."""
        require(len(cells)==self.m and all(len(row)==self.n for row in cells),"score shape")
        values=[(x,) if type(x) is int else tuple(x) for row in cells for x in row]
        d=len(values[0]) if values else len(moduli or (0,))
        require(all(len(v)==d and all(type(x) is int for x in v) for v in values),"score dimensions")
        moduli=(0,)*d if moduli is None else tuple(moduli)
        require(len(moduli)==d and all(type(p) is int and p>=0 for p in moduli),"moduli")
        def total(world):
            selected=[v for j,v in enumerate(values) if world>>j&1]
            s=tuple(sum(v[j] for v in selected) for j in range(d))
            return tuple(x%p if p else x for x,p in zip(s,moduli))
        return [total(w) for w in self.worlds]

    def conflict(self, paid, answers):
        observed=self.visible[paid]
        history={}
        for bits,ans in zip(self.worlds,answers,strict=True):
            before=history.setdefault(bits&observed,(bits,ans))
            if before[1]!=ans:
                return before,(bits,ans)
        return None

    def valid(self, answers):
        return tuple(p for p in range(len(self.visible)) if self.conflict(p,answers) is None)

    def optimum(self, cells, prices, moduli=None):
        require(len(prices)==self.m+self.n and all(type(x) is int and x>=0 for x in prices),"prices")
        answers=self.evaluate(cells,moduli)
        valid=self.valid(answers)
        costs=subset_sums(prices,int.__add__)
        cost=min(costs[p] for p in valid)
        return dict(completions=len(answers),distinct=len(set(answers)),valid_count=len(valid),
                    optimum=cost,plans=[p for p in valid if costs[p]==cost])


def products(rows, columns, batch):
    require(all(len(a)==len(rows) and len(b)==len(columns) for a,b in batch),"rank-one dimensions")
    return [[tuple(a[i]*b[j] for a,b in batch) for j in range(len(columns))] for i in range(len(rows))]


def run(spec):
    rows,columns=spec["rows"],spec["columns"]
    require(("scores" in spec)!=("batch" in spec),"supply scores or batch")
    cells=spec["scores"] if "scores" in spec else products(rows,columns,spec["batch"])
    return Projection(rows,columns).optimum(cells,spec["prices"],spec.get("moduli"))


if __name__=="__main__":
    for line in sys.stdin:
        print(json.dumps(run(json.loads(line)),sort_keys=True))
