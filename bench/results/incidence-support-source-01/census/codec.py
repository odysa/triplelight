"""Small-instance bitstream witness for the numerical Rust size ledger."""
from itertools import groupby
from struct import pack, unpack_from

PLANS = ("fixed","gap","adaptive","book","degree","locator","tile","drop8","separate","edit")
SIDES = ("s","o","dual")


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


class Bits:
    def __init__(self,raw=b""):
        self.word = int.from_bytes(raw,"little")
        self.n = 8*len(raw)
        self.position = 0

    def put(self,value,length):
        check(0<=value<1<<length, "overflow field")
        self.word |= value<<self.n
        self.n += length

    def add(self,part):
        self.put(part.word,part.n)

    def gamma(self,value):
        low = value.bit_length()-1
        check(low>=0,"gamma zero")
        self.put(1<<low,low+1)
        self.put(value-(1<<low),low)

    def get(self,length):
        check(self.position+length<=self.n,"truncated bits")
        self.position += length
        return self.word>>(self.position-length)&((1<<length)-1)

    def positive(self):
        low = 0
        while not self.get(1):
            low += 1
        return (1<<low)+self.get(low)

    def dump(self):
        return self.word.to_bytes((self.n+7)//8,"little")

    def finish(self):
        unused = self.n-self.position
        check(0<=unused<8 and self.get(unused)==0,"extra data or nonzero padding")


class Labels:
    def __init__(self,roster,side):
        self.n = len(roster)
        self.w = (self.n-1).bit_length()
        k = 1 if side=="s" else 2
        self.index = sorted(range(self.n),key=lambda i:(-roster[i][k],i))
        self.rank = {p:i for i,p in enumerate(self.index)}
        self.location = [(row[k]-1).bit_length() for row in roster]
        self.book = {}
        self.hits = 0

    def encode(self,labels,plan="adaptive"):
        d = len(labels)
        check(d>0,"empty list")
        mode = {"fixed":0,"gap":1}.get(plan)
        if mode is None:
            parts = [self.literal(labels,i) for i in range(7)]
            mode = min(range(7),key=lambda i:parts[i].n)
            result = Bits()
            result.put(mode,3)
            result.add(parts[mode])
            if plan=="book" and result.n>15 and 2<=d<=16:
                h = 0x811c9dc5
                for p in labels:
                    h = ((h^p)*0x01000193)&0xffffffff
                slot = h>>20
                if slot not in self.book:
                    self.book[slot] = labels
                elif self.book[slot]==labels:
                    self.hits += 1
                if self.book[slot]==labels:
                    result = Bits()
                    result.put(7,3)
                    result.put(slot,12)
            return result
        return self.literal(labels,mode)

    def literal(self,labels,mode):
        d = len(labels)
        out = Bits()
        out.gamma(d)
        if mode==0:
            for p in labels:
                out.put(p,self.w)
        elif mode==1:
            prev = -1
            for p in labels:
                out.gamma(p-prev)
                prev = p
        elif mode==2:
            prev = -1
            for _,group in groupby(enumerate(labels),lambda i:i[1]-i[0]):
                run = [p for _,p in group]
                out.gamma(run[0]-prev)
                out.gamma(len(run))
                prev = run[-1]
        elif mode==3:
            low = (self.n//d).bit_length()-1
            high = 0
            for i,p in enumerate(labels):
                out.put(p&((1<<low)-1),low)
                high |= 1<<(i+(p>>low))
            out.put(high,d+((self.n-1)>>low))
        elif mode==4:
            for p in labels:
                out.gamma(self.rank[p]+1)
        elif mode==5:
            for p in labels:
                hot = self.rank[p]<8
                out.put(int(not hot),1)
                out.put(self.rank[p] if hot else p,3 if hot else self.w)
        else:
            out.put(sum(1<<p for p in labels),self.n)
        return out

    def decode(self,bits,plan="adaptive"):
        mode = {"fixed":0,"gap":1}.get(plan)
        if mode is None:
            mode = bits.get(3)
        if mode==7:
            check(plan=="book","unexpected reference")
            return self.book[bits.get(12)]
        d = bits.positive()
        check(d<=self.n,"support length")
        labels = []
        if mode==0:
            labels = [bits.get(self.w) for _ in range(d)]
        elif mode in (1,2):
            prev = -1
            while len(labels)<d:
                first = prev+bits.positive()
                end = first+(bits.positive() if mode==2 else 1)
                check(end<=self.n,"run overflow")
                labels.extend(range(first,end))
                prev = end-1
        elif mode==3:
            low = (self.n//d).bit_length()-1
            tails = [bits.get(low) for _ in range(d)]
            for k in range(d+((self.n-1)>>low)):
                if bits.get(1):
                    j = len(labels)
                    labels.append(((k-j)<<low)|tails[j])
        elif mode==4:
            labels = [self.index[bits.positive()-1] for _ in range(d)]
        elif mode==5:
            labels = [bits.get(self.w) if bits.get(1) else self.index[bits.get(3)] for _ in range(d)]
        elif mode==6:
            labels = [i for i in range(self.n) if bits.get(1)]
        check(len(labels)==d and labels==sorted(set(labels)) and labels[-1]<self.n,"labels")
        return tuple(labels)

    def directory(self):
        table = bytearray(4096*4)
        for slot,values in sorted(self.book.items()):
            table[slot*4:slot*4+4] = pack("<I",len(table))
            table += self.literal(values,0).dump()
        return bytes(table)

    def load(self,raw):
        entries = [(slot,offset) for slot,offset in enumerate(unpack_from("<4096I",raw)) if offset]
        for k,(slot,offset) in enumerate(entries):
            stop = entries[k+1][1] if k+1<len(entries) else len(raw)
            bits = Bits(raw[offset:stop])
            self.book[slot] = self.decode(bits,"fixed")
            bits.finish()


def degrees(values):
    out = Bits()
    exceptions = [(i,v) for i,v in enumerate(values) if v>1]
    out.put(int(bool(exceptions)),1)
    if exceptions:
        direct, gaps = Bits(),Bits()
        for value in values:
            direct.gamma(value)
        gaps.gamma(len(exceptions))
        prev = -1
        for i,v in exceptions:
            gaps.gamma(i-prev)
            gaps.gamma(v-1)
            prev = i
        out.put(int(gaps.n<direct.n),1)
        out.add(gaps if gaps.n<direct.n else direct)
    return out


def unpack_degrees(bits,n):
    values = [1]*n
    if bits.get(1):
        if bits.get(1):
            k = -1
            for _ in range(bits.positive()):
                k += bits.positive()
                values[k] = 1+bits.positive()
        else:
            values = [bits.positive() for _ in range(n)]
    return tuple(values)


def joint(books,a,b,plan):
    s,o = books
    x = s.encode(a) if a else Bits()
    y = o.encode(b) if b else Bits()
    code = Bits()
    code.put(2 if a and b else int(not a),2)
    code.add(x)
    code.add(y)
    if plan=="edit" and a and b:
        other = Bits()
        other.put(3,2)
        other.put(int(x.n>y.n),1)
        other.add(x if x.n<=y.n else y)
        edits = tuple(sorted(set(a)^set(b)))
        other.put(int(bool(edits)),1)
        if edits:
            other.add(s.encode(edits))
        if other.n<code.n:
            return other
    return code


def unjoint(bits,books):
    mode = bits.get(2)
    if mode==3:
        base = bits.get(1)
        values = books[base].decode(bits)
        delta = books[0].decode(bits) if bits.get(1) else ()
        other = tuple(sorted(set(values)^set(delta)))
        return (other,values) if base else (values,other)
    return (books[0].decode(bits) if mode!=1 else (),
            books[1].decode(bits) if mode!=0 else ())


def keys(ids):
    if len(ids)==1:
        return b""
    residual = [b-a-1 for a,b in zip(ids,ids[1:])]
    width = max(residual).bit_length()
    flat = Bits()
    var = bytearray([65])
    for d in residual:
        flat.put(d,width)
        while d>=128:
            var.append((d&127)|128)
            d >>= 7
        var.append(d)
    return min((bytes([width])+flat.dump(),bytes(var)),key=len)


def get_keys(raw,first,count):
    ids = [first]
    if count==1:
        return ids,0
    width = raw[0]
    pos = 1
    check(width<=65,"key codec")
    if width<65:
        pos += ((count-1)*width+7)//8
        inp = Bits(raw[1:pos])
    while len(ids)<count:
        if width==65:
            d = shift = 0
            while True:
                byte = raw[pos]
                pos += 1
                d |= (byte&127)<<shift
                if byte<128:
                    break
                shift += 7
        else:
            d = inp.get(width)
        ids.append(ids[-1]+d+1)
    if width<65:
        inp.finish()
    return ids,pos


def page(ids,rows):
    body = Bits()
    lengths = []
    for i in range(0,len(rows),8):
        start = body.n
        for row in rows[i:i+8]:
            body.add(row)
        lengths.append(body.n-start)
    micro = Bits()
    if len(lengths)>1:
        width = max(lengths).bit_length()
        micro.put(width,8)
        for n in lengths[:-1]:
            micro.put(n,width)
    index = keys(ids)
    data = index+micro.dump()+body.dump()
    return data, (len(index),len(micro.dump()),body.n,(-body.n)%8)


def encode(roster,side,plan,values):
    """values[key] gives (support S, support O) or (labels, degrees, locators)."""
    books = [Labels(roster,side)] if side!="dual" else [Labels(roster,s) for s in ("s","o")]
    table = b"".join(pack("<QII",*row) for row in roster)
    ordered = sorted(values)
    pages = []
    pairs = 0
    totals = [0,0,0,0]
    for i in range(0,len(ordered),64):
        ids = ordered[i:i+64]
        encoded = []
        prior = {}
        for key in ids:
            if side=="dual":
                x,y = values[key]
                row = joint(books,x,y,plan)
                pairs += len(set(x)|set(y))
            else:
                labels,counts,slots = values[key]
                labels_coder = books[0]
                row = labels_coder.encode(labels,plan)
                pairs += len(labels)
                if plan=="degree" or (plan=="tile" and side=="s"):
                    row.add(degrees(counts))
                if plan in ("locator","tile"):
                    for p,d,slot in zip(labels,counts,slots,strict=True):
                        if plan=="locator" or p not in prior:
                            row.put(slot,labels_coder.location[p])
                        else:
                            check(prior[p]==slot,"tile rank")
                        prior[p] = slot+(d if side=="s" else 1)
            encoded.append(row)
        data,metrics = page(ids,encoded)
        pages.append((ids[0],data))
        totals = [a+b for a,b in zip(totals,metrics,strict=True)]
    if plan=="book":
        table += books[0].directory()
    header = pack("<8s7Q",b"TLSUP001",SIDES.index(side),PLANS.index(plan),len(roster),
                  len(ordered),pairs,len(pages),len(table)).ljust(128,b"\x00")
    size = len(pages)*16+8
    start = len(header)+len(table)+size
    directory = bytearray()
    packed = bytearray()
    for first,data in pages:
        directory += pack("<QQ",first,start+len(packed))
        packed += data
    directory += pack("<Q",start+len(packed))
    raw = header+table+directory+packed
    ledger = (len(ordered),pairs,len(pages),size,*totals,len(table),len(raw))
    return raw,ledger,books[0]


def decode(raw):
    magic,which,scheme,p,n,pairs,pages,total = unpack_from("<8s7Q",raw)
    check(magic==b"TLSUP001" and pages==(n+63)//64 and raw[64:128]==bytes(64),"header")
    side,plan = SIDES[which],PLANS[scheme]
    roster = [unpack_from("<QII",raw,128+i*16) for i in range(p)]
    books = [Labels(roster,side)] if side!="dual" else [Labels(roster,s) for s in ("s","o")]
    if plan=="book":
        books[0].load(raw[128+p*16:128+total])
    begin = 128+total
    directory = [unpack_from("<QQ",raw,begin+j*16) for j in range(pages)]
    terminal, = unpack_from("<Q",raw,begin+16*pages)
    check(terminal==len(raw),"terminal")
    result = {}
    counted = 0
    for j,(first,offset) in enumerate(directory):
        end = directory[j+1][1] if j+1<pages else len(raw)
        chunk = raw[offset:end]
        count = min(64,n-j*64)
        ids,used = get_keys(chunk,first,count)
        lengths = []
        if count>8:
            width = chunk[used]
            used += 1
            r = (count-1)//8
            extent = (r*width+7)//8
            cuts = Bits(chunk[used:used+extent])
            lengths = [cuts.get(width) for _ in range(r)]
            cuts.finish()
            used += extent
        stream = Bits(chunk[used:])
        prior = {}
        for k,key in enumerate(ids):
            if k%8==0:
                check(stream.position==sum(lengths[:k//8]),"micro offset")
            if side=="dual":
                a,b = unjoint(stream,books)
                counted += len(set(a)|set(b))
                result[key] = (a,b)
            else:
                book = books[0]
                labels = book.decode(stream,plan)
                counted += len(labels)
                counts = ()
                if plan=="degree" or (plan=="tile" and side=="s"):
                    counts = unpack_degrees(stream,len(labels))
                slots = []
                if plan in ("locator","tile"):
                    for t,ordinal in enumerate(labels):
                        if plan=="locator" or ordinal not in prior:
                            value = stream.get(book.location[ordinal])
                        else:
                            value = prior[ordinal]
                        prior[ordinal] = value+(counts[t] if counts else 1)
                        slots.append(value)
                result[key] = (labels,counts,tuple(slots))
        stream.finish()
    check(len(result)==n and counted==pairs and list(result)==sorted(result),"summary")
    return roster,side,plan,result
