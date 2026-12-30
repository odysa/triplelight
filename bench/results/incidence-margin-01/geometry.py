"""Independent replay via an integer sweep of discrete slack differences."""
from bisect import bisect_left,bisect_right
from dataclasses import dataclass
from io import BytesIO
from itertools import accumulate,groupby
from operator import itemgetter

from common import COST, need, numbers


def frames(raw,k):
    source = BytesIO(raw)
    need(source.readline()==b"frame\tside\tdegree\tcount\n","histogram header")
    def records():
        for blob in source:
            fields = blob.split(b"\t")
            need(len(fields)==4 and fields[1] in (b"R",b"C"),"axes")
            i,d,n = numbers(b"\t".join([fields[0],*fields[2:]]),3)
            need(0<d<=300000000 and 0<n<=300000000,"degree bucket")
            yield i,fields[1],d,n
    count = 0
    for index,entries in groupby(records(),itemgetter(0)):
        need(count==index<k,"histogram frame order")
        r,c = [],[]
        for _,axis,d,n in entries:
            row = axis==b"R"
            need(not (row and c),"row after column")
            dst = r if row else c
            need(len(dst)<25000 and (not dst or d<dst[-1][0]),"descending degree classes")
            dst.append((d,n))
        need(r and c,"missing side")
        count += 1
        yield r,c
    need(count==k,"histogram coverage")


class Axis:
    def __init__(self,bands):
        self.bands = bands
        self.degree = [d for d,n in bands]
        self.count = list(accumulate((n for d,n in bands),initial=0))
        self.mass = list(accumulate((n*d for d,n in bands),initial=0))
        self.vertices = self.count[-1]
        self.total = self.mass[-1]
        self.square = sum(n*d*d for d,n in bands)

    def prefix(self,k):
        need(0<=k<=self.vertices,"rank outside margin")
        i = bisect_right(self.count,k)-1
        if self.count[i]==k:
            return self.mass[i]
        return self.mass[i]+(k-self.count[i])*self.degree[i]


def pieces(r,c):
    # Every added row consumes its degree. Its available capacity equals
    # the number of columns whose degree reaches the new rank.
    need(0<r.total==c.total and r.degree[0]<=c.vertices and c.degree[-1]<=r.vertices,
         "mass or dimensions")
    i = j = k = start = gap = 0
    forced = None
    positive = False
    units = []
    while k<r.vertices:
        stop = min(r.count[i+1], c.degree[j] if j<len(c.degree) else r.vertices)
        gap += (stop-k)*(c.vertices-c.count[j]-r.degree[i])
        need(stop>k and gap>=0,"infeasible margins")
        k = stop
        if j<len(c.degree) and c.degree[j]==k:
            j += 1
        if r.count[i+1]==k:
            i += 1
            if gap==1:
                units.append((k,i))
        if gap:
            positive = True
        else:
            if positive:
                if forced is not None:
                    yield forced,start,None
                    forced = None
                yield start,k,units
                positive = False
                units = []
            elif forced is None:
                forced = start
            start = k
    need(gap==0 and start==k,"unclosed margin")
    if forced is not None:
        yield forced,k,None


def dot(a,b):
    # Weighted stub pairing. Permuting endpoint stubs relaxes simplicity.
    i = j = x = y = score = 0
    while i<len(a) and j<len(b):
        u,n = a[i]
        v,m = b[j]
        used = min(n-x,m-y)
        score += u*v*used
        x += used
        y += used
        if x==n:
            i += 1
            x = 0
        if y==m:
            j += 1
            y = 0
    need(i==len(a) and j==len(b),"stub coverage")
    return score


@dataclass(frozen=True)
class Pick:
    kind:str
    u:int
    v:int
    row:int
    col:int
    nr:int
    nc:int

    def price(self):
        return self.row+self.col

    def order(self):
        return self.price(),("row","col","high","low").index(self.kind),self.u,self.v


@dataclass
class Charge:
    row:int=0
    col:int=0
    forced_seen:int=0
    residual:int=0
    high:int=0
    low:int=0
    row_lists:int=0
    col_lists:int=0

    def add(self,pick,s,full,width,height,mass):
        self.row += pick.row
        self.col += pick.col
        self.row_lists += pick.nr
        self.col_lists += pick.nc
        paid = pick.nr*full + pick.nc*s
        self.forced_seen += paid
        if pick.kind=="high":
            self.high += 1
            self.residual += (width-pick.nc)*(height-pick.nr)
        elif pick.kind=="low":
            self.low += 1
        else:
            self.residual += mass+paid-pick.price()


def best(bands):
    return min(bands,key=lambda z:(-z[0]*z[1],z[0]))


def options(r,c,s,t,cuts):
    a,b = bisect_left(r.count,s),bisect_left(r.count,t)
    low,high = bisect_right(c.degree,s),bisect_left(c.degree,t)
    need(r.count[a]==s and r.count[b]==t and a<b and low<high,"variable break")
    rd,rn = best(r.bands[a:b])
    cd,cn = best(c.bands[low:high])
    full = c.vertices-c.count[high]
    width,height = c.count[high]-c.count[low],t-s
    ra = r.mass[b]-r.mass[a]
    ca = c.mass[high]-c.mass[low]
    x = Pick("row",rd,0,ra-rd*rn,0,height-rn,0)
    y = Pick("col",0,cd,0,ca-cd*cn,0,width-cn)
    if not x.price():
        y = x
    elif not y.price():
        x = y
    winner = min(x,y,key=Pick.order)
    for k,i in cuts:
        if k>=s+2:
            j = bisect_left(c.degree,k)
            z = Pick("high",r.degree[i-1],k,r.mass[b]-r.mass[i],c.mass[j]-c.mass[low],
                     t-k,c.count[j]-c.count[low])
            winner = min(winner,z,key=Pick.order)
        if k<=t-2:
            j = bisect_right(c.degree,k)
            z = Pick("low",r.degree[i],k,r.mass[i]-r.mass[a],c.mass[high]-c.mass[j],
                     k-s,c.count[high]-c.count[j])
            winner = min(winner,z,key=Pick.order)
    mass = ra-height*full
    need(mass==ca-width*s>0,"residual margin mass")
    u = [(d,n*(d-full)) for d,n in r.bands[a:b]]
    v = [(d,n*(d-s)) for d,n in c.bands[low:high]]
    need(all(count>0 for _,count in u+v),"nonpositive residual")
    delta = sum(d*n*(r.prefix(d)-r.mass[a]) for d,n in c.bands[low:high])
    return (x,y,winner),(s,full,width,height,mass),dot(u,v)-delta,dot(u,v[::-1])-delta


def col_storage(count,exceptions):
    capacity = max(4,1<<(exceptions-1).bit_length()) if exceptions else 0
    return count+12*((count+63)//64)+4*capacity


class Frame:
    def __init__(self,index,rows,cols):
        r,c = Axis(rows),Axis(cols[::-1])
        self.buckets = len(rows)+len(cols)
        n = r.total
        self.stats = (index,n,r.vertices,c.vertices,rows[-1][1] if rows[-1][0]==1 else 0,
                      cols[-1][1] if cols[-1][0]==1 else 0,r.degree[0],c.degree[-1],r.square,c.square)
        self.row_bytes = 12*((n+63)//64)+4
        self.col_bytes = col_storage(c.vertices,sum(n for d,n in cols if d>255))
        # Start with all columns on their top-degree row prefixes. Replace
        # each free interval by lower and upper pairings of its residual stubs.
        self.lo = self.hi = sum(d*v*r.prefix(d) for d,v in cols)
        self.rules = []
        variables = []
        self.forced = n
        fixed_ranks = 0
        rx = cy = 0
        for s,t,cuts in pieces(r,c):
            if cuts is None:
                self.rules.append((index,s,t,"forced",0,0))
                fixed_ranks += t-s
                continue
            picks,window,lo,hi = options(r,c,s,t,cuts)
            self.lo += lo
            self.hi += hi
            self.forced -= window[-1]
            x,y,winner = picks
            self.rules.append((index,s,t,winner.kind,winner.u,winner.v))
            rx += x.price()
            cy += y.price()
            variables.append((picks,window))
        self.lo = max(self.lo,r.square,c.square)
        self.hi = min(self.hi,n*n)
        need(0<=self.forced<=n and self.lo<=self.hi,"frame partition")
        self.work = {"full-row":Charge(row=n,row_lists=r.vertices),
                     "full-col":Charge(col=n,col_lists=c.vertices),
                     "uniform":Charge(),"local":Charge(),"mixed":Charge()}
        for (x,y,winner),window in variables:
            self.work["uniform"].add(x if rx<=cy else y,*window)
            self.work["local"].add(x if x.price()<=y.price() else y,*window)
            self.work["mixed"].add(winner,*window)
        row = n-prod_pair(best(rows))
        col = n-prod_pair(best(cols))
        un,local,mixed = (a.row+a.col for a in list(self.work.values())[2:])
        need(0<=mixed<=local<=un==min(rx,cy)<=min(row,col)<=n,"price hierarchy")
        q = self.work["mixed"]
        need((mixed<local)==bool(q.high+q.low),"strict corner gain")
        self.cost = dict(zip(COST,(index,n,row,col,rx,cy,un,local,mixed,
                                   fixed_ranks,len(variables),q.high+q.low),strict=True))

    def control(self,record):
        need(record[:-1]==self.stats,"moment mismatch")
        n,answer = self.stats[1],record[-1]
        need(0<n<=300000000 and max(self.lo,*self.stats[-2:])<=answer<=min(n*n,self.hi),
             "answer outside margin bounds")

    def defects(self,arm,observed):
        q = self.work[arm]
        full = arm.startswith("full-")
        n = self.stats[1]
        fixed = 0 if full else self.forced
        need((observed["r_read"],observed["c_read"],observed["forced_seen"],observed["forced_base"])==
             (q.row,q.col,q.forced_seen,fixed),"selected lists or forced mass")
        diff = observed["residual"]-q.residual
        faults = observed["defects"]
        high,low = (faults-diff)//2,(faults+diff)//2
        need(high+low==faults and 0<=high<=q.high and 0<=low<=q.low,"corner defect parity or range")
        overlap = observed["duplicates"]
        need(0<=overlap<=min(q.row,q.col) and (not overlap or q.high+q.low) and
             q.row+q.col+fixed+observed["residual"]==n+overlap+q.forced_seen,"encounter balance")
        return high,low


def prod_pair(z):
    return z[0]*z[1]
