"""Restore a byte-identical local-axis archive and predict query traffic."""
from collections import Counter
import hashlib
from itertools import permutations
import struct

from page_check import Descriptor,checksum
from panel import require
import scale_panel


def framed(data):
    return data+checksum(data).to_bytes(8,"little")


def words(values):
    first=values[0]
    width=(values[-1]-first+1-len(values)).bit_length()
    out=bytearray(struct.pack("<QIB",first,len(values),width))
    acc=bits=0
    for i,x in enumerate(values):
        acc|=(x-first-i)<<bits
        bits+=width
        if bits>=64:
            out.extend((acc & ((1<<64)-1)).to_bytes(8,"little"))
            acc>>=64
            bits-=64
    if bits:
        out.extend(acc.to_bytes(8,"little"))
    return out


def cost(q,gap):
    # Use the smaller minimizer when two widths tie.
    low=max(1,(gap-1)//q).bit_length()-1
    bits=q*(1+low)+(gap>>low)
    return 12+(bits+7)//8


def savings(stats,limit,fee=None):
    """Best saving up to every prefix. A missing strip summary forbids grouping."""
    best=[0]
    for j in range(1,len(stats)+1):
        value=best[-1]
        for axis in (0,2):
            base=1<<64
            high=(-1,0)
            q=original=0
            least=1<<64
            for i in range(j-1,max(-1,j-1-limit),-1):
                if not stats[i]:
                    break
                a,b,n,length=stats[i][axis]
                base=min(base,a)
                high=max(high,(b,i))
                q+=n
                original+=length
                least=min(least,length)
                if q>1<<20:
                    break
                gap=(high[0]-base)*(j-i)+high[1]-i+1-q
                price=cost(q,gap)
                if fee is None or price+fee<=least:
                    value=max(value,best[i]+original-price)
        best.append(value)
    return best[-1]


def recover_page(raw,entries,axis):
    q=int.from_bytes(raw[:4],"little")
    data=raw[4:]
    n=len(entries)
    base=min(e.low[axis] for e in entries)
    gap=max((e.high[axis]-base)*n+i for i,e in enumerate(entries))+1-q
    require(n<=q<=1<<20 and len(raw)+8==cost(q,gap),"endpoint length")
    width=max(1,gap//q).bit_length()-1
    masks=(1<<width)-1
    owners=[[] for _ in entries]
    start=width*q
    end=start+q+(gap>>width)
    i=0
    previous=-1
    for b,x in enumerate(data[start//8:],start//8):
        while x:
            edge=x&-x
            pos=b*8+edge.bit_length()-1
            x^=edge
            if pos<start:
                continue
            require(pos<end and i<q,"extra high bit")
            bit=i*width
            low=int.from_bytes(data[bit//8:(bit+width+7)//8],"little")>>(bit%8)
            value=i+((pos-start-i)<<width)+(low&masks)
            require(previous<value,"incidence order")
            previous=value
            label,owner=divmod(value,n)
            owners[owner].append(base+label)
            i+=1
    require(i==q,"incidence count")
    for ids,e in zip(owners,entries,strict=True):
        require(ids and (ids[0],ids[-1])==(e.low[axis],e.high[axis]),"incidence extrema")
    return owners


def original(body,entry,lent,axis):
    tag,parts,count=struct.unpack_from("<8sIQ",body)
    require(tag==b"TLTILE01" and count>0 and parts>0,"tile identity")
    if parts!=1:
        require(lent is None,"mixed-predicate loan")
        return body,None,count
    stats={}
    at=32
    for side in (0,2):
        first,n,bits=struct.unpack_from("<QIB",body,at)
        if bits&128:
            require(lent is None and n&0x3fffffff==count<=256 and
                    (n<1<<31 or 129<=bits<=192),"unexpected occurrence axis")
            return body,None,count
        if axis==side:
            require((first,n,bits)==(0,len(lent),0),"ordinal axis")
            body=body[:at]+words(lent)+body[at+13:]
            first,n,bits=struct.unpack_from("<QIB",body,at)
        lo,hi=entry.low[side],entry.high[side]
        require(first==lo and (hi-lo+1-n).bit_length()==bits and 0<n<=count,"global axis")
        length=8*((bits*n+63)//64)
        stats[side]=(lo,hi,n,length)
        at+=13+length
    return body,stats,count


def audit(image,n,k,limit,trace,lazy=False,fee=None,observe=None,inspect=None,restore=original):
    rebuilt=hashlib.sha256()
    leaves,loans=[],[]
    stats=Counter(groups=0,pooled=0,owners=0,axis_bytes=0,axis_ids=0,s=0,o=0,
                  saved=0,removed=0,directories=0,single_saving=0)
    wanted={v for sample in trace for v in sample}
    with image.open("rb") as file:
        def block(at,size):
            file.seek(at)
            b=file.read(size)
            require(len(b)==size and b[-8:]==checksum(b[:-8]).to_bytes(8,"little"),"bad frame")
            return b[:-8]

        def leaf(at,d,group=None,axis=None,ids=None):
            raw=block(at,d.length)
            payload,fields,rows=restore(raw,d,ids,axis)
            if group is not None and fee is not None:
                require(group[1]+fee<=fields[axis][-1],"uncovered page cost")
            if inspect is not None:
                inspect(payload,rows,d)
            restored=framed(payload)
            stats["removed"]+=len(restored)-d.length
            rebuilt.update(restored)
            if observe is not None:
                observe(rows,d,group,axis,len(ids) if ids else 0)
            leaves.append((rows,d))
            loans.append((group,axis,wanted.intersection(ids) if ids else None))
            return len(restored),fields

        def tree(first,total,rows,height):
            if not height:
                return leaf(first,Descriptor(total,(0,)*3,(0,)*3))[0]
            width=k*64**(height-1)
            size=56*((rows+width-1)//width)+8
            start=first+total-size
            raw=block(start,size)
            stats["directories"]+=1
            tags=[]
            entries=[]
            for size,*ends in struct.iter_unpack("<7Q",raw):
                tags.append(size>>32 if limit and height==1 else 0)
                length=size & 0xffffffff if limit and height==1 else size
                entries.append(Descriptor(length,tuple(ends[:3]),tuple(ends[3:])))
            directory=bytearray()
            local=[]
            group=axis=None
            labels=[]
            restored=0
            for i,(d,tag) in enumerate(zip(entries,tags,strict=True)):
                if tag:
                    require(not labels,"overlapping groups")
                    length,h,axis=tag>>7,(tag&63)+1,(tag>>5)&2
                    require(h<=limit and i+h<=len(tags),"group overflow")
                    chunk=entries[i:i+h]
                    labels=recover_page(block(first,length),chunk,axis)
                    quantity=sum(map(len,labels))
                    group=(first,length,quantity)
                    first+=length
                    stats["groups"]+=1
                    stats["pooled"]+=int(h>1)
                    stats["owners"]+=h
                    stats["axis_bytes"]+=length
                    stats["axis_ids"]+=quantity
                    stats["s" if axis==0 else "o"]+=h
                if height==1:
                    if labels:
                        length,summary=leaf(first,d,group,axis,labels.pop(0))
                    else:
                        length,summary=leaf(first,d)
                    local.append(summary)
                else:
                    length=tree(first,d.length,min(width,rows),height-1)
                directory.extend(struct.pack("<7Q",length,*d.low,*d.high))
                restored+=length
                first+=d.length
                rows-=min(width,rows)
            require(first==start and rows==0 and not labels,"subtree accounting")
            if local:
                stats["single_saving"]+=savings(local,1)
                stats["saved"]+=savings(local,limit,fee)
            rebuilt.update(framed(directory))
            return restored+len(directory)+8

        extent=image.stat().st_size-28
        magic,stored,cap=struct.unpack("<8sQI",block(extent,28))
        require((magic,stored,cap)==(b"TLAXIS02" if lazy else b"TLAXIS01" if limit else b"TLGRID01",n,k),"footer")
        require(n>k,"audit expects a nontrivial parent")
        height=1
        while k*64**height<n:
            height+=1
        length=tree(0,extent,n,height)+28
        rebuilt.update(framed(struct.pack("<8sQI",b"TLGRID01",n,k)))
    require(length-extent-28==stats["removed"]-stats["axis_bytes"]==stats["saved"],"optimum")
    return dict(**stats,restored=length,restored_sha256=rebuilt.hexdigest()),predictions(leaves,loans,trace)


def predictions(leaves,loans,trace):
    answers=[]
    orders=list(permutations(range(3)))
    cache={}
    for q in scale_panel.forecasts(leaves,trace):
        s,p,o,absent=trace[q["sample"]]
        kind=q["kind"]
        order=orders[q["order"]]
        size={"pair":2,"seek":1}.get(kind,3)
        key=(s,p,absent if kind=="miss" else o)
        fixed=tuple(sorted((i,key[i]) for i in order[:size]))
        lower=(order[1],key[order[1]]) if kind=="seek" else None
        if (fixed,lower) not in cache:
            groups=set()
            rejected=excluded=0
            for (_,d),(group,axis,selected) in zip(leaves,loans,strict=True):
                if group is None or lower and d.high[lower[0]]<lower[1]:
                    continue
                if all(d.low[i]<=x<=d.high[i] for i,x in fixed):
                    groups.add(group)
                    if any(axis==i and x not in selected for i,x in fixed):
                        rejected+=1
                        excluded+=d.length
            cache[fixed,lower]=dict(axis_pages=len(groups),axis_bytes=sum(g[1] for g in groups),
                                   axis_ids=sum(g[2] for g in groups),axis_rejected=rejected,
                                   leaves=q["nodes"][0]-rejected,images=q["images"]-excluded)
        forecast=cache[fixed,lower]
        answers.append(dict(**forecast,directory=q["directory"]+forecast["axis_bytes"],
                           seeks=sum(q["nodes"])+1+forecast["axis_pages"]-forecast["axis_rejected"]))
    return answers
