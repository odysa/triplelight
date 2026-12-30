"""Paired edge sets and independent sorted reference projections."""
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pack import words, encode, image

MAX = (1 << 64)-1


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def source():
    yield 1, "I", [(1, 1)]
    yield 3, "H", [(0, 0), (0, 1), (1, 7), (2, 11), (3, MAX), (3, MAX), (MAX, 0)]
    yield 5, "F", [(0, 0), (0, 1), (7, 7), (11, 0), (MAX, 1)]
    yield 8, "I", [(4, i) for i in range(1057)] + [(6, i) for i in range(535)]
    yield 10, "F", [(v, MAX) for v in range(568)]
    yield 11, "H", [(i//3, (i*17)%421) for i in range(1099)]
    yield 12, "I", [(i-i//64, i%683) for i in range(1139)]
    yield 13, "H", [(i, (i*23)%4) for i in range(514)]
    yield 16, "I", [(0 if i==0 else MAX-610+i, MAX-(i*13)%541) for i in range(610)]
    # Ragged high fan-out on overlapping keys.
    for p in range(65, 131):
        yield p, "I" if p%2 else "F", [(5, p), (p, 5), (MAX, p), (p, p)]
    yield MAX-1, "F", [(MAX-1, MAX), (MAX, MAX-1), (MAX, MAX)]
    yield MAX, "I", [(MAX, MAX), (0, MAX), (MAX, 0)]


class Bits:
    def __init__(self):
        self.packed = 0
        self.n = 0

    def put(self, x, width):
        check(0<=x<(1 << width), "width")
        self.packed |= x << self.n
        self.n += width

    def raw(self):
        return self.packed.to_bytes(8*((self.n+63)//64),"little")


def coarse(p, role, edges, axes):
    n = len(edges)
    b, width, stride = 9, 512, 64
    q = (n+width-1)//width
    groups = defaultdict(list)
    for slot, (s, o) in enumerate(edges):
        groups[o].append(slot)
    objects = sorted(groups)
    postings = [groups[o] for o in objects]
    g = len(postings)
    rank = {o:j for j,o in enumerate(objects)}
    hot = sorted(sorted(range(g),key=lambda j:(-len(postings[j]),j))[:3])
    hot.extend([MAX]*(3-len(hot)))
    hist,walk,sample,body,tail = [Bits() for _ in range(5)]
    lanes = [[] for _ in range(q)]
    for oid, slots in enumerate(postings):
        if oid and oid%stride==0:
            walk.put(hist.n,64)
            if role=="I":
                for lane in lanes:
                    sample.put(len(lane),b+1)
        d = len(slots)
        blocks = [slot//width for slot in slots]
        for slot in slots:
            lanes[slot//width].append(slot%width)
        if q>1:
            counts = blocks if d<q else [sum(z<cut for z in blocks) for cut in range(1,q)]
            m, cap = sorted((d,q-1))
            low = (cap//m).bit_length()-1
            high = 0
            for i, c in enumerate(counts):
                hist.put(c%(1<<low),low)
                high |= 1 << (i+(c>>low))
            hist.put(high,m+(cap>>low))
    if role=="I":
        for lane in lanes:
            for v in lane:
                body.put(v,b)
    else:
        cold = 0
        for i, (_,o) in enumerate(edges):
            x = rank[o]
            if role=="F":
                body.put(x,(g-1).bit_length())
                continue
            check(role=="H" and g>=4,"H alphabet")
            if i and i%width==0:
                sample.put(cold,32)
            if x in hot:
                body.put(1+hot.index(x),2)
            else:
                body.put(0,2)
                tail.put(x-sum(k<x for k in hot),(g-4).bit_length())
                cold += 1
    head = (b"TLRECT02"+words(1,n,p,n,g)+b"COARSE01TLBLK001"+
            words(ord(role),b,stride,*hot,hist.n))
    return head + axes + b"".join(bits.raw() for bits in (hist,walk,sample,body,tail))


def role_line(role, frequencies, predicates, triples):
    fanout = Counter(key for key, p in frequencies)
    shared = sum(weight for (key, p),weight in frequencies.items() if fanout[key]>1)
    return (f"role\t{role}\t{predicates}\t{triples}\t{len(fanout)}\t{len(frequencies)}"
            f"\t{shared}\t{max(fanout.values())}\n")


def fixture():
    raw = []
    seg = []
    blocks = []
    for p, role, statements in source():
        raw.extend((s,p,o) for s,o in statements)
        edges = sorted(set(statements))
        n = len(edges)
        frame = encode(p,edges,n>=128)
        axes = b"".join(frame[i] for i in (1,3,5,6,7,8))
        old = b"".join(frame)
        new = coarse(p,role,edges,axes)
        check(248<=len(old)<=248+40*n and len(new)>=264, "frame length")
        seg.append((p,n,old))
        blocks.append((p,n,new))
    graph = sorted(set(raw))
    n, k = len(graph), len(seg)
    check(len(raw)==n+1 and len(set(p for s,p,o in graph))==k, "graph coverage")
    ss = Counter((s,p) for s,p,o in graph)
    oo = Counter((o,p) for s,p,o in graph)
    both = sorted(set(ss)|set(oo))
    image2 = image(blocks)
    image2 = image2[:-32]+b"TLCRS001"+image2[-24:]
    files = {"graph.seg":image(seg), "image.coarse":image2,
             "s.bin":b"".join(words(*r) for r in sorted(ss)),
             "o.bin":b"".join(words(*r) for r in sorted(oo)),
             "dual.bin":b"".join(struct.pack("<QQII",*r,ss[r],oo[r]) for r in both)}
    sl = role_line("s",ss,k,n)
    ol = role_line("o",oo,k,n)
    common = {}
    for mode, rows, lines in (("s",len(ss),sl), ("o",len(oo),ol), ("dual",len(both),sl+ol)):
        common[mode] = lines+f"wire\t{mode}\t{rows}\t{len(files[mode+'.bin'])}\n"
    faults = {}
    for source_name,worker,offset,reasons in (
        ("graph.seg", "seg", 56, ("SEG footer","SEG footer","predicate header","axis length")),
        ("image.coarse", "coarse", 120, ("bad footer","unsupported image size","bad frame","bad axis")),
    ):
        good = files[source_name]
        variants = (good[:-32]+words(0)+good[-24:], good[:-1], words(0)+good[8:],
                    good[:offset]+words(2)+good[offset+8:])
        for which, body, reason in zip(("footer","extent","frame","axis"), variants, reasons, strict=True):
            name = f"bad-{which}.{worker}"
            files[name] = body
            faults[name] = dict(worker=worker,mode="dual",reason=reason)
    return files,dict(predicates=k,triples=n,common=common,faults=faults,
                      sha256={key:hashlib.sha256(body).hexdigest() for key,body in files.items()})


def main():
    files, meta = fixture()
    receipt = (json.dumps(meta,sort_keys=True,separators=(",",":"))+"\n").encode("ascii")
    if len(sys.argv)==3 and sys.argv[1]=="write":
        out = Path(sys.argv[2])
        out.mkdir(mode=0o700)
        for key, raw in (files | {"expected.json":receipt}).items():
            with (out/key).open("xb") as f:
                f.write(raw)
    elif sys.argv[1:]!=["check"]:
        raise ValueError("expected check | write FRESH_DIR")
    sys.stdout.buffer.write(receipt)


if __name__=="__main__":
    main()
