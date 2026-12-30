"""Independent small-graph work accounting and packed-axis descriptor ledger."""
from collections import Counter, defaultdict
from itertools import groupby
from struct import iter_unpack, unpack, pack

from cases import STRIDES
from fixture import need

ORIGINAL = ("scan", "guard", "subjects", "ends", "hist", "stream", "anchors", "joint")
BASE = ("guard", "stream", "anchors", "joint")
FACTORS = ("subjects", "ends", "hist")
FORCED = ("stage256", "stage2048")
HYBRIDS = ("hybrid256", "hybrid2048")
NEW = FORCED+HYBRIDS+("simple",)
VARIANTS = ORIGINAL+NEW
IDS = {name: i for i, name in enumerate(ORIGINAL+("ones", "mode", "combined")+NEW, 1)}
ROUTES = BASE+NEW
STAGE = "stage_width stage_bytes stage_items stage_batches stage_reads stage_writes stage_reuse".split()
TIMING = {"time": ("guard", "simple", *HYBRIDS),
          "stages": ("joint", *FORCED),
          "anchors": ("guard", "anchors", "joint")}
PACK_S = ("subjects", "stream", "joint")
PACK_E = ("ends", "stream", "joint")
PACK_H = ("hist", "stream", "joint")
SKIP = ("anchors", "joint")
GEOMETRY = ("predicate", "stride", "s_span", "s_packed", "e_span", "e_packed")


def ceildiv(x, d):
    return (x+d-1)//d


def tsv(header, rows):
    return ("\t".join(header) + "\n" +
            "".join("\t".join(map(str, row)) + "\n" for row in rows)).encode("ascii")


def descriptors(file, roster, samples=None):
    """Read all S/E descriptors, retaining a declared evidence sample on request."""
    def take(length):
        b = file.read(length)
        need(len(b) == length, "short descriptor")
        return b

    def axis(total):
        n, base, code = unpack("<3Q", take(24))
        need(n == total, "shape")
        if code <= 65:
            logical = 0 if code == 65 else ceildiv(code*n, 64)
            fast = n if code in (0, 65) else 0
            file.seek(8*logical, 1)
            return logical, fast
        need(134 <= code <= 138, "axis encoding")
        page = 1 << (code-128)
        blocks = ceildiv(n, page)
        words = fast = 0
        for j, (_, meta) in enumerate(iter_unpack("<2Q", take(blocks*16))):
            width = meta & 127
            need(meta >> 8 == words and width <= 64, "axis page geometry")
            size = min(page, n-j*page)
            if width == 0:
                fast += size
            words += ceildiv(size*width, 64)
        need(words == base, "payload words")
        file.seek(8*words, 1)
        return words+2*blocks, fast

    file.seek(-32, 2)
    tag, frames, n, offset = unpack("<8s3Q", take(32))
    need(tag == b"TLCRS001" and frames == len(roster)
         and n == sum(item[1] for item in roster), "footer")
    file.seek(offset)
    directory = iter_unpack("<4Q", take(32*frames))
    rows = []
    end = 0
    for (p, n, g, b, kind), (pid, edges, at, length) in zip(roster, directory, strict=True):
        need((p, n, end) == (pid, edges, at), "directory mismatch")
        end += length
        if kind != "I":
            continue
        file.seek(at)
        h = unpack("<15Q", take(120))
        need((h[3], h[4], h[5], h[8], h[9]) == (p, n, g, 73, b), "frame mismatch")
        subject = axis(n)
        mark = file.tell()
        ends = axis(g)
        if samples is not None and len(rows)%97 == 0 and g <= 8192 and n > 1 << b:
            size = file.tell()-mark
            file.seek(mark)
            samples.extend(pack("<QQ",p,size))
            samples.extend(take(size))
        rows.append((p,h[10],*subject,*ends))
        need(file.tell() <= end, "frame overrun")
    need(offset == end, "coverage")
    return tsv(GEOMETRY, rows)


def axis_model(values, shift, stream):
    """Derive the expected width of every fixture page from sorted values."""
    if len(values) > 1 and all(v == values[0]+i for i, v in enumerate(values)):
        return 0, 0, len(values) if stream else 0
    length = 1 << shift if shift else len(values)
    total = read = trivial = 0
    for start in range(0, len(values), length):
        part = values[start:start+length]
        slope = int(bool(shift) and all(v >= part[0]+i for i, v in enumerate(part)))
        width = max(v-part[0]-slope*i for i, v in enumerate(part)).bit_length()
        payload = ceildiv(width*len(part), 64)
        total += payload + (2 if shift else 0)
        read += 2 if shift else 0
        if not width:
            trivial += len(part)
        else:
            read += sum(1+int((i*width)%64+width > 64) for i in range(len(part)))
    return total, total if stream else read, trivial if stream else 0


def bypass(degrees, b, q, stride, work):
    """Mark skipped singleton ordinals and charge sampled prefix lookups."""
    g = len(degrees)
    gone = set()
    if q == 1:
        return gone
    touched = set()
    anchor_bits = q*(b+1)
    x = 0
    while x < g:
        if degrees[x] != 1:
            x += 1
            continue
        y = x+1
        while y < g and degrees[y] == 1:
            y += 1
        z = g if y == g else y//stride*stride
        price = (z-x)*((q-1).bit_length()+1)
        if z > x and (z == g or price >= 64*(2+ceildiv(anchor_bits, 64))):
            gone.update(range(x, z))
            work["skipped_groups"] += ceildiv(z, stride)-x//stride
            if z < g:
                anchor = z//stride-1
                pages = set(range(anchor*anchor_bits//64, ceildiv((anchor+1)*anchor_bits, 64)))
                touched.update(pages)
                work["a_span"] += 1
                work["a_fetches"] += 1+len(pages)
        x = y
    work["a_span"] += len(touched)
    work["skipped_ones"] = len(gone)
    return gone


def histogram(postings, b, q, stride, arm, work):
    if q == 1:
        return
    skipped = (bypass([len(s) for s in postings], b, q, stride, work)
               if arm in SKIP else set())
    reads = []
    low = 0
    for label, slots in enumerate(postings):
        d = len(slots)
        m, cap = sorted((d, q-1))
        width = (cap//m).bit_length()-1
        high = low + width*m
        end = high + m + (cap >> width)
        if label not in skipped:
            work["h_values"] += m
            if d == 1:
                reads.extend(range(low//64, ceildiv(end, 64)))
            else:
                ids = [s >> b for s in slots]
                codes = ids if d < q else [sum(x < j for x in ids) for j in range(1, q)]
                # Derive the bit positions of all high ones. The scalar
                # traversal interleaves high words and associated low fields.
                groups = defaultdict(list)
                for i, v in enumerate(codes):
                    groups[(high+i+(v >> width))//64].append(i)
                for idx in range(high//64, ceildiv(end, 64)):
                    reads.append(idx)
                    if width:
                        for i in groups[idx]:
                            reads.extend(range((low+i*width)//64,
                                               ceildiv(low+(i+1)*width, 64)))
        low = end
    work["h_span"] = len(set(reads))
    work["h_fetches"] = sum(1 for _ in groupby(reads)) if arm in PACK_H else len(reads)


def reference(p, triples, b, shift, arm):
    """Reconstruct all trace counters from a raw, sorted, unique edge list."""
    n = len(triples)
    guard = arm != "scan"
    q = ceildiv(n, 1 << b)
    subjects = [x for x, y in triples]
    outgoing = Counter(subjects)
    objects = defaultdict(list)
    for i, (_, y) in enumerate(triples):
        objects[y].append(i)
    postings = [objects[y] for y in sorted(objects)]
    g = len(postings)
    ends = []
    for positions in postings:
        ends.append((ends[-1] if ends else 0)+len(positions))
    work = Counter(s_values=n, tiles_bytes=16*ceildiv(n, 64), blocks_bytes=16*q*int(guard))
    work["s_span"], work["s_fetches"], work["s_fast"] = axis_model(subjects, shift, arm in PACK_S)
    if guard and g == n:
        work["singleton_frame"] = n
    else:
        work["e_values"] = g
        work["e_span"], work["e_fetches"], work["e_fast"] = axis_model(ends, shift, arm in PACK_E)
        if guard and len(set(outgoing.values())) == 1:
            work["regular_frame"] = n
        else:
            histogram(postings, b, q, STRIDES.get(p-(1 << 60), 64), arm, work)
            work["beta"] = int(guard)
            work["lane_bytes"] = q*24
            first = {}
            for i, x in enumerate(subjects):
                first.setdefault(x, i)
            touched = set()
            for low in range(0, n, 1 << b):
                past = min(n, low+(1 << b))
                rows = set(subjects[low:past])
                weights = {outgoing[x] for x in rows}
                by_object = sorted(range(low, past), key=lambda i: triples[i][1])
                for pos, group in groupby(enumerate(by_object, low), key=lambda z: triples[z[1]][1]):
                    slots = list(group)
                    work["cells"] += 1
                    if guard and len(objects[pos]) == 1:
                        work["equal"] += len(slots)
                    elif guard and len(weights) == 1:
                        work["uniform"] += len(slots)
                    elif guard and len(slots) == len(rows):
                        work["complete"] += len(slots)
                    else:
                        work["fields"] += len(slots)
                        for rank, slot in slots:
                            a, z = (rank*b)//64, ((rank+1)*b-1)//64
                            touched.update((a, z))
                            work["straddles"] += int(a != z)
                            x = subjects[slot]
                            tile = (slot//64)*64
                            work["neighbor_words"] += int(first[x] < tile or
                                                          first[x]+outgoing[x] >= min(tile+64, n))
            work["inverse_words"] = len(touched)
    work["scratch_bytes"] = work["tiles_bytes"]+work["blocks_bytes"]+work["lane_bytes"]
    return work


def heavy(n, g, b):
    return b == 18 and n >= (1 << 26) and 4*g < n


def route(arm, n, g, b):
    if arm in FORCED or (arm in HYBRIDS and heavy(n, g, b)):
        return "joint", 256 if arm.endswith("256") else 2048
    if arm in HYBRIDS or arm == "simple":
        return ("joint" if 4*g > n else "guard"), 0
    return arm, 0


def staged(work, n, b, width):
    """Charge a dense stage per lane, including slots resolved by guards."""
    result = Counter(work)
    if not width or work["singleton_frame"] or work["regular_frame"]:
        return result
    block = 1 << b
    lanes = ceildiv(n, block)
    need(lanes <= 1024, "lane cap")
    size = 4*lanes*width
    batches = sum(ceildiv(min(block, n-lo), width) for lo in range(0, n, block))
    result.update(stage_width=width, stage_bytes=size, stage_items=n,
                  stage_batches=batches, stage_reads=n, stage_writes=n,
                  stage_reuse=work["fields"] + work["straddles"] - work["inverse_words"],
                  scratch_bytes=size)
    need(result["stage_reuse"] >= 0, "negative reuse")
    return result


def expected(p, triples, b, shift, arm):
    n, g = len(triples), len({obj for _, obj in triples})
    backend, width = route(arm, n, g, b)
    return staged(reference(p, triples, b, shift, backend), n, b, width)
