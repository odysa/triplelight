"""Small oracle on real sorted runs with exact posting coordinates."""
from collections import Counter,defaultdict
from itertools import chain,combinations_with_replacement,product
from pathlib import Path
import argparse
import json,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from check import expected
from coordinates import disclosure, recoverable


def trial(m, lengths):
    from itertools import combinations
    rows=list(product(*(combinations(range(m),l) for l in lengths)))
    supplies=[tuple(sorted(chain(*v))) for v in rows]
    total=Counter()
    for visible in product(range(3),repeat=sum(lengths)):
        v=[i for i,z in enumerate(visible) if z==1]
        r=[i for i,z in enumerate(visible) if z==2]
        groups=defaultdict(list)
        for s,rs in zip(supplies,rows,strict=True):
            d=disclosure(rs,v,r)
            groups[(s,d)].append(rs)
        for options in groups.values():
            answer=expected(m,options)
            if len(options)>1:
                total["ambiguous"]+=1
            total["profiles"]+=1
            for rs in options:
                result=recoverable(m,rs,v,r)
                if result != answer:
                    raise AssertionError((m,rs,v,r,result,answer,options[:5]))
                total["fillings"]+=1
    return total


def main():
    a=argparse.ArgumentParser()
    a.add_argument("--small",action="store_true")
    tiny=a.parse_args().small
    # Seeing a at slot 1 permits baa and aab. Knowing that it
    # was the second a permits only aab.
    rows=((0,),(0,),(1,))
    if (recoverable(2,rows,[1])!=(0,0) or
        recoverable(2,rows,ranked=[1])!=(0,1)):
        raise AssertionError("coordinates carry order information")
    for m in ([3] if tiny else [2,3,4]):
        total=Counter()
        for k in range(1,4):
            # Keep subject order in this test. Coordinates are global
            # within a block and therefore depend on it.
            for lens in product(range(1,m+1),repeat=k):
                if sum(lens) <= (3 if tiny else 5):
                    total.update(trial(m,lens))
        print(json.dumps(dict(labels=m,**total),sort_keys=True),flush=True)


if __name__ == "__main__":
    main()
