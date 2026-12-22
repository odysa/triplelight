"""Price both possible rank substitutions by re-encoding each candidate.

The paired local control is retained in the external verifier only.
Each projected leaf must prove the same raw edges independently, and
its charge must equal the size difference of the two complete leaves.
"""
import struct

import axis_check
import occurrence_check
from panel import require


def offers(strip,costs,selector=None):
    labels=[sorted({r[j] for r in strip}) for j in (0,2)]
    ranks=[{x:i for i,x in enumerate(ids)} for ids in labels]
    edges=[(s,o) for s,_,o in strip]
    pairs=sorted((ranks[0][s],ranks[1][o]) for s,o in edges)
    body=costs(pairs,tuple(map(len,labels)),"repaired")
    choose=selector or occurrence_check.choice
    (base,mode),_,_=choose(edges,body)
    fields={}
    trials={}
    for side,axis in enumerate((0,2)):
        ids=labels[side]
        projected=[(ranks[0][s],p,o) if axis==0 else (s,p,ranks[1][o]) for s,p,o in strip]
        (size,carrier),_,_=choose([(s,o) for s,_,o in projected],body)
        require(size<=base,"projection grew")
        fields[axis]=(ids[0],ids[-1],len(ids),base-size)
        trials[axis]=(ids,projected,carrier)
    return base,mode,fields,trials


class Reference:
    """Retain local leaf bytes so a restored archive can be hashed exactly."""
    def __init__(self,baseline,control,counts,selector=None):
        self.selector=selector
        self.raw=baseline
        self.control=control
        self.at=0
        self.counts=counts

    def recover(self,body,entry,lent,axis,strip,costs):
        tag,parts,n=struct.unpack_from("<8sIQ",body)
        require(tag==b"TLTILE01" and n==len(strip) and n>0 and parts>0,"leaf identity")
        if self.control:
            require(len(self.raw)==self.at and axis is None,"unexpected local reference")
            self.raw.append(body)
        restored=self.raw[self.at]
        self.at+=1
        if axis is None:
            require(lent is None and body==restored,"altered unprojected leaf")
        if len({p for _,p,_ in strip})>1:
            require(lent is None,"mixed predicate placement")
            return restored,None,strip

        base,mode,fields,trials=offers(strip,costs,self.selector)
        require(len(restored)==32+base+1,"local shape price")
        for j,(lo,hi,d,credit) in fields.items():
            require((lo,hi)==(entry.low[j],entry.high[j]),"endpoint range")
            previous=len(axis_check.words(trials[j][0]))-13
            self.counts["offered"]+=1
            self.counts["overpriced"]+=int(previous>credit)
            self.counts["underpriced"]+=int(previous<credit)
        if axis is None:
            return restored,fields,strip
        ids,projected,new_mode=trials[axis]
        require(ids==lent,"owner labels")
        credit=fields[axis][-1]
        require(len(restored)-len(body)==credit,"net leaf credit")
        old=len(axis_check.words(ids))-13
        self.counts["reassigned"]+=int(mode!=new_mode)
        self.counts["reassigned_rows"]+=n*int(mode!=new_mode)
        self.counts["activated"]+=n*int(mode is None and new_mode is not None)
        self.counts["retired"]+=n*int(mode is not None and new_mode is None)
        self.counts["rotated"]+=n*int(mode!=new_mode and None not in (mode,new_mode))
        self.counts["naive_removed"]+=old
        return restored,fields,projected

    def finish(self):
        require(self.at==len(self.raw),"incomplete local archive")
