"""Recompute model charge algebra without the acquisition encoder."""
from bounds import overlap, removals
from metadata import COLUMNS, ROLES, VARIANTS, need


def ceil(n,q):
    return (n+q-1)//q


def gamma(n):
    need(n>0,"positive gamma")
    return 2*n.bit_length()-1


def ledger(row,p,slots=0):
    need(set(row)==set(COLUMNS) and all(type(n) is int and n>=0 for n in row.values()),"schema")
    keys,bits,pad = row["keys"],row["payload_bits"],row["padding_bits"]
    pages = ceil(keys,64)
    need(keys <= row["pairs"] and pages == row["pages"] and row["dir_bytes"] == 16*pages+8,
         "64-row directory")
    need(bits >= keys and (bits+pad)%8 == 0 and pad <= 7*pages, "page padding")
    need(pages-int(keys%64 == 1) <= row["key_bytes"] <= pages*(1+8*63), "key encoding")
    need(5*(keys//64) <= row["micro_bytes"] <= pages*(1+4*7), "micro directories")
    extra = row["table_bytes"]-16*p
    if slots:
        width = (p-1).bit_length()
        lo,hi = (ceil(gamma(k)+k*width,8) for k in (2,16))
        need(slots*lo <= extra-16384 <= slots*hi,"book overhead")
    else:
        need(extra == 0, "copied predicate roster")
    total = (128+row["dir_bytes"]+row["key_bytes"]+row["micro_bytes"]+(bits+pad)//8+
             row["table_bytes"])
    need(total == row["total_bytes"],"standalone file charge")


def marginal(role,d):
    a = d["roles"][role]
    profile = d["profiles"][role]
    need(set(a) == set(ROLES) and set(profile) == {"fan","reuse","size","tags"}, "role layout")
    p,keys,pairs = a["predicates"],a["keys"],a["pairs"]
    fan = profile["fan"]
    levels = [k for k,n,m in fan]
    need(levels == sorted(set(levels)) and levels[0] == 1 and levels[-1] == a["max_fanout"] <= p,
         "fanout support")
    need(all(0 < k*n <= m for k,n,m in fan) and
         sum(n for k,n,m in fan) == keys and sum(k*n for k,n,m in fan) == pairs
         and sum(m for k,n,m in fan) == a["triples"] and
         sum(m for k,n,m in fan if k>1) == a["shared_triples"], "fanout mass")
    tags = profile["tags"]
    codes = [t for t,n,h in tags]
    need(codes == sorted(set(codes)) and sum(n for t,n,h in tags) == keys and
         all(0 <= t < 16 and n > 0 and 0 <= h <= 2**60-n for t,n,h in tags), "tag population")
    reuse = profile["reuse"]
    need(set(reuse) == {"adjacent","hits","occupied","units"} and
         0 <= reuse["adjacent"] < keys and 0 < reuse["occupied"] <= 4096 and
         0 <= reuse["hits"] <= sum(n for k,n,m in fan if 2<=k<=16)-reuse["occupied"],
         "bounded dictionary")
    u = reuse["units"]
    need(0 <= u <= pairs and 2*pairs-u <= a["triples"], "nonunit incidence mass")
    models = profile["size"]
    need(set(models)==set(VARIANTS),"single role pricing")
    for name, row in models.items():
        ledger(row,p,reuse["occupied"] if name=="book" else 0)
        if name != "drop8":
            need((row["keys"],row["pairs"]) == (keys,pairs) and
                 row["key_bytes"] == models["fixed"]["key_bytes"], "same key positions")
    bits = {k:v["payload_bits"] for k,v in models.items()}
    exact = sum(n*(gamma(k)+k*(p-1).bit_length()) for k,n,m in fan)
    need(bits["fixed"] == exact,"fixed ordinals and length codes")
    need(bits["adaptive"] <= min(bits["fixed"],bits["gap"])+3*keys, "selector overhead")
    need(bits["adaptive"] - bits["book"] >= reuse["hits"]+reuse["occupied"],"admitted book rows")
    need(bits["degree"] >= bits["adaptive"]+keys, "degree flags")
    base = bits["degree" if role=="s" else "adaptive"]
    offsets = bits["locator"]-bits["adaptive"]
    tiled = bits["tile"]-base
    need(ceil(offsets,64) <= tiled <= offsets <= 32*pairs,"offset sharing")
    thin = models["drop8"]
    removed,vanished = pairs-thin["pairs"], keys-thin["keys"]
    caps = removals(d,8)[role]
    need(8 <= removed <= caps["removed_cap"] and 0 <= vanished <= caps["keys_may_vanish"]
         and removed >= vanished and removed <= 8*keys, "omission budget")


def verify(d):
    need(set(d["profiles"])=={"s","o","joint"} and set(d["roles"])=={"s","o"}, "profile set")
    roles, prof = d["roles"],d["profiles"]
    for r in roles:
        marginal(r,d)
    s,o = roles["s"],roles["o"]
    need(s["predicates"]==o["predicates"] and s["triples"]==o["triples"],"shared graph")
    joint = prof["joint"]
    cross = joint["cross"]
    common = cross["both_keys"]
    keys = s["keys"]+o["keys"]-common
    pairs = s["pairs"]+o["pairs"]-cross["both_pairs"]
    if d["registration"]["stage"] == "real":
        need(keys == 364795285, "distinct endpoint census")
    need(max(s["pairs"]+keys-s["keys"], o["pairs"]+keys-o["keys"]) <= pairs
         <= s["pairs"]+o["pairs"], "shared key bound")
    for row in joint["size"].values():
        ledger(row,s["predicates"])
        need((row["keys"],row["pairs"]) == (keys,pairs),"dual population")
    both,edit = joint["size"]["separate"],joint["size"]["edit"]
    need(both["key_bytes"] == edit["key_bytes"], "joint key cost")
    explicit = sum(prof[r]["size"]["adaptive"]["payload_bits"] for r in roles)
    need(both["payload_bits"] == explicit + 2*keys,"two-bit role flags")
    need(all(edit[k]<=both[k] for k in ("payload_bits","micro_bytes","total_bytes")),
         "row-local differential minimum")
    return overlap(d)
