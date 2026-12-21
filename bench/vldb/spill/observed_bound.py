"""Exact primal and dual regrets for a hidden block of miss bytes."""
from functools import lru_cache
from itertools import combinations,combinations_with_replacement


def weights(costs,total):
    if not costs or costs[0]!=0 or total<=0 or costs[-1]>total:
        raise ValueError("normalize a nonempty bounded price list")
    jumps = [y-x for x,y in zip(costs,costs[1:])]
    if any(d<=0 for d in jumps):
        raise ValueError("net prices must strictly increase")
    numerator = 2*total*costs[-1]-costs[-1]**2-sum(d*d for d in jumps)
    if numerator%2:
        raise ValueError("integer identity")
    return (*jumps,total-costs[-1]), numerator//2


def verify(costs,total,exhaustive=False):
    mass,price = weights(costs,total)
    k = len(costs)-1
    losses = [0]*(k+1)
    dual = [0]*(k+1)
    # Columns 1..k have one jump. The final column has none.
    for i,weight in enumerate(mass,1):
        values = [total*(j>=i)-c for j,c in enumerate(costs)]
        opt = max(values)
        regret = [opt-v for v in values]
        expected = sum(w*x for w,x in zip(mass,regret,strict=True))
        if expected!=price:
            raise ValueError("learner fails at an extreme point")
        for j,r in enumerate(regret):
            losses[j] = max(losses[j],r)
            dual[j] += r*weight
    if any(v!=price for v in dual):
        raise ValueError("dual witness fails")
    count = 0
    if exhaustive:
        # Also check every integer distribution of the miss bytes,
        # including those with several gaps and no full jump.
        for points in combinations_with_replacement(range(total+1),k):
            values = [b-c for b,c in zip((0,*points),costs,strict=True)]
            opt = max(values)
            regret = sum(w*(opt-v) for w,v in zip(mass,values,strict=True))
            if regret>price:
                raise ValueError("nonextreme cost is worse")
            count += 1
    return dict(mass=mass,total=total,numerator=price,deterministic=min(losses),
                max_losses=losses,curves=count)


@lru_cache(maxsize=1)
def tiny():
    systems = curves = 0
    for total in range(1,8):
        for k in range(1,total+1):
            for tail in combinations(range(1,total+1),k):
                result = verify((0,*tail),total,True)
                systems += 1
                curves += result["curves"]
    return dict(systems=systems,curves=curves)


def fixture():
    return verify(tuple(40*j for j in range(15)),1000)
