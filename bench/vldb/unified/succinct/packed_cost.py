"""A98 query memory in bytes on the 64-bit stream path. No input rows required."""

from math import gcd

from evidence import require
from source_check import ceiling
from split_check import CAP, RESERVE, queue_limit

MAX = 2**32-1


def posting(s,g):
    """Return low width, total words, anchors and assignment count for g members."""
    require(1<=g<=s<=MAX, (s,g))
    gap = s-g
    low = max(0,((gap+1)//g).bit_length()-1)
    high = gap >> low
    words = (low*g+63)//64
    stores = anchors = 0
    if low:
        # Crossing a word boundary uses a second write, except at an
        # exact multiple where both fields adjoin independent words.
        stores = g+(low*g-1)//64-(g-1)*gcd(low,64)//64
    if high:
        anchors = (g+63)//64
        words += (g+high+63)//64
        stores += g+anchors
    return low,words,anchors,stores


def directory(m,p):
    pages = (m+63)//64
    return 24*p + 4*pages + 8*min(p-1,pages)


def exact(s,groups):
    """One group count per predicate in ordinal order."""
    m,p = sum(groups),len(groups)
    require(1<=p<=65536 and 1<=s<=m<=MAX, (s,m,p))
    details = [posting(s,g) for g in groups]
    _,words,anchors,stores = map(sum,zip(*details))
    live = directory(m,p) + 8*words + 4*anchors
    require(live<=bound(m,s,p),live)
    return dict(live=live, words=words, anchors=anchors, stores=stores)


def bound(m,s,p):
    """Cardinality-only upper bound before any per-predicate observations."""
    require(1<=p<=65536 and max(p,s)<=m<=min(s*p,MAX), (s,m,p))
    bits = min((1+k)*m + ((s*p-m)>>k) for k in range(32))
    return directory(m,p) + 8*((bits+126*p+63)//64) + 4*((m+63*p)//64)


def grant(n,m,s,p,objects,depth=None,split=True,cap=CAP,live=None):
    """Include packed owners, X scratch, Y frontier, arena and reserve."""
    require(1<=m<=n<=MAX and 1<=objects<=n and 0<=cap<=MAX, (n,m,objects,cap))
    maximum = bound(m,s,p)
    if live is None:
        live = maximum
    require(directory(m,p)<=live<=maximum,live)
    if depth is None:
        depth = max(15,(p-1).bit_length())
    require((p-1).bit_length()<=depth<=16,depth)
    x = ceiling(m,s,depth)
    y = queue_limit(n,m,(objects-1).bit_length(),split)
    dense = min(n,cap)
    total = RESERVE+live+max(x,y+4*(dense+dense//2))
    return total,live+x,live


def admissible(n,s,p,objects,grant_bytes):
    """Greatest m guaranteed by the cardinality bound. Return None if empty."""
    low,high = max(s,p),min(n,s*p)
    require(1<=low<=high<=MAX and grant_bytes>=0, (n,s,p,grant_bytes))
    if grant(n,low,s,p,objects)[0]>grant_bytes:
        return None
    while high>low:
        m = (high+low+1)//2
        if grant(n,m,s,p,objects)[0]<=grant_bytes:
            low = m
        else:
            high = m-1
    return low


if __name__ == "__main__":
    N,S,P = 1253567798,92498623,8604
    for mib in (1024,1280,1536,1792,2048,4096):
        m = admissible(N,S,P,N,mib<<20)
        print(mib, m, grant(N,m,S,P,N) if m else "none")
