"""Independent replay from the anonymous occupied cells, including paid margins."""
from collections import Counter
from hashlib import sha256
from struct import Struct

from common import (ANS, AUDIT, HIST, MAX, SEG, digest, encode, need,
                    parse_manifest, pin)

TRUTH = {"joint": "1ecb4b19c98402aeb7bb16fd3e34679dde0eae5b58de8ff2c765dd7074ad0e58",
         "table": "c59473e35642d6825bee52dab03cef21a45e1ad9232a650281b7fa590eeed821"}
HIST_FILES = {"registration.json", "hist.tsv", "moments.tsv", "control.tsv",
              "admission.json", "rehash.json", "worker.rc", "report.json"}
HEAD = Struct("<8sI")
CELL = Struct("<IIQ")
DIRECT = "frame n nnz q11 q21 q12 q22 wedge balanced upper hubs maxprod"
COST = "frame n nnz rows cols inner sparse margins pivot_sparse pivot_dense adaptive selected"
CONTROL = "frame n rows cols r_single c_single r_max c_max r_sq c_sq answer"


def authority(kind, hp, witness):
    if kind == "tiny":
        need(hp is None and witness is None, "tiny authority")
        return None
    need(kind == "real" and set(witness) == {"inventory", "registration", "report"}, "authority")
    seal = witness["inventory"].encode("ascii")
    need(digest(seal) == pin(hp), "parent histogram commitment")
    files = parse_manifest(seal)
    need(set(files) == HIST_FILES, "parent histogram inventory")
    for name in ("registration", "report"):
        need(digest(encode(witness[name])) == files[name+".json"], "unsealed parent")
    reg = witness["registration"]
    expected = dict(protocol="margin-01", kind=kind, kit=HIST, binary=pin(reg["binary"]),
                    seg=SEG[kind], timeout=900, control=[ANS, AUDIT])
    need(encode(reg) == encode(expected), "histogram protocol or prior full oracle")
    t = witness["report"]
    need(t["stage"] == "histogram" and t["kind"] == kind and t["kit"] == HIST and
         t["complete"] is True and t["hist"] == files["hist.tsv"] and t["control"] == files["control.tsv"],
         "unadmitted histogram")
    return t


def row(values):
    return ("\t".join(map(str, values))+"\n").encode("ascii")


def put(b, n):
    while n >= 128:
        b.append((n & 127) | 128)
        n >>= 7
    b.append(n)


def axis(out, counts):
    put(out, len(counts))
    last = 0
    for d in sorted(counts):
        q = counts[d]
        put(out, 2*(d-last)+(q > 1))
        if q > 1:
            put(out, q-1)
        last = d


def sparse(out, cells, a, b):
    r, c = a, b
    for d, e, h in cells:
        if d <= a or e <= b:
            continue
        nc = d != r
        gap = e-(b if nc else c)
        put(out, 4*gap+2*(h > 1)+nc)
        if nc:
            put(out, d-r)
        if h > 1:
            put(out, h-1)
        r, c = d, e


def representations(n, data, r, c):
    # All frames are nonempty in the two registered generations.
    a, b = min(r), min(c)
    inner = sum(d > a and e > b for d, e, h in CELL.iter_unpack(data))
    h = bytearray()
    put(h, n)
    account = bytearray()
    axis(account, r)
    axis(account, c)
    first = h.copy()
    sparse(first, CELL.iter_unpack(data), 0, 0)
    second = h+b"\0"+account
    put(second, inner)
    sparse(second, CELL.iter_unpack(data), a, b)
    choices = [(first, "sparse"), (second, "pivot_sparse")]
    area = (len(r)-1)*(len(c)-1)
    full = None
    if len(h)+1+len(account)+area < min(len(first), len(second)):
        third = h+b"\1"+account
        col = {v: i for i, v in enumerate(sorted(c)[1:])}
        idx = {v: i for i, v in enumerate(sorted(r)[1:])}
        cursor = 0
        for d, e, m in CELL.iter_unpack(data):
            if d != a and e != b:
                absolute = idx[d]*len(col)+col[e]
                third.extend(bytes(absolute-cursor))
                put(third, m)
                cursor = absolute+1
        third.extend(bytes(area-cursor))
        full = len(third)
        choices.append((third, "pivot_dense"))
    chosen, label = min(choices, key=lambda pair: len(pair[0]))
    return first, chosen, (len(r), len(c), inner, len(first), len(account),
                           len(second), full if full is not None else "-", len(chosen), label)


def frame(n, data):
    r, c = Counter(), Counter()
    q11 = q21 = q12 = q22 = wedge = balanced = upper = hubs = maxprod = mass = 0
    last = (0, 0)
    for d, e, frequency in CELL.iter_unpack(data):
        need(d and e and frequency and last < (d, e), "unsorted or nonpositive degree pair")
        last = d, e
        r[d] += frequency
        c[e] += frequency
        mass += frequency
        prod = d*e
        q11 += frequency*prod
        q21 += frequency*d*d*e
        q12 += frequency*d*e*e
        q22 += frequency*prod*prod
        wedge += frequency*(d-1)*(e-1)
        balanced += (d == e)*frequency
        upper += (d < e)*frequency
        hubs += (min(d, e) >= 16)*frequency
        maxprod = max(maxprod, prod)
    need(mass == n and q22 < 1 << 128, "mass or overflow")
    for counts in (r, c):
        for key in counts:
            units, remainder = divmod(counts[key], key)
            need(remainder == 0 and units > 0, "nonintegral degree count")
            counts[key] = units
    for d, e, frequency in CELL.iter_unpack(data):
        need(frequency <= r[d]*c[e], "too many edges for a class pair")
    m, g = sum(r.values()), sum(c.values())
    rsq = sum(d*d*r[d] for d in r)
    csq = sum(e*e*c[e] for e in c)
    need(max(r) <= g and max(c) <= m and wedge == q11+n-rsq-csq and q11 <= n*n, "margins")
    moments = (q11, q21, q12, q22, wedge, balanced, upper, hubs, maxprod)
    controls = (m, g, r[1], c[1], max(r), max(c), rsq, csq, q11)
    return r, c, moments, controls


class Commitment:
    def __init__(self, prefix=b""):
        self.size = len(prefix)
        self.sha = sha256(prefix)

    def add(self, raw):
        self.size += len(raw)
        self.sha.update(raw)

    def get(self):
        return [self.size, self.sha.hexdigest()]


def exact(file, n):
    data = file.read(n)
    need(len(data) == n, "truncated joint matrix")
    return data


def prove(stream, kind, hist):
    magic, count = HEAD.unpack(exact(stream, HEAD.size))
    tiny = kind == "tiny"
    need(magic == b"TLJDM001" and count == (521 if tiny else 8604), "raw header")
    raw = Commitment(HEAD.pack(magic, count))
    base = Commitment(HEAD.pack(b"TLJDS001", count))
    adaptive = Commitment(HEAD.pack(b"TLJDA001", count))
    answers = Commitment(row(DIRECT.split()))
    costs = Commitment(row(COST.split()))
    margin = Commitment(row("frame side degree count".split()))
    control = Commitment(row(CONTROL.split()))
    totals = Counter(predicates=count)
    extras = Counter()
    selector = {}
    for fi in range(count):
        head = exact(stream, CELL.size)
        i, k, n = CELL.unpack(head)
        need(i == fi and 1 <= k <= min(n, 8388608) and n <= 300000000, "frame extent")
        raw.add(head)
        need(raw.size + CELL.size*k <= MAX, "matrix file cap")
        data = exact(stream, CELL.size*k)
        raw.add(data)
        r, c, moments, stats = frame(n, data)
        for side, freqs in (("R", r), ("C", c)):
            for d in sorted(freqs, reverse=True):
                margin.add(row((i, side, d, freqs[d])))
        control.add(row((i, n, *stats)))
        answers.add(row((i, n, k, *moments)))
        sparse, picked, price = representations(k, data, r, c)
        costs.add(row((i, n, k, *price)))
        base.add(sparse)
        adaptive.add(picked)
        totals.update(triples=n, rows=stats[0], columns=stats[1], buckets=len(r)+len(c), answer=moments[0])
        totals["peak_buckets"] = max(totals["peak_buckets"], len(r)+len(c))
        extras.update(nnz=k, q21=moments[1], q12=moments[2], q22=moments[3], wedge=moments[4],
                      balanced=moments[5], upper=moments[6], hubs=moments[7])
        extras["maxprod"] = max(extras["maxprod"], moments[8])
        s = selector.setdefault(price[-1], Counter())
        s.update(frames=1, edges=n, nnz=k, baseline=len(sparse), chosen=len(picked),
                 margins=price[4] if price[-1] != "sparse" else 0)
    need(not stream.read(1), "trailing raw bytes")
    if tiny:
        need(totals["triples"] == 7023 and extras["nnz"] == 1539 and
             raw.get()[1] == TRUTH["joint"] and answers.get()[1] == TRUTH["table"], "tiny oracle")
    else:
        need((totals["triples"], totals["rows"], totals["columns"]) ==
             (1253567798, 825288511, 369686747), "real totals")
        need(hist["totals"] == dict(totals) and [hist["hist_bytes"], hist["hist"]] == margin.get()
             and hist["control"] == control.get()[1], "prior answers or histogram disagreement")
    expected = {"forward/joint.bin": raw.get(), "reverse/joint.bin": raw.get(),
                "wire/sparse.bin": base.get(), "wire/adaptive.bin": adaptive.get(),
                "wire/frames.tsv": costs.get()}
    for name in ("forward/direct.tsv", "reverse/direct.tsv", "wire/direct.tsv",
                 "raw.tsv", "sparse.tsv", "adaptive.tsv"):
        expected[name] = answers.get()
    return dict(files=expected, totals=dict(totals), queries=dict(extras), selector=selector,
                hist=margin.get(), control=control.get(), raw=raw.get(), table=answers.get())
