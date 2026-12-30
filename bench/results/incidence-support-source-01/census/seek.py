"""Read requested keys from tiny wire images, including tile locator replay."""
from bisect import bisect_left, bisect_right
from struct import unpack_from
from audit import examples, expected, unpack, wire
from codec import Bits, Labels, PLANS, SIDES, check, encode, get_keys, unjoint, unpack_degrees


class Reader:
    def __init__(self, raw):
        magic, side, plan, p, n, _, pages, table = unpack_from("<8s7Q", raw)
        check(magic == b"TLSUP001" and pages == (n+63)//64, "header")
        self.side, self.plan = SIDES[side], PLANS[plan]
        self.n = n
        roster = [unpack_from("<QII",raw,128+i*16) for i in range(p)]
        self.books = [Labels(roster,s) for s in (("s","o") if self.side=="dual" else (self.side,))]
        if self.plan == "book":
            self.books[0].load(raw[128+16*p:128+table])
        start = 128+table
        self.first = [unpack_from("<Q", raw, start+16*i)[0] for i in range(pages)]
        self.bounds = [unpack_from("<Q", raw, start+16*i+8)[0] for i in range(pages)]
        self.bounds.append(unpack_from("<Q",raw,start+16*pages)[0])
        check(self.bounds[-1] == len(raw), "terminal")
        self.raw = raw

    def keys(self):
        for i,first in enumerate(self.first):
            page = self.raw[self.bounds[i]:self.bounds[i+1]]
            ids, _ = get_keys(page,first,min(64,self.n-i*64))
            yield from ids

    def find(self, key):
        page = bisect_right(self.first,key)-1
        if page < 0:
            return None, 0
        raw = self.raw[self.bounds[page]:self.bounds[page+1]]
        count = min(64,self.n-64*page)
        ids, start = get_keys(raw,self.first[page],count)
        index = bisect_left(ids,key)
        if index == len(ids) or ids[index] != key:
            return None, 0
        segment = 0 if self.plan == "tile" else index//8
        offset = 0
        if count>8:
            w = raw[start]
            start += 1
            size = (((count-1)//8)*w+7)//8
            lengths = Bits(raw[start:start+size])
            offset = sum(lengths.get(w) for _ in range(segment))
            start += size
        body = Bits(raw[start:])
        body.position = offset
        prior = {}
        visited = index-8*segment+1
        for _ in range(visited):
            if self.side == "dual":
                row = unjoint(body,self.books)
                continue
            book = self.books[0]
            labels = book.decode(body,self.plan)
            counts = ()
            if self.plan == "degree" or (self.plan == "tile" and self.side == "s"):
                counts = unpack_degrees(body,len(labels))
            slots = []
            if self.plan in ("tile","locator"):
                for i,p in enumerate(labels):
                    if self.plan == "tile" and p in prior:
                        location = prior[p]
                    else:
                        location = body.get(book.location[p])
                    slots.append(location)
                    prior[p] = location+(counts[i] if counts else 1)
            row = (labels,counts,tuple(slots))
        return row, visited


def test(inputs):
    roster, views = unpack(wire(inputs))
    keys = set().union(*views)
    sample = [0,(1<<64)-1,1<<58,1<<61]
    probes = {x for i,x in enumerate(sorted(keys)) if i%11==0 or i%64 in (7,8,62,63,0)}
    probes.update(sample)
    probes.update({x+1 for x in probes if x<(1<<64)-1})
    found = missing = attempts = largest_full = largest_tile = 0
    for side, plans in (("s", PLANS[:8]),("o", PLANS[:8]),("dual", PLANS[8:])):
        for plan in plans:
            source = expected(side,plan,views,roster)
            image,_,_ = encode(roster,side,plan,source)
            reader = Reader(image)
            for key in sorted(probes):
                row, visits = reader.find(key)
                attempts += 1
                if key not in source:
                    check(row is None and visits==0,"unrepresented key")
                    missing += 1
                    continue
                found += 1
                if plan == "tile":
                    largest_tile = max(largest_tile,visits)
                else:
                    largest_full = max(largest_full,visits)
                if side=="dual":
                    check(source[key] == row,"joint")
                    continue
                labels, degrees, slots = source[key]
                observed_labels, observed_degrees, observed_slots = row
                check(observed_labels == labels,"predicates")
                if plan == "degree" or (plan == "tile" and side == "s"):
                    check(observed_degrees == degrees,"degrees")
                if plan in ("locator","tile"):
                    check(observed_slots == slots,"locations")
    check(found+missing == attempts and largest_full <= 8 and largest_tile <= 64, "bound")
    return attempts,found,missing,largest_full,largest_tile


if __name__ == "__main__":
    for name,edges in examples():
        print(name,*test(edges),sep="\t")
