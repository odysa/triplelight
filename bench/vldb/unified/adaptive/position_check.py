"""Independently recover every local relation and test all circular shifts."""
from collections import Counter,defaultdict
import struct

import axis_check
import page_check
import occurrence_check as occurrence
import joint_check
import private_check
import repair_check as repair
from panel import require

LOCAL=("positions","products","aligned")
FEES={"maplate":None,"mapstrict":0,"fixlate":None,"fixstrict":0}
ARMS=(*LOCAL,"maplate","mapstrict")
REPAIR=("repaired","fixlate","fixstrict")
DIRECT="occurrences"
JOINT={"occurlate":None,"occurstrict":0,"occurpriced":64}
FEES.update(JOINT)
ALL=(*ARMS,*REPAIR,DIRECT,*JOINT)
SHAPES=("planes","dense","complete","interval","coupled","patched")


def shifts(neighbors,cols):
    """All shifts of the column occurrence order that realize these rows.

    Keep n viable shift positions as a single integer. For every slot in
    each row, require membership in a requested column. Consecutive slots
    in the row must also map to different columns. A whole circuit would
    require more than the degree's distinct neighbors.
    """
    n=sum(cols)
    mask=(1<<n)-1
    valid=mask
    starts=offset=0
    slots=[]
    for count in cols:
        slots.append(((1<<count)-1)<<offset)
        offset+=count
        starts|=1<<(offset-1)
    at=0
    for row in neighbors:
        allow=sum(slots[j] for j in row)
        for i in range(len(row)):
            need=allow if i+1==len(row) else allow&starts
            valid&=(need>>at)|(need<<(n-at))
            if not valid:
                return 0
            at+=1
    return valid


def costs(pairs,dims,arm,record=None):
    n=len(pairs)
    a,b=dims
    step=(n+7)//8
    marks=[n%a!=0,n%b!=0]
    neighbors=[[] for _ in range(a)]
    cols=[0]*b
    for x,y in pairs:
        neighbors[x].append(y)
        cols[y]+=1
    marks[0]|=any(len(row)!=len(neighbors[0]) for row in neighbors)
    marks[1]|=any(c!=cols[0] for c in cols)
    price=min((a*b+7)//8,step*((a-1).bit_length()+marks[1]),
              step*((b-1).bit_length()+marks[0]))
    if arm=="positions":
        return price
    if n==a*b:
        return 0
    for major in range(2):
        ranks=[e[major]*dims[1-major]+e[1-major] for e in pairs]
        if max(ranks)+1-min(ranks)==n:
            price=min(price,1)
    if arm=="products":
        return price
    overhead=step*sum(marks)
    if n<=a+b:
        right=shifts(neighbors,cols)
        left=shifts([[b-1-y for y in row] for row in neighbors],cols[::-1])
        if left or right:
            return min(price,overhead+int(not ((right|left)&1)))
    if (arm in REPAIR or arm==DIRECT) and price>overhead:
        extra,moved=repair.best(neighbors,cols)
        if price>overhead+extra:
            if record is not None:
                record.append(moved)
            return overhead+extra
    return price


def decode(data,n,dims):
    """Return a sorted local relation and the exact number of body bytes."""
    tag=data[0]
    at=1
    a,b=dims
    def lane(bits):
        nonlocal at
        stop=at+(bits+7)//8
        require(stop<=len(data),"truncated positions")
        value=int.from_bytes(data[at:stop],"little")
        at=stop
        require(value>>bits==0,"extraneous position")
        return value
    def owners(labels,marked):
        if not marked:
            require(n%labels==0,"nonintegral degree")
            return [i for i in range(labels) for _ in range(n//labels)]
        marks=lane(n)
        require(marks.bit_count()==labels and marks>>(n-1)==1,"missing owner")
        return [(marks&((1<<i)-1)).bit_count() for i in range(n)]
    require(8<=tag,"unexpected matrix tag")
    if tag==8:
        mode="complete"
        pairs=[divmod(i,b) for i in range(a*b)]
    elif tag in (9,10):
        mode="interval"
        base=lane(8)
        width=dims[10-tag]
        pairs=[divmod(i,width) for i in range(base,base+n)]
        if tag==10:
            pairs=[(y,x) for x,y in pairs]
    elif tag==11:
        mode="dense"
        bits=lane(a*b)
        pairs=[]
        while bits:
            low=bits & -bits
            pairs.append(divmod(low.bit_length()-1,b))
            bits^=low
    elif tag<16:
        mode="planes"
        side=tag&1
        own=owners(dims[side],tag&2)
        lanes=[lane(n) for _ in range((dims[1-side]-1).bit_length())]
        pairs=[]
        for i,x in enumerate(own):
            y=sum(((v>>i)&1)<<k for k,v in enumerate(lanes))
            pairs.append((y,x) if side else (x,y))
    else:
        mode="coupled" if tag<32 else "patched"
        moved=repair.support(tag,lane(8) if tag>=240 else 0) if tag>=32 else 0
        turn=lane(8) if tag&8 else 0
        require(turn<n,"rotation outside domain")
        s=owners(a,tag&1)
        o=owners(b,tag&2)
        if tag&4:
            o.reverse()
            turn=-turn
        if moved:
            image=repair.permutation(n,moved,lane(moved*(n-1).bit_length()))
        else:
            image=range(n)
        pairs=[(x,o[(image[i]+turn)%n]) for i,x in enumerate(s)]
    return mode,sorted(pairs),at


def audit(raw,image,n,k,arm,trace,observe=None,reference=None,capture=None,walk=None,arrange=None,selector=None,
          recognize=None):
    require(arm in ALL and k<=256,"expected small rank matrices")
    counts=Counter(parts=0,rows=0,body=0,gaps=0,**{x:0 for x in SHAPES})
    supports=Counter()
    direct=arm==DIRECT or arm in JOINT
    inline=bool(direct and selector and selector.inline)
    require(arm not in JOINT or reference is not None,"joint arms require paired local leaves")
    with raw.open("rb") as source:
        strips=page_check.adaptive(source,n,k,"auto",Counter())
        def inspect(payload,rows,entry,local=None,lent=None,axis=None):
            expected=defaultdict(list)
            for s,p,o in (next(strips) if local is None else local):
                expected[p].append((s,o))
            parts=struct.unpack_from("<I",payload,8)[0]
            require(len(expected)==parts,"predicate count")
            at=20
            covered=0
            usage=Counter()
            profiles=[] if capture or walk else None
            for predicate in sorted(expected):
                edges=expected[predicate]
                size=len(edges)
                require(struct.unpack_from("<QI",payload,at)==(predicate,size),"fragment")
                at+=12
                if direct:
                    labels=[{x:i for i,x in enumerate(sorted(set(v)))} for v in zip(*edges)]
                    dims=tuple(map(len,labels))
                    pairs=sorted((labels[0][s],labels[1][o]) for s,o in edges)
                    ordinary=costs(pairs,dims,DIRECT)
                    used=occurrence.inspect(memoryview(payload)[at:],edges,ordinary,counts,usage,profiles,
                                            predicate,arrange,selector)
                    if used is not None:
                        at+=used
                        covered+=size
                        continue
                ranks=[]
                for j,values in enumerate(zip(*edges)):
                    labels=sorted(set(values))
                    encoded=selector.sorted_field(j,labels) if inline else axis_check.words(labels)
                    require(payload[at:at+len(encoded)]==encoded,"wrong labels")
                    counts["gaps"]+=len(encoded)-13
                    at+=len(encoded)
                    ranks.append({v:i for i,v in enumerate(labels)})
                dims=tuple(map(len,ranks))
                pairs=sorted((ranks[0][s],ranks[1][o]) for s,o in edges)
                kind,matrix,used=decode(memoryview(payload)[at:],size,dims)
                require(matrix==pairs,"matrix order or multiplicity")
                expected_moves=[]
                require(used==1+costs(pairs,dims,DIRECT if direct else arm,expected_moves),"suboptimal assignment")
                if kind=="patched":
                    moved=repair.support(payload[at],payload[at+1])
                    require(expected_moves==[moved],"suboptimal support")
                    supports[moved]+=1
                    counts["moved"]+=moved
                else:
                    require(not expected_moves,"missed recovery")
                if kind in ("coupled","patched"):
                    counts["shifted"]+=int(bool(payload[at]&8))
                    counts["reflected"]+=int(bool(payload[at]&4))
                if recognize:
                    recognize(counts["rows"],predicate,kind,payload[at],edges)
                counts[kind]+=size
                counts["parts"]+=1
                counts["body"]+=used-1
                at+=used
                covered+=size
            require(len(payload)==at and covered==rows,"body framing")
            if direct:
                occurrence.accumulate(counts,usage)
                if inline and profiles is not None:
                    profiles.append(private_check.Leaf(usage))
            if capture:
                capture(tuple(profiles))
            if profiles and walk:
                walk.capture(profiles,entry,expected,lent,axis)
            counts["rows"]+=rows

        options=dict(inspect=inspect)
        if inline:
            require(reference is None and arm==DIRECT,"no private external projection")
            options["restore"]=private_check.local_leaf
        if reference is not None:
            require(direct,"paired occurrence arm")
            paired=joint_check.Reference(reference,arm==DIRECT,counts,selector)
            def restore(payload,entry,labels,axis):
                local=next(strips)
                prior,fields,transformed=paired.recover(payload,entry,labels,axis,local,costs)
                inspect(payload,len(local),entry,transformed,labels,axis)
                return prior,fields,len(local)
            options=dict(restore=restore)
        audit,plans=axis_check.audit(image,n,k,64 if arm in FEES else 0,trace,arm in FEES,
                                     FEES.get(arm),observe,**options)
        if reference is not None:
            paired.finish()
        require(next(strips,None) is None and counts["rows"]==n and not source.read(1),"coverage")
    if arm in REPAIR or direct:
        counts["support"]={str(k):v for k,v in sorted(supports.items())}
    return audit,plans,dict(counts)

SHAPED=("cycle","switch","shuffle","parallel","sweep")


def fixture(path,case):
    """Generate one of the registered 128-edge block families."""
    import hashlib
    q=64
    digest=hashlib.sha256()
    with path.open("xb") as f:
        if case in ("parallel","sweep"):
            size=96 if case=="parallel" else q
            blocks=512 if case=="parallel" else 528
            for i in range(blocks):
                base=i*size
                pairs=sorted(repair.block(case,i))
                require(len(pairs)==len(set(pairs))==128,"invalid correction fixture")
                record=b"".join(struct.pack("<3Q",base+s,13,base+o) for s,o in pairs)
                digest.update(record)
                f.write(record)
            return dict(pattern=case,rows=128*blocks,dump_sha256=digest.hexdigest())
        for base in range(0,32768,q):
            for i in range(q):
                left,right=i,(i+1)%q
                if case=="switch":
                    if i==0:
                        left=q//2+1
                    if i==q//2:
                        right=0
                if case=="shuffle":
                    left,right=(5*left+3)%q,(5*right+3)%q
                record=b"".join(struct.pack("<3Q",base+i,13,base+j) for j in sorted([left,right]))
                digest.update(record)
                f.write(record)
    return dict(pattern=case,rows=65536,dump_sha256=digest.hexdigest())
