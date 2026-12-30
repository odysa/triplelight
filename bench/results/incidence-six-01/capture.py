"""Reconstruct six ordered streams, never writing a full triple stream to disk."""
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
exe=root.parent/"all"
reorder=root.parent/"reorder"
stream=z/"seg01"/"build/fullfeed"
stage=z/"seg01"/("smoke01" if smoke else "whole01")
target=stage/"graph.seg"
image_expected=("6e3592d66b8a489d2001f4d78a0e9ce27bab6b62fa655f9458906ac33fd5d0e2" if smoke else "4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8")
limits=["--limits","300000000","3221225472","300000000"]
safe_env=dict(TZ="UTC",LANG="C",LC_ALL="C",RAYON_NUM_THREADS="1",PATH="/usr/bin:/bin",TMPDIR=str(root/"scratch"))
def need(x,msg):
    if not x:raise RuntimeError(msg)
def save(p,obj):
    with Path(p).open("x") as f:print(json.dumps(obj,sort_keys=True,separators=(",",":")),file=f)
def inputs():
    return dict(snapshot={p.name:[s.st_size,s.st_mtime_ns,s.st_ino,s.st_dev,s.st_ctime_ns] for p in graph.iterdir() for s in [p.stat()]},
                bench=sha(Path(__file__)),boot=sha(Path("/proc/sys/kernel/random/boot_id")),feed=sha(stream),rect=sha(exe),sort=sha(reorder),verify=sha(verifydir/"verify.py"),proof=sha(reference))
def expire(*_):raise TimeoutError
signal.signal(signal.SIGALRM,expire)
def run(label,cmds,*,cache=(),compare=False,deadline=3450,pipe=False,digest=False):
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
                out=sp.PIPE if (k==0 and pipe) or compare or digest else stack.enter_context(Path(f"{label}-{k}.out").open("xb"))
                w=sp.Popen(cmd,stdin=inp,stdout=out,stderr=logs[k],env=safe_env)
                workers.append(w)
                if inp!=sp.DEVNULL:inp.close()
            if digest:
                need(len(workers)==1 and not pipe and not compare,"digest protocol")
                h=hashlib.sha256()
                while chunk:=workers[0].stdout.read(1<<20):
                    measured+=len(chunk)
                    h.update(chunk)
                proof=dict(bytes=measured,sha256=h.hexdigest())
            if compare:
                need(len(workers)==2+int(pipe),"pipeline mismatch")
                a,b=workers[-2:]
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
    if order.startswith("P"):verify.slices(d,doc(reference))
    return d
def main():
    tmp=Path(safe_env["TMPDIR"])
    tmp.mkdir()
    orig=inputs()
    save("plan.json",dict(inputs=orig,n=n,scope=sys.argv[1],limits=limits,mem=resource.getrlimit(resource.RLIMIT_AS)))
    need(sha(target)["sha256"]==image_expected,"input image")
    stamp=inspect(stage/"encode-0.err","PSO")
    entries=[]
    for o in ("SPO","OSP","SOP","OPS","PSO","POS"):
        derived=o in ("SOP","OPS")
        physical={"SOP":"SPO","OPS":"OSP"}.get(o,o)
        tag="verify-"+o
        cmd=rect("all",target,o)
        folded=o in ("PSO","POS")
        if folded:
            v=run(tag,[cmd],cache=[target],digest=True)
            peer=inspect(stage/("compare-"+o+"-0.err"),o)
        else:
            cmds=[feed(physical)]
            if derived:cmds.append(["/usr/bin/prlimit","--fsize=4294967296:4294967296","--as=2147483648:2147483648","--",reorder,physical,str(n)])
            cmds.append(cmd)
            v=run(tag,cmds,cache=[target,*sorted(graph.iterdir())],compare=True,pipe=derived)
            peer=inspect(tag+"-0.err",physical)
            if derived:
                swapped=doc(tag+"-1.err")
                need(swapped["ok"] and swapped["order"]==o and swapped["source_order"]==physical,"source order")
                need(swapped["rows"]==swapped["checksum_rows"]==peer["rows"] and swapped["bytes"]==n*24,"swap count")
                need(all(swapped[k]==peer[k] for k in ("sum64","xor64")),"swap checksum")
                need(swapped["peak_buffer_bytes"]<=512<<20,"swap memory")
        verify.compare(stamp,peer)
        if not derived:need(peer["sha256"]==v["match"]["sha256"],"peer stream hash")
        r=audit(tag+"-"+str(len(v["processes"])-1)+".err","all",o)
        need(r["bytes"]==v["match"]["bytes"]==peer["bytes"]==n*24,"bytes")
        need(r["container_bytes"]==target.stat().st_size and r["predicates"]==len(stamp["predicates"]),"input size")
        need(r["scan_ns"]+r["open_ns"]==r["elapsed_ns"],"clocks")
        need(not any(tmp.iterdir()),"residual scratch")
        entries.append(dict(order=o,match=v["match"],input_order=physical,reference=("hash of verified V5 stream" if folded else "bytewise"),duration_ns=v["elapsed_ns"]))
        save(tag+".verification",entries[-1])
        print("verified",o,v["match"]["bytes"],v["match"]["sha256"],r["open_ns"],r["scan_ns"],flush=True)
    need(orig==inputs() and sha(target)["sha256"]==image_expected,"drift")
    save("summary.json",dict(input_sha=image_expected,rows=n,streams=entries))
if __name__=="__main__":main()
