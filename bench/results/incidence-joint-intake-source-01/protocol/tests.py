"""Synthetic unit checks. No native launch, input cohort or large buffers."""
import io
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit
import measure
import meter
import payload
import spec as s
import worker
from strict import check, inspect, sha, stamp


def refuse(call):
    try:
        call()
    except (ValueError, OSError):
        return
    raise ValueError("accepted malformed synthetic input")


def joints():
    body = payload.HEAD.pack(b"TLJDM001",2)
    body += payload.CELL.pack(0,4,4)
    body += b"".join(payload.CELL.pack(d,e,1) for d in (1,2) for e in (1,2))
    body += payload.CELL.pack(1,2,5)+payload.CELL.pack(2,1,2)+payload.CELL.pack(3,1,3)
    raw = (payload.HEADER.replace(" ","\t")+"\n"
           "0\t4\t3\t2\t2\t4\t1\t2\t2\t8\t16\t100\n"
           "1\t5\t5\t2\t1\t2\t3\t5\t0\t8\t8\t128\n").encode()
    rows = list(payload.stats_rows(raw))
    for r in rows:
        payload.geometry(r,dict(i=r["frame"],n=r["edges"],g=r["objects"]))
    check(payload.census(io.BytesIO(body),iter(rows),2)==sha(body),"joint digest")
    for bad in (body[:-1],body+b"x",b"Z"+body[1:]):
        refuse(lambda:payload.census(io.BytesIO(bad),iter(rows),2))
    for k,v in (("pivot",2),("cells",3),("skipped",3),("col_classes",3)):
        refuse(lambda:payload.census(io.BytesIO(body),iter([rows[0]|{k:v},rows[1]]),2))
    refuse(lambda:payload.census(io.BytesIO(body),iter([rows[0],rows[1]|dict(skipped=3)]),2))
    for k,v in (("bitmap",9),("counters",8),("workspace",payload.WORKSPACE+1),("visits",1)):
        refuse(lambda:payload.geometry(rows[0]|{k:v},dict(i=0,n=4,g=3)))
    for bad in (raw[:-1],raw.replace(b"\n0\t",b"\n00\t"),raw.replace(b"frame",b"rank")):
        refuse(lambda:list(payload.stats_rows(bad)))


def trace(arm):
    stats = 80 if arm=="B" else 0
    start = {k:0 for k in meter.COLUMNS}
    start.update(elapsed_ns=10, free_B=s.MINIMUM, producer_rss_B=1024,writer_rss_B=2048,
                 importer_rss_B=1024,rss_sum_B=4096,staged_logical_B=100,logical_B=100)
    last = {k:0 for k in start}
    last.update(elapsed_ns=40,free_B=2*s.OUTER)
    for name,size in measure.limit(arm,stats).items():
        last[name+"_logical_B"] = size
        last["logical_B"] += size
        alloc = 512*((size+511)//512)
        last[name+"_allocated_B"] = alloc
        last["allocated_B"] += alloc

    def replay(a,b,duration=50):
        data = meter.HEADER+"".join("\t".join(str(r[k]) for k in meter.COLUMNS)+"\n" for r in (a,b))
        return measure.trace(data.encode(),arm,stats,duration)
    for row in (start,last):
        meter.thresholds(row,arm)
    check(replay(start,last)["whole_role_samples"]==1,"coverage")
    refuse(lambda:replay(start,last,s.MAX_GAP+80))
    for extra in (dict(rss_sum_B=s.MEMORY),dict(free_B=s.FLOOR-1),
                  dict(codes_allocated_B=512,allocated_B=512),dict(logical_B=s.capacity(arm)+1)):
        refuse(lambda:replay(start|extra,last))
        refuse(lambda:meter.thresholds(start|extra,arm))
    refuse(lambda:replay(start|dict(importer_rss_B=0,rss_sum_B=3072),last))
    refuse(lambda:replay(start,last|dict(image_logical_B=1)))
    if arm=="B":
        refuse(lambda:replay(start,last|dict(joint_logical_B=0)))


def files(temp):
    cell = Path(temp)
    work = cell/"work"
    work.mkdir()
    (work/"map").mkdir()
    identities = {}
    for name in s.expected("B")|{s.STATS:None}:
        path = work/name
        path.write_bytes(name.encode())
        identities[name] = inspect(path,128,sha(name.encode()))
        payload.hash_again(path,identities[name],sha(name.encode()))
    proof = dict(files=identities,directories=payload.layout(work,"B"))
    tempname = work/".rect-123-1.tmp"
    os.link(work/s.CELLS,tempname)
    totals = meter.disk(work)
    check(totals["joint_logical_B"]==len(s.CELLS) and not totals["staged_logical_B"],"dedup")
    refuse(lambda:payload.reclaim(work,"B",proof))
    tempname.unlink()
    if stamp((work/s.CELLS).lstat())!=identities[s.CELLS]:
        refuse(lambda:payload.reclaim(work,"B",proof))
    identities[s.CELLS]=stamp((work/s.CELLS).lstat())
    extra = work/"unregistered"
    extra.write_bytes(b"preserve")
    refuse(lambda:payload.reclaim(work,"B",proof))
    check(extra.read_bytes()==b"preserve","removed extra")
    extra.unlink()
    payload.reclaim(work,"B",proof)
    check(not work.exists(),"reclaim")
    (cell/"disk.tsv").write_bytes(f"elapsed_ns\tfree_B\n20\t{s.OUTER+1}\n60\t{s.OUTER}\n".encode())
    check(audit.watchdog(cell,40)["min_free_B"]==s.OUTER,"outer limit")
    refuse(lambda:audit.watchdog(cell,80))


def main():
    check(measure.COLUMNS==meter.COLUMNS,"sampler schema")
    paths = dict(source="fixture",bin="bin",fused="variant")
    a,b = (worker.chain(paths,arm) for arm in "AB")
    check(a[0]==b[0] and a[1][1][1:]==b[1][1][1:] and a[1][1][0]!=b[1][1][0],"treatment")
    joints()
    trace("A")
    trace("B")
    with tempfile.TemporaryDirectory() as temp:
        files(Path(temp).resolve())
    print("joint census, resource, observer, retention and isolation checks passed")


if __name__=="__main__":
    main()
