"""Verify a small public six-order receipt. No store, directory mirror or native code."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ORDERS = ("spo", "sop", "pso", "pos", "osp", "ops")
OLD = ("spo", "pso", "pos", "osp")
PREDICATE = ("pso", "pos")
EXTRA = ("sop", "ops")
ANCHORS = "00eb9c403712df38e7b061c012cd86541b866ac1333eb3001cf7b35208b5418e"
CONTROLLER = "5e02c299d5a5d119d2403d80072659324f9c2d19f5bbf9285c8063766179054e"


def need(ok, message):
    if not ok:
        raise ValueError(message)


def small(path):
    need(not path.is_symlink() and path.is_file() and path.stat().st_size<=65536,
         f"expected an ordinary small receipt: {path.name}")
    with path.open("rb") as source:
        data = source.read(65537)
    need(len(data)<=65536, "receipt length")
    return data


def hexdigest(data):
    return sha256(data).hexdigest()


def valid(value):
    return isinstance(value,str) and bool(re.fullmatch("[0-9a-f]{64}", value))


def encoded(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, allow_nan=False)+"\n").encode()


def read_json(path):
    data = small(path)
    item = json.loads(data)
    need(encoded(item)==data, "noncanonical JSON")
    return item


def anchors():
    data = small(HERE/"anchors.json")
    need(hexdigest(data)==ANCHORS, "registered commitments")
    return json.loads(data)


def width(rows):
    """Bytes of the fixed V5 header, block directory and identity footer per order."""
    return 24 + 36*((rows+255)//256) + 32


def check_history(results):
    """Optional independent link to four already published small source files."""
    def read(name, pin):
        data = small(results/name)
        need(hexdigest(data)==pin, name+" changed")
        return data.decode("ascii")
    base = "incidence-billion-01/"
    graph = json.loads(read(base+"feed/graph.json",
        "4caa878aa210b6646ea15f329fc5373fa186128f57670386b5ba360ac2236bca"))
    seg = json.loads(read(base+"pins.json",
        "0adc33d67cc4dd6a7e860e064513cf41a2a92078f41349557b0245bb23ddb2f5"))["whole"]
    storage = read(base+"expected/storage.csv",
        "341c5a4b332a6f7959a3bd624ad0d9de8213133300d8380bd00b2eb1bdb19983")
    streams = read("incidence-six-01/data/streams.csv",
        "4e644ce2cf4f34ba87ed9e923ae0c52d714b48d4f56c88068463b061d46068dd")
    ref = anchors()["whole"]
    n = ref["rows"]
    need(graph["name"]=="derived-55-v1" and seg["rows"]==graph["triples"]==n and
         graph["files"]==ref["files"], "historical graph")
    need(ref["source"]=={"dictionary.unified":graph["files"]["dictionary.unified"],
                        "graph.seg":{"size":seg["bytes"],"sha256":seg["image"]}}, "historical image")
    records = list(csv.DictReader(streams.splitlines()))
    need(len(records)==6 and {r["order"].lower():r["sha256"] for r in records}==ref["raw"],
         "historical streams")
    for r in records:
        source = {"SOP":"SPO","OPS":"OSP"}.get(r["order"],r["order"])
        need((r["source_order"],r["source_sha256"])==(source,ref["raw"][source.lower()]) and
             int(r["rows"])==n and int(r["checked_bytes"])==24*n, "historical stream shape")
    need(seg["streams"]=={k.upper():ref["raw"][k] for k in PREDICATE}, "predicate-first commitments")
    rows = {r["layout"]:r for r in csv.DictReader(storage.splitlines()) if r["scope"]=="whole"}
    need(int(rows["segmented"]["bytes"])==seg["bytes"], "historical SEG length")
    for name,keys in (("two-predicate-first",PREDICATE),("four-index",OLD)):
        need(int(rows[name]["bytes"])==sum(ref["files"][k]["size"] for k in keys),
             "historical V5 aggregate")
    sides = rows["segmented"]
    need(sum(int(sides[k+"_bytes"]) for k in ("subject","object","directory_footer","frame_headers"))
         ==seg["bytes"], "double-counted SEG component")
    need((int(sides["memberships"]),int(sides["navigation_bytes"]))==(1623254545,3394426056),
         "SEG membership margin")

def audit(proof, pin):
    need(set(proof)=={"registration","summary","seal","footers"}, "release fields")
    seal, reg, result, ids = (proof[k] for k in ("seal","registration","summary","footers"))
    need(valid(pin) and hexdigest(encoded(seal))==pin, "external seal")
    scope = reg["plan"]
    need(scope in ("tiny","all") and valid(reg["worker"]) and reg["platform"] in ("linux","darwin")
         and valid(reg["dictionary_identity"]), "profile or build")
    tiny = scope=="tiny"
    ref = anchors()["tiny" if tiny else "whole"]
    n, graph = ref["rows"], ref["source"]["graph.seg"]["size"]
    dictionary = ref["source"]["dictionary.unified"]
    need(reg==dict(plan=scope,platform=reg["platform"],worker=reg["worker"],tool=CONTROLLER,
         source=ref["source"],anchors=ANCHORS,dictionary_identity=reg["dictionary_identity"]),
         "registration drift")
    need(set(ids)==set(result["orders"])==set(ORDERS), "six physical orders")
    names = {"registration.json","summary.json","MANIFEST"}
    names.update(f"{k}.{suffix}" for k in ORDERS for suffix in ("json","meta","stdout","stderr","usage"))
    if tiny:
        names.update((*ORDERS,"dictionary.unified","verify.stdout","verify.stderr","verify.usage"))
    need(set(seal)==names and all(valid(s) for s in seal.values()), "receipt inventory")
    for key, data in (("registration.json",reg),("summary.json",result)):
        need(hexdigest(encoded(data))==seal[key], key)
    size = {}
    for k in ORDERS:
        item = result["orders"][k]
        need(set(item)=={"source","size","sha256"} and item["source"]=="native-persisted-readback"
             and valid(item["sha256"]) and type(item["size"]) is int and valid(ids[k]), "order receipt")
        size[k] = item["size"]
        need(width(n)+(n+255)//256<=size[k]<=13<<30, "at least one payload byte per block")
        if k in OLD:
            need(dict(size=size[k],sha256=item["sha256"])==ref["files"][k], "historical file "+k)
        stream = ref["raw"][k]
        # Reconstitute exact input and native readback lines from independent stream pins.
        line = f"{k}\t{n}\t{size[k]}\t{stream}\t{stream}\t{ids[k]}\n"
        need(hexdigest(line.encode())==seal[k+".stdout"] and seal[k+".stderr"]==hexdigest(b""),
             "native commitment "+k)
    def manifest(head, orders):
        names = [reg["dictionary_identity"],*(ids[k] for k in orders)]
        return head+bytes.fromhex("".join(names))
    old = manifest(b"RDFSNAP6\x1d\x00",OLD)
    six = manifest(b"RDFSNAP4",ORDERS)
    need(dict(size=len(old),sha256=hexdigest(old))==ref["files"]["MANIFEST"], "four-order manifest")
    need(len(six)==232 and hexdigest(six)==seal["MANIFEST"], "six-order manifest")
    if tiny:
        scans = "".join(k+"\t"+ref["raw"][k]+"\n" for k in ORDERS)
        need(hexdigest(scans.encode())==seal["verify.stdout"] and seal["verify.stderr"]==hexdigest(b"")
             and all(result["orders"][k]["sha256"]==seal[k] for k in ORDERS)
             and dictionary["sha256"]==seal["dictionary.unified"], "retained fixture")
    total = sum(size.values())
    extra = sum(size[k] for k in EXTRA)
    expected = dict(rows=n,scope=scope,orders=result["orders"],physical_orders_in_this_run=6,
        simultaneous_snapshot=tiny,four_index_bytes=total-extra,extra_sop_ops=extra,
        six_index_extent_sum=total,six_index_bytes_per_triple=total/n,
        seg_bytes=graph,seg_bytes_per_triple=graph/n,saved_numeric_bytes=total-graph,
        retained_directory_mirror_bytes=6*width(n),dictionary_bytes=dictionary["size"],
        six_manifest=dict(size=len(six),sha256=hexdigest(six)))
    need(encoded(result)==encoded(expected), "matched arithmetic or scope")
    return ref, size

def report(proof, pin):
    ref, size = audit(proof,pin)
    tiny = proof["registration"]["plan"]=="tiny"
    n = ref["rows"]
    d = ref["source"]["dictionary.unified"]["size"]
    g = ref["source"]["graph.seg"]["size"]
    m = width(n)
    two, four, six = (sum(size[k] for k in keys) for keys in (PREDICATE,OLD,ORDERS))
    label = "Synthetic control" if tiny else "WDBench derived-55-v1"
    scope = ("The six-file fixture was retained, reopened and scanned." if tiny else
             "The six files were written and read back one at a time. Their sum is a serial extent total.")
    text = [f"# {label} storage accounting","",scope,"",
        f"One logical order has {n:,} triples ({24*n:,} raw ID bytes). "
        f"Six traversals emit {6*n:,} records ({144*n:,} bytes) in either layout. "
        "These are logical stream volumes, independent of compression and disk traffic.","",
        "| V5 order | File bytes | Included metadata | Block payload | Bytes/triple | Earlier file match |",
        "|---|---:|---:|---:|---:|---|"]
    for k in ORDERS:
        label = "Length and SHA-256" if k in OLD else "New extent"
        text.append(f"| {k.upper()} | {size[k]:,} | {m:,} | {size[k]-m:,} | {size[k]/n:.6f} | {label} |")
    text += ["","| Layout | Numeric bytes | Bytes/triple | Numeric ÷ SEG | SEG saves | With dictionary once | Bytes/triple with dictionary |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for name,x in (("SEG",g),("V5 PSO and POS",two),("V5 four orders",four),("V5 six orders",six)):
        text.append(f"| {name} | {x:,} | {x/n:.6f} | {x/g:.6f}× | {100*(x-g)/x:.3f}% | {x+d:,} | {(x+d)/n:.6f} |")
    text += ["",
        f"The {six-g:,}-byte numeric difference splits into {two-g:,} bytes between the predicate-first "
        f"pair and SEG, {four-two:,} for SPO and OSP, and {six-four:,} for SOP and OPS. "
        f"The last pair increases the four-index extent by {100*(six-four)/four:.3f}%. "
        +("Here SEG is larger than the two predicate-first files." if two<g else
          f"Storing the four orders beyond PSO and POS accounts for {100*(six-two)/(six-g):.3f}% "
          "of the six-file gap."),"",
        f"The six compressed files total {six/(24*n):.6f}× one uncompressed order. "
        f"Each has {(n+255)//256:,} blocks. V5 headers, directories and footers account for {6*m:,} bytes across six files. "
        f"Even excluding every such byte on V5 alone, the payload minus complete SEG is {six-6*m-g:,} bytes. "
        "This subtraction diagnoses the source of the difference. The remaining payload alone cannot serve as an index.","",
        f"Adding the {d:,}-byte dictionary once to each side gives a six-order reduction of "
        f"{100*(six-g)/(six+d):.3f}%. Wrappers are separate. Including the 170-byte four-order manifest "
        f"or 232-byte six-order manifest yields {four+d+170:,} and {six+d+232:,} bytes respectively. "
        "The six-order total with wrapper is arithmetic on verified lengths.","",
        "The native input and readback receipts agree with all six registered stream digests. "
        "The four historical file digests and four-order manifest digest also agree. "
        "These are checks of commitments. Rechecking compressed payloads requires reconstruction.","",
        f"Acquisition seal `{pin}`","",f"Worker SHA-256 `{proof['registration']['worker']}`",""]
    return "\n".join(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proof",type=Path)
    parser.add_argument("seal")
    parser.add_argument("--profile",choices=("tiny","all"))
    parser.add_argument("--history",type=Path,help="root of an existing bench/results directory")
    args = parser.parse_args()
    if args.history:
        check_history(args.history)
    proof = read_json(args.proof)
    if args.profile:
        need(proof["registration"]["plan"]==args.profile, "wrong profile")
    print(report(proof,args.seal),end="")


if __name__=="__main__":
    main()
