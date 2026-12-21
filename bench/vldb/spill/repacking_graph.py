"""Exhaust every coordinate-monotone transition matrix through five slots."""
from itertools import combinations_with_replacement, product

from .repacking import paths


def relax(start, domain, legal):
    # Independent bounded relaxation. Revisiting a state adds a positive
    # number of moves, so a best walk is simple.
    dist = {start: (0, 0, ())}
    for _ in range(len(domain)-1):
        following = dist.copy()
        for x, (depth, cost, path) in dist.items():
            for y in domain:
                if legal(x,y):
                    option = (depth+1, cost+y, (*path,y))
                    if y not in following or option < following[y]:
                        following[y] = option
        if following == dist:
            break
        dist = following
    return {k:v[2] for k,v in dist.items()}


def verify():
    graphs = starts = reachable = stopped = two = 0
    for n in range(1,6):
        # A nonincreasing vector of n cut positions describes every
        # binary relation downwards closed in both coordinates.
        for cuts in combinations_with_replacement(range(n+1),n):
            graphs += 1
            def legal(x,y):
                return y <= cuts[n-x]
            for mask in product((False,True),repeat=n):
                safe = [i+1 for i,v in enumerate(mask) if v]
                for start in safe:
                    starts += 1
                    reference = relax(start, safe, legal)
                    if dict(paths(start,safe,legal)) != reference:
                        raise ValueError("prefix reachability disagrees with explicit relaxation")
                    small = min(safe)
                    for last in safe:
                        if start == last:
                            path = ()
                        elif legal(start,last):
                            path = (last,)
                        elif legal(start,small) and legal(small,last):
                            path = (small,last)
                            two += 1
                        else:
                            path = None
                        if reference.get(last) != path:
                            raise ValueError("two-move optimality disagrees with relaxation")
                        reachable += path is not None
                        stopped += path is None
    return dict(matrices=graphs, starts=starts, reachable=reachable, unreachable=stopped, two=two)


if __name__ == "__main__":
    print(verify())
