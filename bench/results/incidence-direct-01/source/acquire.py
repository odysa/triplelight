"""One offline HDT construction and full-stream check on macOS."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import time

R, kit, source=map(Path,sys.argv[1:4])
sys.path.insert(0,str(kit))
import contract as c
from contract import need

clock=time.monotonic_ns
here=R/"work"
log=R/"record"
bindir=R/"bin"
m=here/"map"
hdstat=source.stat()
py=sys.executable
before=clock()
records={}
def save(name,data):
    with (log/name).open("xb") as out:
        out.write(c.encode(data))
        out.flush()
        os.fsync(out.fileno())

def fingerprint(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def outfile(name):
    return (log/name).read_bytes()

def inventory():
    # Count device/inode pairs once. The writer uses hard-link publication.
    size=on_disk=0
    seen=set()
    for p in here.rglob("*"):
        try:
            s=p.stat()
        except FileNotFoundError:
            continue
        if p.is_symlink():
            raise RuntimeError("unexpected symlink")
        if not p.is_file() or (s.st_dev,s.st_ino) in seen:
            continue
        seen.add((s.st_dev,s.st_ino))
        size+=s.st_size
        on_disk+=512*s.st_blocks
    return (size,on_disk)

def footprint(ids):
    if not ids:
        return 0
    ps=sp.run(["/bin/ps","-p",",".join(map(str,ids)),"-o","rss="],
              capture_output=True,check=False)
    need(ps.returncode in (0,1),"RSS sampler")
    return sum(map(int,ps.stdout.split()))*1024

def flushdir(dirname):
    fd=os.open(dirname,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)

def run(label,chain):
    env=dict(PATH="/usr/bin:/bin:/usr/sbin:/sbin",TMPDIR=str(here),RAYON_NUM_THREADS="1",LC_ALL="C")
    start=clock()
    keep=start
    procs={}
    usage={}
    peaks=[0,0,0]
    samples=0
    minfree=shutil.disk_usage(here).free
    print(label,"start",time.strftime("%H:%M:%S",time.gmtime()),flush=True)
    try:
        prev=sp.DEVNULL
        for j,(tag,cmd) in enumerate(chain):
            last=j+1==len(chain)
            out=(log/(tag+".stdout")).open("xb") if last else sp.PIPE
            with (log/(tag+".stderr")).open("xb") as err:
                p=sp.Popen(cmd,stdin=prev,stdout=out,stderr=err,cwd=here,env=env)
            if last:
                out.close()
            if prev!=sp.DEVNULL:
                prev.close()
            procs[p.pid]=(tag,p)
            prev=p.stdout
        with (log/(label+".tsv")).open("x") as trace:
            trace.write("elapsed_ns\trss_sum_B\tlogical_B\tallocated_B\tfree_B\n")
            while procs:
                now=clock()
                for pid,(tag,p) in list(procs.items()):
                    gone,status,ru=os.wait4(pid,os.WNOHANG)
                    if gone:
                        p.returncode=os.waitstatus_to_exitcode(status)
                        del procs[pid]
                        usage[tag]=dict(exit=p.returncode,rss_B=ru.ru_maxrss,user_s=ru.ru_utime,
                                        sys_s=ru.ru_stime,done_ns=clock()-start)
                        need(p.returncode==0,tag+" rc "+str(p.returncode))
                if not procs: break
                live=(footprint(procs),*inventory())
                peaks=list(map(max,peaks,live))
                free=shutil.disk_usage(here).free
                minfree=min(minfree,free)
                if now>=keep:
                    trace.write("\t".join(map(str,[now-start,*live,free]))+"\n")
                    trace.flush()
                    keep=now+1_000_000_000
                samples+=1
                need(free>=16<<30,"space floor")
                need(live[0]<17<<30 and live[1]<=c.PAYLOAD+(12<<20),"resource ceiling")
                need(now-before<21600*10**9,"wall limit")
                time.sleep(0.18)
        if label in ("build","map"):
            flushdir(m)
            flushdir(here)
        final=inventory()
        peaks[1:]=map(max,peaks[1:],final)
    finally:
        for tag,p in procs.values():
            if p.stdout is not None: p.stdout.close()
            if p.poll() is None: p.kill()
            p.wait()
        report=dict(elapsed_ns=clock()-start,begin_ns=start-before,usage=usage,samples=samples,
                    sampled_max_B=peaks,minfree_B=minfree,complete=len(usage)==len(chain) and
                    all(x["exit"]==0 for x in usage.values()))
        save(label+".json",report)
        records[label]=report
        print(label,report,flush=True)

def main():
    need(sys.platform=="darwin" and hdstat.st_size==c.source["hdt_bytes"],"platform and file")
    need(shutil.disk_usage(R).free > (42<<30),"space minimum")
    here.mkdir()
    log.mkdir()
    flushdir(here)
    programs={p.name:fingerprint(p) for p in bindir.iterdir() if p.is_file()}
    save("plan.json",dict(n=c.N,source_bytes=hdstat.st_size,expected_hdt=c.source["hdt_sha256"],
         expected_image=c.whole["stock_seg_sha256"],programs=programs,program=fingerprint(Path(__file__)),
         inputs=fingerprint(kit/"SHA256SUMS"),cores=os.cpu_count(),machine=os.uname().machine,
         sysname=sys.platform,kernel=os.uname().release,hz=10**9,env_threads=1,bits=9,mib=6144))
    start=clock()
    run("map",[("dictionary",[bindir/"triplelight-import-hdt","--wdbench-codemap",source,"map"])])
    need(set(q.name for q in m.iterdir())=={"codes.json","dictionary.unified","codes.u64le"} and
         not outfile("dictionary.stdout") and c.digest(outfile("dictionary.stderr"))==
         "df004d65a314d4ac61fbabc45f8b60cfbe3c957a2fa4970155fd98cd627f0c07","dictionary files and source-specific diagnostics")
    receipt=(m/"codes.json").read_bytes()
    d=c.dictionary(receipt)
    need((m/"dictionary.unified").stat().st_size==c.DICT and (m/"codes.u64le").stat().st_size==c.CODES,"map lengths")
    (log/"codes.json").write_bytes(receipt)
    reader=[bindir/"rect",*c.LIMITS]
    run("build",[
        ("producer",[py,"-IBS","-Werror",kit/"launch.py",bindir/"hdt-pso",source,"map","--mib","6144","--prefix-bits","9"]),
        ("writer",reader+["build",str(c.N),"image.seg",str(c.SEG)])])
    elapsed=clock()-start
    need(not outfile("writer.stdout"),"writer stdout")
    c.numeric(outfile("producer.stderr"),receipt)
    c.image(outfile("writer.stderr"),"build")
    sizes={}
    expected=[(m/"dictionary.unified",c.DICT,c.source["dictionary_sha256"]),
              (m/"codes.u64le",c.CODES,d["codes_sha256"]),
              (here/"image.seg",c.SEG,c.whole["stock_seg_sha256"])]
    for p,n,want in expected:
        need(p.stat().st_size==n and fingerprint(p)==want,"output mismatch "+p.name)
        sizes[p.name]=dict(size=n,sha256=want)
    ids=c.predicate_ids(m/"codes.u64le",d)
    save("predicates.json",ids)
    save("construction.json",dict(wall_ns=elapsed,artifacts=sizes,rows=c.N,upper_sum_child_rss_B=max(
        sum(r["rss_B"] for r in rec["usage"].values()) for rec in records.values()),
        phases=records))
    print("verified artifacts",sizes,"seconds",elapsed/1e9,"triples/s",c.N*1e9/elapsed,flush=True)
    run("inspect",[("check",reader+["check","image.seg"])])
    c.image(outfile("check.stderr"),"check")
    groups=c.parts(outfile("check.stdout"),ids)
    save("groups.json",groups)
    for order in ("PSO","POS"):
        run(order,[("scan-"+order,reader+["read","image.seg",order]),
                   ("digest-"+order,[py,"-IBS","-Werror",kit/"run.py","sink"])])
        c.image(outfile("scan-"+order+".stderr"),"read",order)
        c.stream(outfile("digest-"+order+".stdout"),order)
        need(not outfile("digest-"+order+".stderr"),"sink stderr")
    for p,n,want in expected:
        need(p.stat().st_size==n and fingerprint(p)==want,"final mismatch "+p.name)
    need(programs=={p.name:fingerprint(p) for p in bindir.iterdir() if p.is_file()} and
         (m/"codes.json").read_bytes()==receipt,"unstable inputs")
    final=source.stat()
    need(all(getattr(final,k)==getattr(hdstat,k) for k in ("st_dev","st_ino","st_size","st_mtime_ns","st_ctime_ns")),"source changed")
    (here/"db").mkdir()
    for a,b in [(here/"image.seg","graph.seg"),(m/"dictionary.unified","dictionary.unified")]:
        os.link(a,here/"db"/b)
    flushdir(here/"db")
    save("finish.json",dict(construction_ns=elapsed,end_to_end_ns=clock()-start,records=records))
    print("all checks and streams passed",flush=True)

if __name__=="__main__":
    main()
