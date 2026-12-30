"""Independent metadata validation where file and pipe domains meet."""
import json

import identity as i
from measure import number
from strict import check, parse, pin, sha

DICT_LOG = (b"derived WDBench 13741626: 1 language tag and 54 IRI substitutions\n"
            b"dictionary sorted runs: 2393006085 bytes, 11 name, 20 literal\n")
NUMERIC = dict(format="hdt-pso-v1",variant="derived-55-v1",order="PSO",scope="full",
               hdt_sha256=i.HDT,codes_sha256=i.CODES,triples_offset=6894095612,pso_sha256=i.PSO,
               rows=i.ROWS,bytes=24*i.ROWS,predicates=i.FRAMES,source_rows=i.ROWS,
               source_groups=825288511,canonical_predicates=i.FRAMES,terms=364803889,
               prefix_bits=9,memory_mib=6144,census_passes=1,scatter_passes=3,
               slab_rows=434418308,charged_bytes=5038014180,scratch_disk_bytes=0)
TIMES = "hdt_check_ns codes_ns census_ns scatter_ns sort_ns emit_ns wall_ns".split()
WRITER = dict(rows=i.ROWS,bytes=i.BYTES,frames=i.FRAMES,slots=0)


def stream(raw,mode,deadline):
    if mode=="pipe":
        check(raw.startswith(DICT_LOG),"importer receipt")
        raw = raw[len(DICT_LOG):]
    lines = raw.split(b"\n")
    check(len(lines)==7 and lines[1:5]==[b"825288511 predicate groups, 1253567798 triples"]*4
          and not lines[-1],"scan census")
    meta = parse(lines[0])
    pre = meta["preflight_ns"]
    check(number(pre) and pre>0 and lines[0]==json.dumps(dict(dictionary_sha256=i.DICT,
          preflight_ns=pre,receipt_sha256=i.RECEIPT),sort_keys=True).encode(),"handoff attestation")
    report = parse(lines[5])
    timings = {k:report[k] for k in TIMES}
    check(lines[5]==json.dumps(NUMERIC|timings,separators=(",",":")).encode(),"feed schema")
    wall = timings["wall_ns"]
    check(all(number(t) and t>0 for t in timings.values())
          and sum(timings.values())<=2*wall,"producer subclocks")
    # Pipe preflight is inside codes_ns. Stored preflight ends before execv.
    check((wall+pre<=deadline if mode=="file" else pre<=timings["codes_ns"]<=wall<=deadline),
          "producer clock attribution")
    return timings|dict(preflight_ns=pre)


def programs(raw,digest):
    check(sha(raw)==pin(digest) and raw.endswith(b"\n"),"programs receipt")
    names = {}
    for entry in raw.decode("ascii").splitlines():
        value,name = entry.split("  ")
        name = name.removeprefix("./")
        check(name not in names,"duplicate program")
        names[name] = pin(value)
    check(names==i.FEED|{"coarse":names["coarse"]},"producer identity")
    return names


def ledger(raw):
    check(len(raw)==647912 and sha(raw)==i.LEDGER,"writer prediction")
    rows = list(i.table(raw,i.DIRECT,False))
    check(i.projection(rows)==dict(rows=i.ROWS,frames=i.FRAMES,bytes=i.BYTES,shared=i.LAYOUT)
          and max(r["charged"] for r in rows)==i.CHARGE,"layout projection")
