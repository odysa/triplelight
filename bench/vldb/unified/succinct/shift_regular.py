"""A58R. Exchange incidences in the exact byte-pinned A53 regular graph."""

from hashlib import sha256
from pathlib import Path
import struct

from evidence import require
from lane_packets import RECORD, generate as original
from shift_packets import DOSES, RUNS

REGULAR = "2f6bb6c364a1152acd084d4a9e5ed4702a5da77fee0900eb3ae9b80386015c9f"
WORD = struct.Struct("<Q")
STRIDE = 10 * RECORD.size


def exchange(left,right):
    """The destination must lack its incoming label on the exchanged lane."""
    require(len(left)==len(right)==4,left)
    def pick(values,lane):
        return next(x for x in values if (x-1)%4==lane)
    a,b=pick(left,0),pick(right,1)
    if a in right or b in left:
        return None
    first=sorted((set(left)-{a})|{b})
    second=sorted((set(right)-{b})|{a})
    require(len(first)==len(second)==4,(first,second))
    require(sorted(first+second)==sorted(left+right),(left,right))
    for values in (first,second):
        counts=[sum((x-1)%4==j for x in values) for j in range(4)]
        require(sorted(counts)==[0,1,1,2],values)
    return first,second


def patch(data,dose):
    """Change only the object words of four frequent triples per affected row."""
    require(len(data)% (2*STRIDE)==0,len(data))
    half=len(data)//(2*STRIDE)
    count=0
    touched=sha256()

    def positions(s):
        return [s*STRIDE+j*RECORD.size+16 for j in range(4)]

    for i in range(half):
        if count==dose:
            break
        offsets=[positions(i),positions(i+half)]
        old=[[WORD.unpack_from(data,at)[0] for at in group] for group in offsets]
        for values in old:
            require(values==sorted(values) and set((x-1)%4 for x in values)==set(range(4)),values)
        new=exchange(*old)
        if new is None:
            continue
        for group,values in zip(offsets,new,strict=True):
            for at,value in zip(group,values,strict=True):
                WORD.pack_into(data,at,value)
        touched.update(WORD.pack(i))
        count+=1
    require(count==dose,(count,dose))
    return touched.hexdigest()


def generate(name,path: Path):
    dose=DOSES[RUNS.index(name)]
    original("regular",path)
    data=bytearray(path.read_bytes())
    require(sha256(data).hexdigest()==REGULAR,"A53 source drift before exchange")
    touched=patch(data,dose)
    if dose:
        path.write_bytes(data)
    return dict(exchanges=dose,affected=2*dose,defects=4*dose,regular=REGULAR,
                left_owners=touched,predicted=max(0,92024-32*dose) if dose else 0)
