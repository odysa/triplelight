"""Labeled world counts by remaining column capacities. No policy search here."""
from functools import cache
from itertools import combinations
import json
import sys


def count(rows,cols):
    @cache
    def solve(i, capacities):
        if i==len(rows):
            return int(not any(capacities))
        # Do not quotient distinct columns. Only the cached suffix depends
        # solely on the sorted capacity vector.
        force=sum(v==len(rows)-i for v in capacities)
        eligible=sum(v>0 for v in capacities)
        k=rows[i]-force
        if not 0<=k<=eligible-force:
            return 0
        total=0
        for chosen in combinations(range(force,eligible),k):
            new=list(capacities)
            for j in range(force):
                new[j]-=1
            for j in chosen:
                new[j]-=1
            total+=solve(i+1,tuple(sorted(new,reverse=True)))
        return total
    return solve(0,tuple(sorted(cols,reverse=True)))


def census(t):
    if not 2<=t<=6:
        raise ValueError("supported size 2..6")
    rows=(t+2,)*t+(t+1,)*t
    cols=(t+1,)*(2*t+1)
    # Fix the single low target, or a high target and designated upper hole.
    low=(2*t+1)*count(rows,cols[:-1]+(t,))
    p=t*t*count((t+3,)+rows[1:],cols)
    q=t*t*count((t+2,)+rows[:-1],cols)
    high=p+q
    total=low+high
    if min(low,p,q)<=0 or low*t*t!=p*(t+3)+q*(t+2):
        raise ValueError("switch census")
    record=dict(t=t,low=low,high_P=p,high_Q=q,total=total)
    if t>=3:
        record['whole_sum']=total+2*t*high
        record['dynamic_sum']=total+(2*t-1)*high
    return record


if __name__=='__main__':
    print(json.dumps([census(int(s)) for s in sys.argv[1:]],sort_keys=True,separators=(',',':')))
