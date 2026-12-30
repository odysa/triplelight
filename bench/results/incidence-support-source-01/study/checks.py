"""Deterministic protocol and negative controls. No worker or large inputs."""
from copy import deepcopy
import hashlib
from io import BytesIO
from struct import pack

import wire as w
from wire import need


def reject(fn,*args):
    try:
        fn(*args)
    except ValueError:
        return
    raise ValueError("negative protocol test passed")


def priced(side,plan,keys,pairs,bits):
    pages = int(bool(keys))
    keycost = 9 if keys==2 else 0
    table = 32+(16384 if plan=="book" else 0)
    total = 128+(8+16*pages)+keycost+(bits+7)//8+table
    return f"size {side} {plan} {keys} {pairs} {pages} {8+16*pages} {keycost} 0 {bits} {(-bits)%8} {table} {total}"


def convert(lines):
    return ("\n".join(lines).replace(" ","\t")+"\n").encode()


def synthetic():
    # Literal graph (0,3,0), (0,3,2**64-1), (0,5,0).
    top = (1<<64)-1
    rows = [(0,3,2,1),(0,5,1,1),(top,3,0,1)]
    raw = {"s":b"".join(pack("<QQ",x,p) for x,p,d,v in rows if d),
           "o":b"".join(pack("<QQ",x,p) for x,p,d,v in rows if v),
           "dual":b"".join(pack("<QQII",*row) for row in rows)}
    facts,roles = w.tiny_truth(raw)
    plans = {"s":[5,5,8,8,13,9,14,0],"o":[7,7,13,13,15,15,14,0]}
    side = {"s":["fan s 2 1 3","tag s 0 1 0 0 0","reuse s 0 0 0 1"],
            "o":["fan o 1 1 1","fan o 2 1 2","tag o 0 1 0 0 0",f"tag o 15 1 {top} {top} 0",
                 "reuse o 0 0 0 3"]}
    for tag in ("s","o"):
        for name,price in zip(w.PLANS,plans[tag],strict=True):
            k,n = roles[tag][2:4] if price else (0,0)
            side[tag].append(priced(tag,name,k,n,price))
    records,stderr = {},{}
    for mode in w.MODES:
        active = w.ROLES[mode]
        common = [" ".join(map(str,("role",s,*roles[s]))) for s in active]
        n = len(raw[mode])
        common.append(f"wire {mode} {n//w.WIDTH[mode]} {n}")
        oracle = [f"heap 2 2 1024 {3*('s' in active)} {3*('o' in active)} {3*('o' in active)}"]
        candidate = [row for s in active for row in side[s]]
        if mode=="dual":
            candidate += ["cross 1 2 1",priced("dual","separate",2,3,25),priced("dual","edit",2,3,19)]
        for arm,extra in (("seg",oracle),("coarse",candidate)):
            data = convert(common+extra)
            stderr[arm,mode] = data
            records[arm,mode] = w.parse(arm,mode,data,w.fingerprint(raw[mode]),facts)
    w.tiny_counts(records,raw)
    need(w.reconcile(records,facts)["intersection"]==2,"support overlap")
    return records,stderr,facts,raw


def check():
    records,stderr,facts,raw = synthetic()
    arm = "coarse","dual"
    body = stderr[arm]
    mutations = [body[:-1],body+b"0\n",body.replace(b"\n",b"\r\n")]
    for source,target in (("role s 2","role s 02"),("role o 2","role s 2"),("wire dual 3","wire dual 4"),
                          ("fan s 2 1 3","fan s 1 1 3"),("tag s 0","tag s 1"),
                          ("reuse s 0","reuse s 1"),("size o tile","size o book"),
                          ("cross 1 2 1","cross 1 1 1"),("cross 1 2 1","cross 0 2 0"),
                          ("size dual edit 2 3","size dual edit 2 2")):
        source = source.replace(" ","\t").encode()
        need(source in body,"unused mutation")
        mutations.append(body.replace(source,target.replace(" ","\t").encode(),1))
    for data in mutations:
        reject(w.parse,*arm,data,w.fingerprint(raw["dual"]),facts)
    reject(w.parse,"seg","o",stderr["seg","o"].replace(b"1024",b"0"),w.fingerprint(raw["o"]),facts)
    reject(w.parse,*arm,body,w.fingerprint(raw["dual"][:-1]),facts)
    broken = deepcopy(records)
    broken[arm]["stream"]=w.fingerprint(raw["dual"][::-1])
    reject(w.reconcile,broken,facts)
    reject(w.tiny_truth,dict(raw,o=raw["o"][16:]))
    reject(w.Commit().consume,BytesIO(raw["o"]),31)
    previous = w.INTERVAL
    try:
        w.INTERVAL = 24
        digest = w.fingerprint(raw["dual"])
        w.commitment(digest,72)
        need(digest["prefixes"]==[hashlib.sha256(raw["dual"][:i]).hexdigest() for i in (24,48,72)],
             "incremental prefixes")
        digest["prefixes"].pop()
        reject(w.commitment,digest,72)
    finally:
        w.INTERVAL = previous
    return dict(synthetic=True, native=False, matched=len(records), rejections=len(mutations)+6)
