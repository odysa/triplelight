"""One clean Python parent per measured native worker, or a separate diagnostic sweep."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import resource
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import design as d

if not __debug__:
    raise RuntimeError("validation requires Python assertions")
NATIVE = "embedded_bench"
CLI = "triplelight"
M = d.MODES

# The native argv, environment, readiness probe, clock boundaries, buffered responses
# and validation order below are shared with the two original acquisition procedures.

def check(body,expected):
    def strict(pairs):
        assert len(pairs)==len(dict(pairs))
        return dict(pairs)
    obj=json.loads(body,object_pairs_hook=strict)
    assert obj['head']['vars']==['slot','x','y'], 'projection'
    rows=obj['results']['bindings']
    assert rows==expected, ('wrong or reordered bindings',len(rows),len(expected))
    return len(rows)
def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def settings(mode,work,diag):
    env=dict(PATH=os.defpath,LANG='C',RAYON_NUM_THREADS='1',BENCH_CACHE_MIB='128')
    if M[mode] is not None:
        env['TL_CRJ']=M[mode]
        if diag:env['TL_CRJ_LOG']=str(work/'trace.log')
    return env
def request(path,keys):
    return [path/(k+'.rq') for k in keys]
def embedded(dest,mode,diag,keys):
    root=dest/'db'
    shutil.copytree(STORE,root/'base-0')
    (root/'CURRENT').write_text('base-0\n')
    cmd=[B/NATIVE,root,'ids','passes',dest/'answers',*request(P/'inputs/q',keys)]
    with (dest/'rows').open('xb') as o,(dest/'stderr').open('xb') as e:
        subprocess.run(cmd,stdout=o,stderr=e,check=True,env=settings(mode,dest,diag),timeout=150)
    clock={}
    for line in (dest/'rows').read_text().splitlines():
        i,s,n,t,d=map(int,line.split())
        assert (i,s) not in clock and min(t,d,n)>=0
        clock[i,s]=(n,t,d)
    assert list(clock)==[(i,s) for s in range(2) for i in range(len(keys))]
    return clock
def web(dest,mode,diag,keys):
    path=dest/'db'
    shutil.copytree(STORE,path)
    answers=dest/'answers'
    answers.mkdir()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    cmd=[B/CLI,'serve',path,str(port),'--disk','--cache-mb=128']
    requests=[urllib.parse.urlencode({'query':p.read_text()}).encode() for p in request(P/'inputs/q',keys)]
    clock={};bound=[]
    with (dest/'stderr').open('xb') as e:
        proc=subprocess.Popen(cmd,stdout=e,stderr=subprocess.STDOUT,env=settings(mode,dest,diag))
        try:
            end=time.monotonic()+35
            while time.monotonic()<end:
                if proc.poll()!=None:raise RuntimeError('server exited')
                if b'statistics ready after' in (dest/'stderr').read_bytes():
                    try:
                        with socket.create_connection(('127.0.0.1',port),timeout=0.5):break
                    except OSError:pass
                time.sleep(.02)
            else:raise RuntimeError('server readiness')
            for s in range(2):
                for i,q in enumerate(requests):
                    t=time.perf_counter_ns()
                    c=http.client.HTTPConnection('127.0.0.1',port,timeout=15)
                    try:
                        c.request('POST','/sparql',body=q,headers={'Accept':'application/sparql-results+json','Content-Type':'application/x-www-form-urlencoded','Connection':'close'})
                        r=c.getresponse()
                        payload=r.read()
                        d=time.perf_counter_ns()-t
                    finally:c.close()
                    bound.append((i,s,r.status,d,payload))
            if proc.poll()!=None:raise RuntimeError('unhealthy server')
        finally:
            if proc.poll() is None:proc.terminate()
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill();proc.wait();raise
            finally:
                for i,s,status,t,b in bound:
                    (answers/f'{i}-{s}.json').write_bytes(b)
                    clock[i,s]=(status,t,0)
    return clock
def observe(out,api,mode,diag,keys):
    assert set(keys)==set(raw) and len(keys)==len(raw) and api in ('ids','http')
    out.mkdir()
    with (out/'schedule').open('x') as f:print(*keys,sep='\n',file=f)
    begin=time.perf_counter_ns()
    clocks=(embedded if api=='ids' else web)(out,mode,diag,keys)
    elapsed=time.perf_counter_ns()-begin
    assert len(clocks)==len(raw)*2
    errors=[]
    with (out/'review.tsv').open('x') as f:
        print('sample\tordinal\tkey\tstatus\trows\tquery_ns\tdrop_ns\tsha256',file=f)
        for (i,s),(n,t,d) in clocks.items():
            k=keys[i];path=out/'answers'/f'{i}-{s}.json'
            status='ok';count=-1
            try:
                if api=='http':assert n==200,('response',n)
                count=check(path.read_bytes(),raw[k])
                if api=='ids':assert n==count
            except Exception as ex:
                status='bad';errors.append([k,s,repr(ex)])
            print(s,i,k,status,count,t,d,sha(path),sep='\t',file=f)
    tr=out/'trace.log'
    result=dict(api=api,mode=mode,n=len(clocks),errors=errors,wall_ns=elapsed,trace=tr.stat().st_size if tr.exists() else None)
    print(out.name,len(clocks),len(errors),errors[:1],result['trace'],flush=True)
    with (out/'observed.json').open('x') as f:json.dump(result,f)
    return result


def diagnostic(study, root):
    root.mkdir()
    failed = []
    for api in d.APIS:
        for mode in d.ARMS[study]:
            path = root / (api + "-" + mode)
            try:
                result = observe(path, api, mode, True, sorted(raw))
                if result["errors"]:
                    failed.append(path.name)
            except Exception as e:
                print(path.name, type(e).__name__, file=sys.stderr)
                failed.append(path.name)
    d.need(not failed, "diagnostic failure " + repr(failed))


def main():
    global P, B, STORE, raw
    work, workers, study, destination, task = sys.argv[1:]
    B = Path(workers).resolve()
    STORE = Path(work).resolve() / "store"
    P = Path(work).resolve() / study
    root = Path(destination).resolve()
    raw = json.loads((P / "inputs/answers.json").read_bytes())
    d.need(len(raw) == 79 * len(d.FORMS[study]), "request count")
    if task == "diagnostic":
        diagnostic(study, root)
        return
    label, block, api, position, mode = next(job for job in d.sessions(study) if job[0] == task)
    out = root / label
    result = observe(out, api, mode, False, d.order(study, block, raw))
    cpu = resource.getrusage(resource.RUSAGE_CHILDREN)
    d.need(cpu.ru_maxrss > 0, "missing child peak")
    # Darwin reports bytes, Linux reports KiB. Linux is a separate portability mode.
    scale = 1024 if sys.platform.startswith("linux") else 1
    d.save(out / "usage.json", dict(position=position, peak=cpu.ru_maxrss * scale,
                                    user=cpu.ru_utime, system=cpu.ru_stime))
    d.need(result["trace"] is None and not result["errors"], "session validation failed")


if __name__ == "__main__":
    main()
