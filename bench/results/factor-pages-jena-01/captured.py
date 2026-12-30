"""Recover and authenticate deduplicated result bodies from closed worker ledgers."""
from base64 import b64decode, b64encode
import json
import zlib

import ledger
from proof import compact, digest, need, prepare, unique, validate


def payload(pin, encoded):
    raw = b64decode(encoded, validate=True)
    need(len(raw)<=66000 and b64encode(raw).decode()==encoded, "body encoding")
    decoder = zlib.decompressobj()
    try:
        body = decoder.decompress(raw,65537)
    except zlib.error as e:
        raise ValueError("body stream") from e
    need(decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail and
         len(body)<=65536 and digest(body)==pin, "body integrity")
    return body


def check(text, commitments):
    """Match every actual successful body to the strict ARQ input, byte for byte."""
    pages, files, _ = prepare()
    seen = {}
    for line in text.splitlines():
        pin,encoded = line.split("\t")
        need(pin not in seen,"duplicate body")
        seen[pin] = payload(pin,encoded)
    used = set()
    for row in commitments.splitlines():
        case,code,n,size,pin,ordered,bag = row.split("\t")
        need(pin in seen,"missing body")
        body = seen[pin]
        used.add(pin)
        sides = {"L":[0],"R":[1],"E":[0,1]}[code]
        for side in sides:
            rows = pages[int(case)]["pages"][side]["rows"]
            validate(body,rows)
            need(body==files[f"{case}-{side}.srj"],"different ARQ document")
            need([str(len(rows)),str(len(body)),digest(compact(rows)),digest(compact(sorted(rows)))]==
                 [n,size,ordered,bag],"response statistics")
    need(used==seen.keys(),"unreferenced body")
    return seen


def unpack(path,pin):
    data = path.read_bytes()
    need(not path.is_symlink() and digest(data)==pin,"worker receipt")
    return json.loads(data,object_pairs_hook=unique)


def collect(base,packet):
    """Check the original commitment chain, all request payloads and body frames."""
    root = base/"round"
    pins = packet["receipts"]
    close = unpack(root/"final.json",pins["final_sha"])
    wire = (root/"ledger.jsonl").read_bytes()
    previous = pins["plan_sha"]
    need(close["ledger"]==digest(wire) and close["plan"]==previous,"worker chain root")
    issued = {}
    for entry,worker in zip(wire.splitlines(keepends=True),packet["workers"],strict=True):
        item = json.loads(entry,object_pairs_hook=unique)
        job = worker["job"]
        need(entry==compact(item) and item["previous"]==previous and item["slot"]==job["slot"] and
             item["ok"] is worker["ok"],"worker chain")
        previous = digest(entry)
        folder = root/"workers"/f"{job['slot']:06}"
        review = unpack(folder/"review.json",item["review"])
        need(review["job"]==job and review["ok"] is item["ok"],"verdict")
        details = worker["details"]
        for raw,d in zip(review["details"],details,strict=True):
            for field in ("index","body","status","valid","rows","bytes","columns","order","bag"):
                need(compact(raw.get(field))==compact(d.get(field)),"review "+field)
        path = folder/"worker.json"
        if item["receipt"] is None:
            need(not path.exists() and worker["reason"]=="blocked" and
                 all(d["status"]=="unissued" for d in details),"missing worker")
            continue
        record = unpack(path,item["receipt"])
        api = job["api"]
        need(record["slot"]==job["slot"] and record["starts"]==1,"worker identity")
        pool = record["zlib_bodies"]
        need(set(pool)=={c["body_sha"] for c in record["calls"]},"local body coverage")
        bodies = {pin:payload(pin,value) for pin,value in pool.items()}
        query = ledger.query(packet["cases"][job["case"]])
        need(job["sent"]==digest(query),"wrong request")
        for c,d in zip(record["calls"],details,strict=True):
            chunks = [b64decode(text,validate=True) for text in c["request"]]
            if api=="http":
                need(len(chunks)==2 and chunks[0].startswith(b"POST /sparql HTTP/1.1\r\n") and
                     chunks[1]==query,"HTTP query")
            else:
                need(chunks==[query+b"\n"],"native query")
            pin = c["body_sha"]
            need(pin==d["body"] and c["result"]["status"]==d["status"],"frame status")
            if d["status"]=="ok":
                need(d["valid"] is True and len(bodies[pin])==d["bytes"],"matched body")
                if api!="http":
                    field = "id_rows" if api=="ids" else "owned_rows"
                    need(c["result"][field]==d["rows"],"native result size")
                if pin in issued:
                    need(payload(pin,issued[pin])==bodies[pin],"nonidentical reused body")
                else:
                    issued[pin] = pool[pin]
    return "".join(f"{p}\t{issued[p]}\n" for p in sorted(issued))


def tests(text,claims,reject):
    line,tail = text.split("\n",1)
    pin,encoded = line.split("\t")
    raw = b64decode(encoded,validate=True)
    reject(payload,"0"*64,encoded)
    reject(payload,pin,b64encode(raw[:-1]).decode())
    reject(payload,pin,b64encode(raw+raw).decode())
    reject(check,tail,claims)
    reject(check,text+line+"\n",claims)
    return 5
