"""Build exact output masks from the original uncompressed SPO input.

The source columns are in strip order. Every node is evaluated from
its own raw rows, independently of its children's summarized cells.
"""
from array import array
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from heapq import heappop,heappush
from itertools import combinations,permutations,product
from math import prod
import struct

from panel import require
import page_check

FULL=7*256**3
ORDERS=tuple(permutations(range(3)))
CELL=struct.Struct("<7Q")
TAGS={"one":(1,2,4),"axes":(1,2,4,3,5,6,7),"joint":(11,13,14,15)}
TAGS["best"]=TAGS["axes"]+TAGS["joint"]
NAMES={"one":"One","axes":"Axes","joint":"Joint","best":"Best"}
AXES=tuple(range(3))


def indexes(mask):
    return tuple(i for i in AXES if mask>>i&1)


def room(low,high,h):
    duplicate=next((i for i in (1,0,2) if low[i]==high[i]),3)
    return duplicate,42-6*h+64*(duplicate<3)


def scale(low,high,bins):
    if bins==1:
        return 64
    return next(q for q in range(65) if (high>>q)-(low>>q)<bins)


@lru_cache(maxsize=4096)
def weights(span,remainder,q):
    return Counter((remainder+j*span//256)>>q for j in range(256))


def measured(occupied,mass,axes):
    """Enumerate projections, deduplicating the actual bucket tuples."""
    total=0
    for k in range(1,4):
        for selected in combinations(AXES,k):
            use=[axes.index(i) for i in selected if i in axes]
            projected={tuple(row[j] for j in use) for row in occupied}
            total+=256**(3-len(use))*sum(prod(mass[axes[j]][x] for j,x in zip(use,cell,strict=True))
                                         for cell in projected)
    return total


@dataclass(frozen=True,slots=True)
class Layout:
    tag:int
    bits:int
    size:int
    bins:int
    shifts:tuple
    score:int

    def allows(self,low,bound):
        if not self.tag:
            return True
        regions=[]
        for i in indexes(self.tag):
            q=self.shifts[i]
            a,b=bound[i]
            start=low[i]>>q
            regions.append(range((a>>q)-start,(b>>q)-start+1))
        if self.tag<8:
            return all(any(self.bits>>(i*self.bins+j)&1 for j in values)
                       for i,values in enumerate(regions))
        for coords in product(*regions):
            rank=sum(x*self.bins**i for i,x in enumerate(coords))
            if self.bits>>rank&1:
                return True
        return False


EMPTY=Layout(0,0,0,0,(),FULL)


def candidates(node,fields,begin):
    """All legal grid families, with costs from virtual key multiplicities."""
    low,high=node.low,node.high
    _,limit=room(low,high,node.h)
    end=begin+node.rows
    memo={}
    for tag in TAGS["best"]:
        axes=indexes(tag)
        if tag<8:
            bins=limit//len(axes)
            size=bins*len(axes)
        else:
            bins=max(n for n in range(1,11) if n**len(axes)<=limit)
            size=bins**len(axes)
        if bins not in memo:
            shifts=tuple(scale(low[i],high[i],bins) for i in AXES)
            mass=[weights(high[i]-low[i]+1,low[i]%(1<<q),q) for i,q in enumerate(shifts)]
            columns=[]
            for axis,q in enumerate(shifts):
                offset=low[axis]>>q
                columns.append(bytes((x>>q)-offset for x in fields[axis][begin:end]))
            memo[bins]=(shifts,mass,columns)
        shifts,mass,columns=memo[bins]
        if tag<8:
            accepted=[256]*3
            bits=0
            for k,i in enumerate(axes):
                seen=set(columns[i])
                bits+=sum(1<<(bins*k+x) for x in seen)
                accepted[i]=sum(mass[i][x] for x in seen)
            score=sum(prod(accepted[i] if i in indexes(mask) else 256 for i in AXES)
                      for mask in range(1,8))
        else:
            seen=set(zip(*(columns[i] for i in axes),strict=True))
            bits=sum(1<<sum(x*bins**i for i,x in enumerate(cell)) for cell in seen)
            score=measured(seen,mass,axes)
        require(0<bits<1<<size and 0<score<=FULL,"invalid source mask")
        yield Layout(tag,bits,size,bins,shifts,score)


class Node:
    def __init__(self,base,desc,rows,h):
        self.start,self.rows,self.h=base,rows,h
        self.size,self.low,self.high=desc
        self.children=[]
        self.choices={"plain":EMPTY}
        self.header=0

    def select(self,fields,begin):
        if self.h>6:
            self.choices.update(dict.fromkeys(TAGS,EMPTY))
            return
        all_plans={item.tag:item for item in candidates(self,fields,begin)}
        for name,tags in TAGS.items():
            self.choices[name]=min([EMPTY,*(all_plans[t] for t in tags)],key=lambda x:x.score)

    def encode(self,variant,bill):
        spare,limit=room(self.low,self.high,self.h)
        choice=self.choices[variant]
        upper=list(self.high)
        extent=self.size
        if self.h<=6:
            w=16+6*self.h
            require(0<extent<1<<w and choice.size<=limit,"descriptor capacity")
            free=58-w
            extent+=spare<<w
            extent+=choice.tag<<(w+2)
            extent+=(choice.bits%(1<<free))<<(w+6)
            if spare<3:
                upper[spare]=choice.bits>>free
            bill["mask_records"]+=1
            bill["mask_spare"]+=int(spare<3)
            bill["mask_active"]+=int(bool(choice.tag))
            bill["mask_joint"]+=int(choice.tag>=8)
            bill["mask_bits"]+=choice.size
            bill["mask_accepts"]+=choice.score
        return CELL.pack(extent,*self.low,*upper)


def queries(samples):
    for i,order in enumerate(ORDERS):
        for j,(s,p,o,absent) in enumerate(samples):
            for kind in ("hit","miss","pair","unit","seek"):
                key=(s,p,absent if kind=="miss" else o)
                fixed={axis:key[axis] for axis in order[:{"pair":2,"seek":1}.get(kind,3)]}
                lower=(order[1],key[order[1]]) if kind=="seek" else None
                yield (i,j,kind),fixed,lower


def clipped(node,fixed,lower):
    bounds=[list(pair) for pair in zip(node.low,node.high)]
    for axis,value in fixed.items():
        if not node.low[axis]<=value<=node.high[axis]:
            return None
        bounds[axis]=[value,value]
    if lower:
        i,value=lower
        bounds[i][0]=max(bounds[i][0],value)
        if bounds[i][0]>bounds[i][1]:
            return None
    return bounds


class Tree:
    def __init__(self,raw,image,n,k,samples):
        self.samples=samples
        self.first={}
        self.data=image.read_bytes()
        self.pages=[]
        leaves=[]
        self.audit=page_check.validate(raw,image,n,k,leaves,mode="auto")
        fields=[array("Q") for _ in AXES]
        ordered=[(q,ORDERS[q[0]],fixed,lo) for q,fixed,lo in queries(samples) if lo]
        offset=begin=0
        with raw.open("rb") as f:
            strips=page_check.adaptive(f,n,k,"auto",Counter())
            for (rows,d),values in zip(leaves,strips,strict=True):
                require(len(values)==rows,"wrong strip")
                for col,part in zip(fields,zip(*values),strict=True):
                    col.extend(part)
                for q,order,fixed,lo in ordered:
                    if not (d.low[order[0]]<=fixed[order[0]]<=d.high[order[0]] and d.high[lo[0]]>=lo[1]):
                        continue
                    for row in values:
                        if row[order[0]]==fixed[order[0]] and row[lo[0]]>=lo[1]:
                            item=tuple(row[i] for i in order),begin
                            self.first[q]=min(item,self.first.get(q,item))
                begin+=rows
        require(len(self.first)==len(ordered) and begin==n,"missing seek target")
        level=[]
        for rows,d in leaves:
            level.append(Node(offset,d,rows,0))
        require(len(level)>1,"expected at least one directory")
        while len(level)>1:
            next_level=[]
            begin=0
            for i in range(0,len(level),64):
                children=level[i:i+64]
                for item in children:
                    item.select(fields,begin)
                    begin+=item.rows
                lo=tuple(map(min,zip(*(v.low for v in children))))
                hi=tuple(map(max,zip(*(v.high for v in children))))
                d=page_check.Descriptor(sum(v.size for v in children)+56*len(children)+8,lo,hi)
                parent=Node(0,d,sum(v.rows for v in children),children[0].h+1)
                parent.children=children
                next_level.append(parent)
                self.pages.append(parent)
            level=next_level
        self.root,=level
        require(self.root.size==len(self.data)-28 and self.root.rows==n,"changed extent")
        self.assign(self.root,0,0)

    def assign(self,node,start,begin):
        node.start=start
        node.begin=begin
        if node.children:
            for child in node.children:
                self.assign(child,start,begin)
                start+=child.size
                begin+=child.rows
            node.header=start
            require(start+56*len(node.children)+8==node.start+node.size,"directory extent")

    def expected(self,variant):
        if variant=="plain":
            return self.data,{}
        bill=Counter()
        output=bytearray(self.data)
        for page in self.pages:
            directory=b"".join(c.encode(variant,bill) for c in page.children)
            section=directory+page_check.checksum(directory).to_bytes(8,"little")
            output[page.header:page.header+len(section)]=section
        output[-28:-20]=b"TLMASK01"
        output[-8:]=page_check.checksum(output[-28:-8]).to_bytes(8,"little")
        root_sent=len(self.root.children)==64 and self.root.h<=6
        bill["mask_planned"]=bill["mask_records"]+root_sent
        bill["mask_deposits"]=7*self.root.rows
        bill["mask_candidates"]=bill["mask_planned"]*len(TAGS[variant])
        return output,dict(bill)

    def forecast(self,variant,query,fixed,lower):
        """Only the leaf containing the global first answer can win a seek."""
        bill=Counter(bytes=28,directory=28,images=0,seeks=1,leaves=0,screen_records=0,
                     screen_metadata=0,screen_tests=0,screen_joint=0,screen_rejected=0,
                     screen_rows=0,screen_subtree_bytes=0)
        order=ORDERS[query[0]]
        winner=self.first.get(query)
        queue=[((0,0,0),0,self.root)]
        while queue:
            _,_,node=heappop(queue)
            if node is None:
                break
            bill["seeks"]+=1
            if not node.children:
                bill["leaves"]+=1
                bill["images"]+=node.size
                if winner and winner[1]==node.begin:
                    if not queue or winner[0]<=queue[0][0]:
                        break
                    heappush(queue,(winner[0],node.start,None))
                continue
            bill["directory"]+=8+56*len(node.children)
            for child in node.children:
                if variant!="plain" and child.h<=6:
                    duplicate,_=room(child.low,child.high,child.h)
                    bill["screen_records"]+=1
                    bill["screen_metadata"]+=8+8*(duplicate<3)
                bounds=clipped(child,fixed,lower)
                if bounds is None:
                    continue
                option=child.choices[variant]
                if option.tag and any(bounds[i]!=[child.low[i],child.high[i]] for i in AXES):
                    bill["screen_tests"]+=1
                    bill["screen_joint"]+=int(option.tag>=8)
                    if not option.allows(child.low,bounds):
                        bill["screen_rejected"]+=1
                        bill["screen_rows"]+=child.rows
                        bill["screen_subtree_bytes"]+=child.size
                        continue
                key=tuple(bounds[i][0] for i in order)
                heappush(queue,(key,child.start,child))
        bill["bytes"]=bill["directory"]+bill["images"]
        return dict(bill)

    def estimates(self,variant):
        return [self.forecast(variant,*entry) for entry in queries(self.samples)]
