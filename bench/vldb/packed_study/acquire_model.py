"""Build an independent V5 byte image and predict grouping, aggregate and ordered ID digest."""
from bisect import bisect_right
from functools import lru_cache
from hashlib import sha256
from itertools import accumulate
from pathlib import Path
import struct
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verify_frames import crc32c


ROWS = 256*256+97
CASES = {
    "owner": ((13,79),(13,79)),
    "first": ((0,257),(0,1)),
    "prefix": ((0,257),(0,103)),
    "center": ((0,257),(89,131)),
    "straddle": ((0,257),(58,207)),
    "last": ((0,257),(256,257)),
    "suffix": ((0,257),(154,257)),
    "offset": ((33,199),(37,188)),
}
CAPS = (6171,8192,32768,65536,131072,262144)
ARMS = ("off","copy","split","vector")


def identities(frame):
    for j in range(min(256,ROWS-frame*256)):
        yield 1+(frame << 33)+(j << ((17*frame)%25))


@lru_cache(maxsize=1)
def fixture():
    header = struct.pack("<8sQQ",b"RDFIDX05",ROWS,256)
    frames, fences, lengths = bytearray(), bytearray(), []
    for i in range(257):
        ids = list(identities(i))
        w = (ids[-1]-ids[0]).bit_length()
        integers = sum((value-ids[0]) << (w*j) for j,value in enumerate(ids))
        body = integers.to_bytes((w*len(ids)+7)//8,"little")
        frame = struct.pack("<QQQBBB",1,2,ids[0],0,0,w)+body
        frames.extend(frame)
        fences.extend(struct.pack("<QQQIQ",1,2,ids[-1],crc32c(frame),len(frame)))
        lengths.append(len(frame))
    image = header+frames+fences+sha256(header+fences).digest()
    return dict(rows=ROWS, frames=257, iovec=16, sha=sha256(image).hexdigest(), lengths=lengths)


@lru_cache(maxsize=64)
def answer(a,b):
    ids = [x for i in range(a,b) for x in identities(i)]
    digest = sha256(b"".join(x.to_bytes(8,"little") for x in ids)).hexdigest()
    return dict(rows=len(ids), matched=sum(x%64<5 for x in ids), digest=digest,
                words=min(b,256)-a, plain=int(b==257))


def phases(demand, slot):
    a,b = demand
    i,j = slot
    cut = (b-a)//4
    return [demand,demand,(a+cut,b-cut),(0,7) if i>=7 else (250,257),
            slot,(max(0,i-1),min(257,j+1))]


def prices(edges, cap, arm, phase, demand, keep):
    a,b = demand
    c,d = keep
    n = edges[b]-edges[a]
    slot = edges[d]-edges[c] if arm != "off" else 0
    l,r = max(a,c),min(b,d)
    spans = [demand]
    reused = 0
    if slot and phase and l<r:
        spans = [(a,l),(r,b)]
        reused = edges[r]-edges[l]
    groups = scalar = vector = descriptors = 0
    for first,last in spans:
        while first<last:
            end = bisect_right(edges,edges[first]+cap,first+1,last+1)-1
            if end==first:
                raise ValueError("frame does not fit")
            cuts = (int(first<c<end)+int(first<d<end)) if not phase else 0
            if arm=="vector" and cuts:
                vector += 1
                descriptors += cuts+1
            else:
                scalar += 1+(cuts if arm=="split" else 0)
            groups += 1
            first = end
    return dict(arm=arm,cap=cap,phase=phase,slot=slot,scratch=min(n,cap),reused=reused,
                groups=groups,scalar=scalar,vector=vector,descriptors=descriptors,
                transferred=n-reused,requested=n-reused,into_slot=slot if arm in ("vector","split")
                and phase==0 else 0,copied=slot if arm=="copy" and phase==0 else 0,
                shorts=0,interrupts=0,fallback=0,**answer(a,b))


def rows():
    edges = list(accumulate(fixture()["lengths"],initial=0))
    for case,(demand,keep) in CASES.items():
        for cap in CAPS:
            for arm in ARMS:
                for i,span in enumerate(phases(demand,keep)):
                    yield dict(case=case,**prices(edges,cap,arm,i,span,keep))
