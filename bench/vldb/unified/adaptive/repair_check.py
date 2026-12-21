"""Independent bitset oracle for a shifted or reflected degree pairing."""
from panel import require


def residual(rows,cols):
    """Return unmatched counts at zero and the best positive rotation.

    For an edge (s,o) and every slot i of s, rotate the occupancy bits
    for o back by i positions. Their union gives the set of feasible
    shifts. Add those sets in bit-sliced binary and extract both maxima.
    """
    n=sum(cols)
    universe=(1<<n)-1
    lanes=[0]*n.bit_length()

    def rotate(x,k):
        return ((x>>k)|(x<<(n-k)))&universe

    # Rotate by powers of two to cover each row length in log steps.
    slots=[]
    lo=0
    for count in cols:
        slots.append(((1<<count)-1)<<lo)
        lo+=count
    lo=0
    for neighbors in rows:
        for rank in neighbors:
            m=len(neighbors)
            data=rotate(slots[rank],lo)
            extent=1
            while extent<m:
                add=min(extent,m-extent)
                data|=rotate(data,add)
                extent+=add
            for i,old in enumerate(lanes):
                lanes[i],data=old^data,old&data
                if data==0:
                    break
        lo+=len(neighbors)
    zero=sum((lane&1)<<i for i,lane in enumerate(lanes))
    eligible=universe&~1
    best=0
    for i,lane in reversed(list(enumerate(lanes))):
        if lane&eligible:
            best|=1<<i
            eligible&=lane
    return n-zero,n-best


def best(rows,cols):
    """Return bytes beyond the run lanes and the fewest moves on ties."""
    n=sum(cols)
    bits=(n-1).bit_length()
    flipped=[[len(cols)-1-o for o in row] for row in rows]
    def candidates():
        for neighbors,degrees in [(rows,cols),(flipped,cols[::-1])]:
            for shifted,moved in enumerate(residual(neighbors,degrees)):
                yield ((moved*bits+7)//8+int(moved>=15)+shifted,moved)
    return min(candidates())


def support(tag,count):
    r=tag>>4
    return r+count if r==15 else r


def permutation(n,moved,packed):
    """Recover successor slots from record maxima and check all cycles."""
    require(2<=moved<=n,"residual size")
    bits=(n-1).bit_length()
    word=(1<<bits)-1
    order=[(packed>>(bits*i))&word for i in range(moved)]
    require(max(order)<n and len(set(order))==moved,"residual position")
    boundaries=[]
    leader=-1
    for i,x in enumerate(order):
        if x>leader:
            boundaries.append(i)
            leader=x
    result=list(range(n))
    boundaries.append(moved)
    for begin,end in zip(boundaries,boundaries[1:]):
        require(end-begin>=2,"single-slot cycle")
        for i in range(begin,end):
            result[order[i]]=order[i+1 if i+1<end else begin]
    return result


def block(name,number):
    """Disjoint 128-edge fragments varying either switch count or multiplicities."""
    if name=="parallel":
        # The natural uncorrected pairing covers a requested cell twice
        # in the first subgraph. Half of these blocks are reflected.
        for j in range(32):
            for s,o in [(0,0),(0,1),(1,int(j!=0)),(2,2)]:
                x,y=3*j+s,3*j+o
                yield x,95-y if number%2 else y
        return
    require(name=="sweep","unknown pattern")
    count=number%33
    for s in range(64):
        left,right=s,(s+1)%64
        if s<count:
            left=(33+s)%64
        if 32<=s<32+count:
            right=s-32
        yield s,left
        yield s,right
