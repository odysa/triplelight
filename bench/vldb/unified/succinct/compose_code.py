"""A82 reference encoder. Explicit projected PS packets and low radix groups."""

import struct

from evidence import require
from joint_check import width
from pivot_check import encode_plane, vector
from sparse_check import checksum
from terminal_check import book, price, projection, reconstruct, ternary_price


def coded(labels,spec):
    c,r=spec["period"],spec["pairs"]
    shape=book(c,r,spec["first"])
    for x in labels:
        block,i=divmod(x,len(shape))
        q,digit,selected=shape[i]
        yield 2*(block*c+q)+digit,selected


def projections(meta,starts,labels):
    sig=meta["sigma"]
    first=price(meta["weight"],meta["n"],sig,meta["alternative"],"first")
    if first is None or width(sig)<=7:
        return None
    # Coarse groups are independent of t. Price from the leftmost
    # legal interval, then reconstruct from the optimal one.
    profile=projection(starts,[q for q,_ in coded(labels,first)],sig)
    take=width(sig)-7
    return dict(active=profile["active"][:take+1],rights=profile["rights"][:take])


def choose(meta,mode):
    sig,n,alt=meta["sigma"],meta["n"],meta["alternative"]
    spec=price(meta["weight"],n,sig,alt,"force")
    previous=spec if spec and spec["cost"]<alt else None
    if mode=="off":
        return None
    if mode=="price":
        return previous
    coarse=meta["coarse"]
    if mode=="singleton":
        prior=choose(meta,"compose")
        if spec is None:
            return prior
        high=coarse or dict(active=meta["active"][:1],rights=[])
        if n not in high["active"]:
            return prior
        # As soon as every row is a singleton all deeper projected
        # levels have one routing plane and an extra header word.
        depth=high["active"].index(n)
        active=high["active"][:depth+1]
        rights=high["rights"][:depth]
        prefix=ternary_price(active,rights)[0][-1] if depth else 16
        cost=prefix+8+(width(sig)-depth-1)*vector(n)+vector(spec["active"])
        if cost<(prior["cost"] if prior else alt):
            return dict(spec,depth=depth,cost=cost,singleton=True)
        return prior
    if coarse is None:
        return None if mode=="project" else previous
    # Price the high levels in isolation, then add the independent
    # residual plane and delimiter charges for each legal depth.
    prefix=[16]
    for j,r in enumerate(coarse["rights"]):
        a,b=coarse["active"][j:j+2]
        require(a<=b<=n and b-a<=r<=a,coarse)
        left=b-r
        cases=[a-r,a-left,b-a]
        planes=0 if cases[2]==a else vector(a)
        if not max(r,left)==a and cases[2]:
            planes+=vector(a-max(cases))
        prefix.append(prefix[-1]+8+planes)
    options=[(start+8+(width(sig)-d)*vector(n)+vector(spec["active"]),d)
             for d,start in enumerate(prefix) if d]
    cost,depth=min(options)
    if mode=="project" or cost<min(alt,spec["cost"]):
        return dict(spec,depth=depth,cost=cost)
    return previous


def high(packets,digit,tag):
    sides=[]
    buckets=[[],[]]
    for packet in packets:
        left,right=[],[]
        for x,selected in packet:
            (right if (x>>digit)&1 else left).append((x,selected))
        sides.append(int(bool(left))+2*int(bool(right)))
        if left:
            buckets[0].append(left)
        if right:
            buckets[1].append(right)
    raw=bytearray(struct.pack("<Q",tag))
    if tag in (1,2):
        if tag==2:
            raw.extend(encode_plane(sides,0,False))
        raw.extend(encode_plane(sides,1,False))
    elif tag>=3:
        default,low,high={3:(1,2,3),4:(2,1,3),5:(3,1,2),6:(1,3,3),7:(2,3,3)}[tag]
        require(set(sides)<={default,low,high},(sides,tag))
        raw.extend(encode_plane([v!=default for v in sides],0,False))
        if tag<6:
            raw.extend(encode_plane([v==high for v in sides if v!=default],0,False))
    else:
        require(set(sides)=={3},sides)
    return raw,buckets[0]+buckets[1]


def encode(ordinary,projected,meta,starts,labels,spec):
    sigma,alt=meta["sigma"],meta["alternative"]
    if spec is None or "depth" not in spec:
        return reconstruct(ordinary,projected,alt,starts,labels,sigma,spec)
    length=len(ordinary)-8-alt
    skip=8*int(projected)
    depth=spec["depth"]
    magic=b"TLSUCC24" if spec.get("singleton") else b"TLSUCC23"
    raw=bytearray(magic+ordinary[skip:skip+length]+struct.pack("<Q",depth))
    codes=list(coded(labels,spec))
    profile=projection(starts,[q for q,_ in codes],sigma)
    for key,values in (meta["coarse"] or {}).items():
        require(values==profile[key][:len(values)],key)
    _,tags=ternary_price(profile["active"],profile["rights"])
    packets=[]
    for begin,q in zip(starts,codes,strict=True):
        if begin:
            packets.append([])
        packets[-1].append(q)
    for i,tag in enumerate(tags[:depth]):
        level,packets=high(packets,width(sigma)-1-i,int(tag))
        raw.extend(level)
    raw.extend(struct.pack("<Q",spec["first"]))
    if spec.get("singleton"):
        require(all(len(packet)==1 for packet in packets),spec)
    else:
        raw.extend(encode_plane([j==0 for p in packets for j in range(len(p))],0,False))
    source=[x for p in packets for x in p]
    for digit in reversed(range(1,width(sigma)-depth)):
        raw.extend(encode_plane([x for x,_ in source],digit,False))
        source.sort(key=lambda pair:(pair[0]>>digit)&1)
    last=[i for i,(_,pair) in enumerate(source) if pair]
    require(len(last)==spec["active"]==last[-1]-last[0]+1,spec)
    raw.extend(encode_plane([source[i][0] for i in last],0,False))
    require(len(raw)-length==spec["cost"],spec)
    raw.extend(checksum(raw))
    return raw
