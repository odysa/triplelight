"""Closed grammar, fixed fixture identities and immutable plan validation."""
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time

import stores
from stores import N,direct,stamp,selected as store,layout,policy,snapshot,require

HERE = Path(__file__).resolve().parent
TOTAL = {"155":3798059560441, "158":368869491}
SOURCE = {"155":"e45bd47fc948eb28662634fbc2ea3ef0824df3f8a3091ec9504ac3cb6a1be077",
          "158":"920475c5a9a43e99c51e4f27e177d877d2081b201f11e3a31c2f2ea79582e48e"}
PRED = {"155":"106","158":"279"}
APIS = {"ids":"wdbench-ids","owned":"wdbench-owned","http":"triplelight"}
from contract import ARMS as ROSTER
ARMS = {arm: policy(arm) for arm in ROSTER}
WEIGHTED = "inc_weighted"
PROVIDERS = ("weighted", WEIGHTED)
# Reserved for a separate, explicitly enrolled operator revision.
RESERVED = ("window","inc_window")
DEFAULT = dict(cache_mb=1024,memory_mb=1024,timeout=60,grace=3,startup_timeout=320,
               threads=1,scratch_mb=256,file_mb=64,min_free_mb=1024)
MAXIMA = dict(cache_mb=4096,memory_mb=4096,timeout=180,grace=30,startup_timeout=900,
              threads=16,scratch_mb=4096,file_mb=1024,min_free_mb=65536)
COUNT = b"SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o } LIMIT 1"
V = "wd-crossed-weighted-v1"



def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def wire(obj):
    return (json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()


def unique(pairs):
    result = dict(pairs)
    require(len(result)==len(pairs),"duplicate key")
    return result


def fail(_):
    raise ValueError("bad number")


def parse(data):
    return json.loads(data.decode("utf8"),object_pairs_hook=unique,parse_constant=fail)


def get(path, pin=None):
    raw = path.read_bytes()
    require(pin is None or digest(raw)==pin,"mismatch "+path.name)
    x = parse(raw)
    require(wire(x)==raw, "not canonical "+path.name)
    return x


def write(path, data):
    with path.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    return digest(data)


def save(path,obj):
    return write(path,wire(obj))


def kernel(pin):
    manifest = HERE/"SHA256SUMS"
    require(sha(manifest)==pin,"wrong kit pin")
    for line in manifest.read_text().splitlines():
        h,name = line.split("  ",1)
        path = HERE/name
        require(path.resolve()==path and path.is_relative_to(HERE) and sha(path)==h,"changed kit "+name)


def integer(n, low, high):
    require(type(n) is int and low <= n <= high,"out of range")
    return n


def query(c):
    require(type(c) is dict and set(c)=={"id","limit","offset"},"bounded case keys")
    tag = c["id"]
    require(type(tag) is str and tag in PRED,"unregistered source")
    limit = integer(c["limit"],1,128)
    offset = integer(c["offset"],0,(1<<63)-1)
    base = ("SELECT * WHERE { ?x1 <http://www.wikidata.org/prop/direct/P106> ?x2 . "
            f"?x3 <http://www.wikidata.org/prop/direct/P{PRED[tag]}> ?x2 .  }}").encode()
    require(digest(base)==SOURCE[tag],"source changed")
    raw = base + f" LIMIT {limit} OFFSET {offset}".encode()
    require(re.fullmatch(rb"SELECT [^\r\n]+ LIMIT [1-9][0-9]{0,2} OFFSET [0-9]{1,19}",raw),"slice")
    return raw


def page_size(c):
    return min(c["limit"],max(0,TOTAL[c["id"]]-c["offset"]))


def check_cases(cases,pages):
    require(type(cases) is list and type(pages) is list and 1 <= len(cases)==len(pages)<=128,"case roster")
    queries = []
    for c,ref in zip(cases,pages):
        q = query(c)
        require(q not in queries,"duplicate derivative")
        queries.append(q)
        require(type(ref) is dict and set(ref)==set(c)|{"total","pages"} and
                wire({k:ref[k] for k in c})==wire(c) and type(ref["total"]) is int and
                ref["total"]==TOTAL[c["id"]],"oracle case or cardinality")
        require(type(ref["pages"]) is list and len(ref["pages"])==2,"oracle roles")
        for i,part in enumerate(ref["pages"]):
            require(set(part)=={"page_first","rows"} and type(part["page_first"]) is int
                    and part["page_first"]==i,"orientation")
            rows = part["rows"]
            require(type(rows) is list and len(rows)==page_size(c),"oracle page size")
            for row in rows:
                require(type(row) is list and len(row)==3 and all(type(s) is str and s and
                        len(s)<=4096 and not any(ch.isspace() for ch in s) for s in row),"oracle IRI row")
    return queries


def design(batch,pages):
    require(type(batch) is dict and {"cases","slots"}<=set(batch)<={"cases","slots","limits"},"batch schema")
    options = batch.get("limits",{})
    require(type(options) is dict and options.keys()<=DEFAULT.keys(),"limits")
    limits = DEFAULT|options
    for k,value in limits.items():
        integer(value,1,MAXIMA[k])
    require(limits["file_mb"]<=limits["scratch_mb"],"file larger than scratch")
    limits.update(max_rows=128,max_bytes=65536,expected_triples=N)
    qs = check_cases(batch["cases"],pages)
    diag, jobs = {}, []
    slots = batch["slots"]
    require(type(slots) is list and 1<=len(slots)<=20000,"empty or excessive slots")
    core = {"case","api","arm","phase"}
    for i,entry in enumerate(slots):
        require(type(entry) is dict and core<=set(entry)<=core|{"warmup","calls","cache","block"},"slot fields")
        case = integer(entry["case"],0,len(qs)-1)
        mode,arm,phase = (entry[k] for k in ("api","arm","phase"))
        require(arm not in RESERVED,"reserved treatment")
        require(mode in APIS and arm in ARMS and phase in ("diag","timed"),"unknown mode")
        job = dict(cache="natural",warmup=0,calls=1,block=0)|entry
        integer(job["warmup"],0,2)
        integer(job["calls"],1,10)
        integer(job["block"],0,1000)
        require(job["cache"] in ("warm","cold","natural"),"cache policy")
        key = case, mode, arm
        if phase=="diag":
            require(key not in diag and job["calls"]==1 and job["warmup"]==0,"one diagnostic per cell")
            diag[key] = i
        require(key in diag,"timing must follow same-case/API/arm diagnostic")
        jobs.append(dict(job,slot=i,diagnostic=diag[key],sent=digest(qs[case])))
    return limits,jobs,qs


def request(root,i):
    return root/"requests"/f"{i:04d}.rq"


def folder(root,i):
    return root/"workers"/f"{i:06d}"


def program(plan,job):
    return plan["builds"]["candidate"][job["api"]]


def boot():
    return digest(Path("/proc/sys/kernel/random/boot_id").read_bytes())


def binary(path):
    st = stamp(path)
    require(os.access(path,os.X_OK),"executable")
    h = sha(path)
    require(st==stamp(path),"changed executable")
    return dict(path=str(path),sha=h,stamp=st)


def builds(stock,candidate):
    root = direct(candidate)
    require(stock is None or direct(stock)==root,"one release only")
    programs = {m:binary(root/exe) for m,exe in APIS.items()}
    require(len({tuple(b["stamp"][:2]) for b in programs.values()})==len(APIS),"aliased executables")
    return dict(candidate=programs)


def verify_images(plan):
    stores.verify_manifest(get(HERE/"stock.json"),plan["inventory"])
    require(set(plan["builds"])=={"candidate"} and set(plan["builds"]["candidate"])==set(APIS),
            "different release roster")
    require(set(plan["stores"])==set(stores.LAYOUTS) and len(set(plan["stores"].values()))==2,
            "store alias")
    ids = set()
    for role in stores.LAYOUTS:
        registered = plan["files"][role]
        required = plan["inventory"][role]["bytes"]
        require(set(registered["files"])==set(required),"frozen inventory")
        for name,values in registered["files"].items():
            require(values[2]==required[name] and tuple(values[:2]) not in ids,"aliased file")
            ids.add(tuple(values[:2]))
    for m,info in plan["builds"]["candidate"].items():
        ref = tuple(info["stamp"][:2])
        require(ref not in ids and Path(info["path"]).name==APIS[m],"duplicate runtime identity")
        ids.add(ref)


@lru_cache(maxsize=1)
def _verified(plan_raw,batch_raw,page_raw):
    # Match immutable bytes for every file at each admission. Never reuse
    # these mutable structures as externally supplied hooks or user results.
    plan = parse(plan_raw)
    require(wire(plan)==plan_raw and plan["version"]==V,"unexpected protocol")
    require(type(plan["require_suffix_counters"]) is bool,"unregistered suffix counter policy")
    require(digest(batch_raw)==plan["batch"] and digest(page_raw)==plan["pages"],"input drift")
    batch,pages = parse(batch_raw),parse(page_raw)
    limits,jobs,qs = design(batch,pages)
    require(limits==plan["limits"] and jobs==plan["jobs"],"assignment changed")
    verify_images(plan)
    return plan,batch["cases"],pages,qs


def load(root,pin,*,local=False):
    require(type(pin) is str and re.fullmatch("[a-f0-9]{64}",pin),"plan pin")
    raw = (root/"plan.json").read_bytes()
    require(digest(raw)==pin,"plan digest")
    if not local:
        _verified.cache_clear()
    plan,cases,pages,qs = _verified(raw,(root/"batch.json").read_bytes(),(root/"pages.json").read_bytes())
    kernel(plan["kit"])
    for i,q in enumerate(qs):
        require(request(root,i).read_bytes()==q,"derivative changed")
    if local:
        require(plan["root"]==str(root) and plan["boot"]==boot(),"wrong host or boot")
        require(plan["python"]==sys.version and plan["interpreter_stamp"]==stamp(Path(sys.executable).resolve()),
                "interpreter")
    return plan,cases,pages


def freeze(a):
    kernel(a.kernel_sha)
    strict = getattr(a,"require_suffix_counters",False)
    require(type(strict) is bool,"suffix counter policy")
    root = direct(a.out,fresh=True)
    paths = {"v5":str(direct(a.store)),"seg":str(direct(a.seg))}
    images = stores.manifest(get(HERE/"stock.json"),a.seg_sha,a.seg_bytes,
                             a.dictionary_sha,a.dictionary_bytes,a.triples)
    require(not any(root.is_relative_to(x) for x in (HERE,*paths.values(),direct(a.candidate))),
            "disjoint output")
    raw,reference = direct(a.batch).read_bytes(),direct(a.pages).read_bytes()
    require(digest(raw)==a.batch_sha and digest(reference)==a.pages_sha,"batch/page pins")
    batch,pages = parse(raw),parse(reference)
    limits,jobs,qs = design(batch,pages)
    programs = builds(a.stock,a.candidate)
    start = time.monotonic_ns()
    with snapshot(paths,images,full=True) as metadata:
        root.mkdir()
        (root/"requests").mkdir()
        (root/"workers").mkdir()
        for i,q in enumerate(qs):
            write(request(root,i),q)
        write(root/"batch.json",raw)
        write(root/"pages.json",reference)
        write(root/"ledger.jsonl",b"")
        plan = dict(deployment=a.deployment,root=str(root),version=V,stores=paths,inventory=images,files=metadata,builds=programs,kit=a.kernel_sha,
                    require_suffix_counters=strict,
                    jobs=jobs,limits=limits,batch=a.batch_sha,pages=a.pages_sha,boot=boot(),python=sys.version,
                    interp=sha(Path(sys.executable)),interpreter_stamp=stamp(Path(sys.executable).resolve()),
                    freeze_ns=time.monotonic_ns()-start)
        verify_images(plan)
        return save(root/"plan.json",plan)
