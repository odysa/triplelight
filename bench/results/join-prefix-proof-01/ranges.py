"""Kosaraju using removable unused intervals. No implicit label-by-gap graph is expanded."""
from bisect import bisect_left,bisect_right


class Tree:
    def __init__(self,ends):
        self.base=1<<(max(1,len(ends))-1).bit_length()
        a=self.a=[-1]*(2*self.base)
        a[self.base:self.base+len(ends)]=ends
        for i in reversed(range(1,self.base)):
            a[i]=max(a[2*i],a[2*i+1])

    def erase(self,pos):
        a=self.a
        j=self.base+pos
        a[j]=-1
        j//=2
        while j:
            a[j]=max(a[2*j],a[2*j+1])
            j//=2

    def first_at_least(self,point):
        a=self.a
        if a[1]<point:
            return None
        i=1
        while i<self.base:
            i*=2
            if a[i]<point:
                i+=1
        return i-self.base


def dfs(order,successors,erase,n,post=None):
    labels=[-1]*n
    for root in order:
        if labels[root]>=0:
            continue
        labels[root]=root
        erase(root)
        stack=[(root,iter(successors(root)))]
        while stack:
            u,iterator=stack[-1]
            v=next(iterator,None)
            if v is None:
                stack.pop()
                if post is not None:
                    post.append(u)
            elif labels[v]<0:
                labels[v]=root
                erase(v)
                stack.append((v,iter(successors(v))))
    return labels


def compressed_scc(k,gaps):
    # Gaps are triples (left, right, used), right inclusive, used sorted.
    n=k+len(gaps)
    row_runs=[[] for _ in gaps]
    used_by=[[] for _ in range(k)]
    runs=[]
    for j,(left,right,used) in enumerate(gaps):
        assert 0<=left<=right+1<=k
        start=left
        for a in used:
            assert start<=a<=right
            if start<a:
                runs.append((start,a-1,j))
            used_by[a].append(k+j)
            start=a+1
        if start<=right:
            runs.append((start,right,j))
    runs.sort()
    for i,(_,_,j) in enumerate(runs):
        row_runs[j].append(i)
    stabbing=Tree([right for _,right,_ in runs])

    def successors(v):
        if v>=k:
            yield from gaps[v-k][2]
        else:
            while True:
                i=stabbing.first_at_least(v)
                if i is None or runs[i][0]>v:
                    break
                yield k+runs[i][2]

    def hide_gap(v):
        if v>=k:
            for i in row_runs[v-k]:
                stabbing.erase(i)

    post=[]
    dfs(range(n),successors,hide_gap,n,post)
    remaining=Tree(list(range(k)))

    def predecessors(v):
        if v<k:
            yield from used_by[v]
        else:
            for t in row_runs[v-k]:
                left,right,_=runs[t]
                while True:
                    i=remaining.first_at_least(left)
                    if i is None or i>right:
                        break
                    yield i

    def hide_label(v):
        if v<k:
            remaining.erase(v)

    roots=dfs(reversed(post),predecessors,hide_label,n)
    first={}
    return [first.setdefault(x,i) for i,x in enumerate(roots)]


def equalities(k,gaps):
    """Return a linear set of pairs of labels whose weights must agree."""
    cc=compressed_scc(k,gaps)
    labels={}
    for i,c in enumerate(cc[:k]):
        labels.setdefault(c,[]).append(i)
    coverage={c:[0]*len(members) for c,members in labels.items()}
    bounds=[]
    for v,(left,right,_) in enumerate(gaps,k):
        c=cc[v]
        if c not in labels:
            bounds.append(None)
            continue
        ids=labels[c]
        l=bisect_left(ids,left)
        r=bisect_right(ids,right)-1
        assert l<r
        bounds.append((l,r))
        coverage[c][l]+=1
        coverage[c][r]-=1
    pairs=[]
    for c,ids in labels.items():
        d=coverage[c]
        count=0
        for j in range(len(ids)-1):
            count+=d[j]
            assert count>=1
            d[j]=count
            if count>=2:
                pairs.append((ids[j],ids[j+1]))
    for v,(_,_,used) in enumerate(gaps,k):
        if bounds[v-k] is None:
            continue
        c=cc[v]
        ids=labels[c]
        l,r=bounds[v-k]
        for y in used:
            if cc[y]==c:
                continue
            j=bisect_left(ids,y)-1
            if l<=j<r and coverage[c][j]>=2:
                pairs.append((ids[j],y))
    return pairs


if __name__=="__main__":
    import json
    n=4096
    gaps=[(0,n-1,(i,)) for i in range(n)]
    pairs=equalities(n,gaps)
    assert pairs==[(a,a+1) for a in range(n-1)]
    print(json.dumps(dict(rows=n,labels=n,potential_edges=n*n,used=n,
                          unused_runs=2*(n-1),equality_pairs=len(pairs)),indent=2))
