"""Audit a PSO pass into one image. No full intermediate stream is ever written."""
import hashlib,json,os,sys,subprocess as sp,shutil,time,traceback,resource,signal
from pathlib import Path
from contextlib import ExitStack
root=Path.cwd()
z=root.parent.parent
graph=Path(os.environ["G"])
reference=z/"ref01/check/stats.json"
verifydir=z/"seg/feed"
sys.path[:0]=[os.environ["MTR"],os.environ["FNS"],str(verifydir)]
import resources as meter
import verify
sha=meter.identity
N=1_253_567_798
S=11_659_405
smoke=sys.argv[1]=="smoke"
assert (smoke or sys.argv[1]=="whole") and len(sys.argv)==2
n=S if smoke else N
size_cap=(1 if smoke else 15)<<30
exe=root.parent/"rect"
stream=root.parent/"build/fullfeed"
target=root/"graph.seg"
limits=["--limits","300000000","3221225472","300000000"]
safe_env=dict(TZ="UTC",LANG="C",LC_ALL="C",RAYON_NUM_THREADS="1",PATH="/usr/bin:/bin",TMPDIR=str(root/"scratch"))
def need(x,msg):
    if not x:raise RuntimeError(msg)
def save(p,obj):
    with Path(p).open("x") as f:print(json.dumps(obj,sort_keys=True,separators=(",",":")),file=f)
def inputs():
    return dict(snapshot={p.name:[s.st_size,s.st_mtime_ns,s.st_ino,s.st_dev,s.st_ctime_ns] for p in graph.iterdir() for s in [p.stat()]},
                bench=sha(Path(__file__)),boot=sha(Path("/proc/sys/kernel/random/boot_id")),feed=sha(stream),rect=sha(exe),verify=sha(verifydir/"verify.py"),proof=sha(reference))
def expire(*_):raise TimeoutError
signal.signal(signal.SIGALRM,expire)
def run(label,cmds,*,cache=(),compare=False,deadline=2400,pipe=False):
    need(shutil.disk_usage(root).free>2500<<20,"disk not available")
    c=meter.cache(list(cache),"cold" if cache else "unknown")
    save(label+".plan",dict(label=label,commands=[[str(s) for s in cmd] for cmd in cmds],cache=c,deadline=deadline))
    print(label,"cold verified",c.get("verified"),time.strftime("%H:%M:%S"),flush=True)
    if cache:need(c["verified"],"inexact cache policy")
    stats=[]
    workers=[]
    measured=0
    proof=None
    with ExitStack() as stack:
        logs=[stack.enter_context(Path(f"{label}-{k}.err").open("xb")) for k in range(len(cmds))]
        tmp=stack.enter_context(meter.Temporary(Path(safe_env["TMPDIR"])))
        signal.alarm(deadline)
        start=time.monotonic_ns()
        try:
            for k,cmd in enumerate(cmds):
                inp=workers[0].stdout if pipe and k==1 else sp.DEVNULL
                out=sp.PIPE if (k==0 and pipe) or compare else stack.enter_context(Path(f"{label}-{k}.out").open("xb"))
                w=sp.Popen(cmd,stdin=inp,stdout=out,stderr=logs[k],env=safe_env)
                workers.append(w)
                if inp!=sp.DEVNULL:inp.close()
            if compare:
                a,b=workers
                h=hashlib.sha256()
                while True:
                    x=a.stdout.read(1<<20)
                    y=b.stdout.read(1<<20)
                    need(x==y,"output mismatch near "+str(measured))
                    if not x:break
                    measured+=len(x)
                    h.update(x)
                proof=dict(bytes=measured,sha256=h.hexdigest())
            for i,w in enumerate(workers):
                p,s,u=os.wait4(w.pid,0)
                w.returncode=os.waitstatus_to_exitcode(s)
                stats.append(dict(arm=i,returncode=w.returncode,rss=u.ru_maxrss*1024,user=u.ru_utime,sys=u.ru_stime,maj=u.ru_majflt,min=u.ru_minflt,inblk=u.ru_inblock,outblk=u.ru_oublock))
        finally:
            elapsed=time.monotonic_ns()-start
            signal.alarm(0)
            for w in workers:
                if w.stdout and not w.stdout.closed:w.stdout.close()
                if w.returncode is None:
                    w.kill();w.wait()
            data=dict(arm=label,elapsed_ns=elapsed,match=proof,processes=stats,scratch_sampled=tmp.peak,samples=tmp.count,scratch_end=meter.space(Path(safe_env["TMPDIR"])))
            save(label+".usage",data)
            print(label,round(elapsed/1e9,3),[(i["returncode"],i["rss"]) for i in stats],flush=True)
        need(len(workers)==len(stats)==len(cmds) and all(w.returncode==0 for w in workers),"worker failed")
    return data

def feed(order):return [stream,graph,order]+(["--smoke"] if smoke else [])
def rect(*cmd):return [exe,*limits,"segment",*cmd]
def doc(name):return verify.read(Path(name))
def audit(name,cmd,order="-",rows=n):
    d=doc(name)
    need(d["ok"] and d["elapsed_ns"]>0 and d["rows"]==rows and d["command"]==cmd and d["order"]==order,"summary")
    need(d["predicates"]>0 and d["bytes"]>0,"dimensions")
    return d
def inspect(name,order):
    d=verify.check(doc(name))
    need(d["rows"]==n and d["order"]==order,"order")
    verify.slices(d,doc(reference))
    return d
def main():
    Path(safe_env["TMPDIR"]).mkdir()
    orig=inputs()
    need(shutil.disk_usage(root).free>size_cap+(3000<<20),"disk limit")
    save("plan.json",dict(inputs=orig,n=n,cap=size_cap,scope=sys.argv[1],limits=limits,mem=resource.getrlimit(resource.RLIMIT_AS)))
    run("encode",[feed("PSO"),rect("build",str(n),target,str(size_cap))],cache=sorted(graph.iterdir()),pipe=True)
    stamp=inspect("encode-0.err","PSO")
    summary=audit("encode-1.err","build")
    size=target.stat().st_size
    need(size==summary["bytes"] and size<=size_cap and summary["predicates"]==len(stamp["predicates"]),"publish")
    print("container",size,size/n,stamp["largest_predicate"],flush=True)
    same=[]
    for o in ["PSO","POS"]:
        v=run("compare-"+o,[feed(o),rect("read",target,o)],cache=[target,*sorted(graph.iterdir())],compare=True)
        peer=inspect("compare-"+o+"-0.err",o)
        verify.compare(stamp,peer)
        r=audit("compare-"+o+"-1.err","read",o)
        need(n*24==r["bytes"]==v["match"]["bytes"]==peer["bytes"] and peer["sha256"]==v["match"]["sha256"],"bytes")
        same.append((o,peer["sha256"]))
        print("exact",same[-1],n,flush=True)
    run("check",[rect("check",target)],cache=[target])
    c=audit("check-0.err","check")
    need(c["bytes"]==size,"envelope")
    tab=[json.loads(z) for z in Path("check-0.out").read_text().splitlines()]
    need(len(tab)==c["predicates"] and [int(x["predicate"]) for x in tab]==sorted(map(int,stamp["predicates"])),"directory")
    start=0
    for x in tab:
        rows=stamp["predicates"][x["predicate"]]["rows"]
        need(x["rows"]==x["subject_memberships"]==rows and x["offset"]==start and 1<=x["object_memberships"]<=rows,"stats")
        need(x["length"]==56+x["subject_bytes"]+x["object_bytes"],"columns")
        start+=x["length"]
    need(start+32*(len(tab)+1)==size,"frame")
    selected=",".join(stamp[k]["id"] for k in ["P106","P279"])
    run("extract",[rect("extract",target,selected,"selected.bin")])
    e=audit("extract-0.err","extract",rows=S)
    subset=sha(Path("selected.bin"))
    need(subset["sha256"]=="9e3f46fa7655ac74254d936e517dc289afdc08035ef18df0c5b8ecef573dd159","subset mismatch")
    need(subset["bytes"]==e["bytes"] and e["predicates"]==2,"subset")
    need(orig==inputs(),"drift")
    image=sha(target)
    save("summary.json",dict(rows=n,bytes=size,image=image,selected=subset,keys=selected,predicates=len(tab),matched=same))
    print("image_sha="+image["sha256"],flush=True)
    print("slices_sha="+subset["sha256"],flush=True)
if __name__=="__main__":main()
