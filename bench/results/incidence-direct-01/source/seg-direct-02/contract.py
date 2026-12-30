"""Strict receipt and admission checks for one full derived-55-v1 build."""
from bisect import bisect_right
import hashlib
from itertools import accumulate
import json
from pathlib import Path
import re
import stat
import struct

HERE = Path(__file__).resolve().parent
PATCH = "4c0795d446048c35a7297cc9de2da64f15c766242e97e66389653972a076a858"
RECT = "c52ddab18183b4bb853d28934798dbe9727a9e4f55724718d48495b0b0184242"
PARTS = "8a03f445afa0345c9e9d2b70fb1c706c707d3a4d37fa540500fccec31939f978"
HDT_FEED = "056f8fb73454377b96d340956c82eff681ddc43644abec0fbc2cd2f44e7acf07"
CODEMAP = "eeb111b0587094be78c512010329e91f30fb7464a628ba675fc8a9b317f0cf30"
LAUNCH = "8af4cf390183dfa873ca0da30ca8d8069c12370259c2dee312e9b63815d65abb"
STOCK = "12f94fdd6e4558ef595a42ae23b3ffe8ab3a3d7955b306b794c889bc137813e7"
VERSION = "seg-direct-02"
CODES_RECEIPT = "70f030befe24c035fb6484da4aae32021577a38595cb0b0eac2c35e510cfb180"
MAP_LOG = "df004d65a314d4ac61fbabc45f8b60cfbe3c957a2fa4970155fd98cd627f0c07"
MEMORY = 12 << 30
PREDICATES = 8604
LIMITS = ["--limits","300000000","3221225472","300000000","segment"]
PARTITION = dict(scatter_passes=3, slab_rows=434418308, charged_bytes=5038014180)


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def encode(x):
    return (json.dumps(x,sort_keys=True,allow_nan=False,separators=(",",":"))+"\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    obj=dict(pairs)
    need(len(pairs)==len(obj),"duplicate member")
    return obj


def parse(raw):
    result=json.loads(raw,object_pairs_hook=unique)
    encode(result)
    return result


def size(p):
    s=p.lstat()
    need(stat.S_ISREG(s.st_mode),"not a regular file "+str(p))
    return s.st_size


def small(p,limit=1<<20):
    need(size(p)<=limit,"excessive metadata "+p.name)
    return p.read_bytes()


def pinned(p,pin):
    raw=small(p)
    need(digest(raw)==pin,"wrong file "+p.name)
    return raw


pins=parse(pinned(HERE/"pins.json",STOCK))
source,whole=pins["input"],pins["full"]
N=whole["rows"]
SEG=whole["stock_seg_bytes"]
DICT=source["dictionary_bytes"]
CODES=source["bytes"]
RETAINED=SEG+DICT
PAYLOAD=RETAINED+CODES
START_FREE=PAYLOAD+(512<<20)
FLOOR=384<<20


def verify_fixed(obj,wanted,reason):
    for k,v in wanted.items():
        need(k in obj and encode(obj[k])==encode(v),reason+" "+k)


def dictionary_log(stdout,stderr):
    # Exactly Variant::finish then lazy_dictionary::write_dictionary_map.
    need(stdout == b"", "unexpected dictionary stdout")
    need(len(stderr) == 128 and digest(stderr) == MAP_LOG, "dictionary diagnostic seal")
    match = re.fullmatch(
        rb"derived WDBench 13741626: 1 language tag and 54 IRI substitutions\n"
        rb"dictionary sorted runs: ([1-9][0-9]{0,9}) bytes, ([1-9][0-9]{0,2}) name, "
        rb"([1-9][0-9]{0,2}) literal\n", stderr)
    need(match is not None, "dictionary diagnostic format")
    compressed,names,literals = map(int,match.groups())
    need(0 < compressed <= 6<<30 and 0 < names <= 128 and 0 < literals <= 128,
         "compressed run limits")
    return dict(compressed_run_bytes=compressed,name_runs=names,literal_runs=literals)


def dictionary(raw):
    obj=parse(raw)
    extra={"unique","duplicate_codes","unique_iri_blank_literal","duplicate_codes_by_role_spo",
           "codes_sha256","triples_offset"}
    fields={k:v for k,v in source.items() if k not in ("groups","hdt_bytes")}
    need(set(obj)==set(fields)|extra,"receipt schema")
    verify_fixed(obj,fields,"map")
    need(re.fullmatch("[a-f0-9]{64}",obj["codes_sha256"]),"code table digest")
    need(type(obj["triples_offset"]) is int and 0<obj["triples_offset"]<source["hdt_bytes"],"offset")
    t,a=obj["unique_iri_blank_literal"],obj["duplicate_codes_by_role_spo"]
    need(type(t) is type(a) is list and len(t)==len(a)==3,"role lists")
    n,d=obj["unique"],obj["duplicate_codes"]
    need(all(type(i) is int and 0<=i<=source["codes"] for i in t+a+[n,d]),"count kinds")
    need(sum(t)==n==source["codes"]-d and t[0]>=PREDICATES and a[1]==0,"aliases")
    need(all(i<=d and i<lim for i,lim in zip(a,[92498623,PREDICATES,305877616],strict=True)),
         "role alias bounds")
    # Only this immutable HDT and importer are admitted. The reference
    # contains metadata, never term text or a pre-existing dictionary.
    need(digest(raw)==CODES_RECEIPT,"codemap receipt seal")
    return obj


def forecast(counts):
    """Independent via cumulative counts and binary search, not the producer's greedy loop."""
    pre=list(accumulate(counts,initial=0))
    base=(64<<20)+source["codes"]*4+PREDICATES*(128+8*512)
    lo,hi=max(counts),((6144<<20)-base)//8
    need(max(counts)<=hi and min(counts)>0,"partition infeasible")
    def parts(cap):
        result=[]
        i=0
        while i<len(counts):
            j=bisect_right(pre,pre[i]+cap)-1
            need(j>i,"stalled partition")
            result.append([i,j,pre[j]-pre[i]])
            i=j
        return result
    passes=len(parts(hi))
    while lo<hi:
        mid=(lo+hi)//2
        if len(parts(mid))<=passes:
            hi=mid
        else:
            lo=mid+1
    charge=max(base+8*lo,(64<<20)+source["codes"]*5,base+8*((source["codes"]+63)//64))
    return dict(scatter_passes=passes,slab_rows=lo,charged_bytes=charge),parts(lo)


def parts(raw, ids):
    need(digest(raw)==PARTS,"directory differs from independent conversion")
    rows=[parse(z) for z in raw.splitlines()]
    need(len(rows)==len(set(ids))==len(ids)==PREDICATES,"predicate count")
    need([int(z["predicate"]) for z in rows]==sorted(ids),"predicate ID correspondence")
    need(sum(r["rows"] for r in rows)==N and
         sum(r["length"] for r in rows)+32*(PREDICATES+1)==SEG,"payload totals")
    params,ranges=forecast([r["rows"] for r in rows])
    need(params==PARTITION,"partition prediction")
    return ranges


def predicate_ids(file,record):
    need(size(file)==CODES,"map byte count")
    with file.open("rb") as data:
        data.seek(source["predicate_start"]*8)
        ids=[p for p, in struct.iter_unpack("<Q",data.read(8*PREDICATES))]
    n,_,l=record["unique_iri_blank_literal"]
    need(len(set(ids))==PREDICATES and all(p>>60==1 and l<=p-(1<<60)<l+n for p in ids),
         "predicate entries")
    return ids


def numeric(raw,codes):
    r=dictionary(codes)
    # packed::edges logs once on each open. A census and three
    # scatter passes must sit between the launcher and producer JSON.
    lines=raw.split(b"\n")
    scan=f'{source["groups"]} predicate groups, {N} triples'.encode()
    need(len(raw)<=4096 and lines[-1]==b"" and len(lines)==4+PARTITION["scatter_passes"]
         and lines[1:-2]==[scan]*(1+PARTITION["scatter_passes"]),"producer scan receipts")
    pre,got=map(parse,(lines[0],lines[-2]))
    fixed=dict(receipt_sha256=digest(codes),dictionary_sha256=source["dictionary_sha256"])
    need(type(pre) is dict and set(pre)==set(fixed)|{"preflight_ns"} and
         lines[0]==json.dumps(pre,sort_keys=True).encode(),"launcher schema")
    verify_fixed(pre,fixed,"launcher")
    need(type(pre["preflight_ns"]) is int and pre["preflight_ns"]>0,"launcher interval")
    expected=dict(format="hdt-pso-v1",variant=source["variant"],order="PSO",scope="full",
                  hdt_sha256=source["hdt_sha256"],codes_sha256=r["codes_sha256"],
                  triples_offset=r["triples_offset"],pso_sha256=whole["pso_sha256"],
                  rows=N,bytes=N*24,predicates=PREDICATES,source_rows=N,
                  source_groups=source["groups"],canonical_predicates=PREDICATES,
                  terms=r["unique"],prefix_bits=9,memory_mib=6144,census_passes=1,
                  **PARTITION,scratch_disk_bytes=0)
    timings=("hdt_check_ns","codes_ns","census_ns","scatter_ns","sort_ns","emit_ns","wall_ns")
    need(type(got) is dict and list(got)==[*expected,*timings] and
         lines[-2]==json.dumps(got,separators=(",",":")).encode(),"producer schema")
    verify_fixed(got,expected,"producer")
    need(all(type(got[k]) is int and 0<got[k]<=got["wall_ns"] for k in timings),"producer clocks")
    need(sum(got[k] for k in timings[:-1])<=got["wall_ns"],"overlapping producer clocks")
    return got


def image(raw,cmd,order="-"):
    obj=parse(raw)
    wanted=dict(ok=True,command=cmd,order=order,rows=N,predicates=PREDICATES,
                bytes=SEG if order=="-" else N*24)
    need(set(obj)==set(wanted)|{"elapsed_ns"} and type(obj["elapsed_ns"]) is int and
         obj["elapsed_ns"]>0,"writer schema")
    verify_fixed(obj,wanted,"segment")


def stream(raw,order):
    need(encode(parse(raw))==encode(dict(bytes=N*24,sha256=whole[order.lower()+"_sha256"])),
         "incorrect "+order+" stream")
