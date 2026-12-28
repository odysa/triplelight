"""One verified disk build per cell. Preserve failed outputs and all return codes."""
import argparse, hashlib, json, os, platform, re, shutil, signal, subprocess, sys, threading, time
from pathlib import Path

ARM = {'A':('old','path'), 'B':('new','path'), 'C':('new','fd'), 'D':('old','fd')}
INPUT = 'f3459878d3f887ceb86927ad48e75ab3cdffd3525f9196cc1c9ff91872a822f9'
GOLD = '08318fc5195f6b73573dcc528294ac9937531137aa642cda453ccbc23500af1a'
ROWS = 9207080
MIB = 1 << 20
CAP = 180
SAMPLE = 0.025
FLOOR = 8 * (1 << 30)
NAMES = frozenset(['MANIFEST', 'dictionary.unified', 'spo', 'osp', 'pso', 'pos'])

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def save(path, value):
    with path.open('x') as out:
        json.dump(value,out,indent=1,sort_keys=True,allow_nan=False)
        out.write('\n')

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def identity():
    return [platform.system(), platform.release(), platform.machine(), subprocess.check_output(
        ['sysctl','-n','kern.boottime','hw.memsize','hw.logicalcpu','machdep.cpu.brand_string'],text=True).strip()]

def schedule():
    # Rotate the load across blocks. Four Williams rows balance all positions and transitions.
    return [dict(sequence=12*b+4*i+j,block=b,workers=teams[i],arm=a)
            for b,(row,teams) in enumerate(zip(['ABDC','BCAD','CDBA','DACB'],
                [[2,1,4],[4,2,1],[1,4,2],[2,4,1]],strict=True))
            for i in range(3) for j,a in enumerate(row)]

def root_info(args):
    info={}
    for key in ['old','new','input','gold']:
        path=getattr(args,key).resolve(strict=True)
        info[key]=dict(path=str(path),bytes=path.stat().st_size,sha256=sha(path))
    require(info['old']['sha256']!=info['new']['sha256'], 'aliased executable')
    require(info['input']['sha256']==INPUT and info['input']['bytes']==1256488391,'wrong source')
    require(info['gold']['sha256']==GOLD,'wrong verified file list')
    return dict(assets=info,host=identity(),schedule=schedule(),worker=sha(Path(__file__)),
                sample_seconds=SAMPLE,deadline_seconds=CAP,triples=ROWS,arms=ARM)

def footprint(job):
    byte=other=alloc=0
    todo=[job]
    while todo:
        folder=todo.pop()
        try:
            with os.scandir(folder) as files:
                for entry in files:
                    if folder==job and entry.name in ('build.log','build.err','samples.tsv'):
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            todo.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            st=entry.stat(follow_symlinks=False)
                            byte+=st.st_size
                            alloc+=st.st_blocks*512
                            if entry.name not in NAMES:
                                other+=st.st_size
                    except FileNotFoundError:
                        pass
        except FileNotFoundError:
            pass
    return byte,other,alloc

def build(job, exe, source, stdin, workers, env):
    cmd=['/usr/bin/time','-l',str(exe),'build-disk',source,str(job/'base'),
         '--orders=4','--build-external','--build-memory-mb=1024',f'--parallel-load={workers}']
    done=threading.Event()
    stop_reason=[]
    peaks=[0,0,0]
    samples=[]
    def monitor(p,start):
        try:
            while not done.is_set():
                now=time.monotonic_ns()
                sizes=footprint(job)
                for i,n in enumerate(sizes):
                    peaks[i]=max(peaks[i],n)
                free=shutil.disk_usage(job).free
                samples.append((now,*sizes,free))
                if free<FLOOR or now-start>=CAP*1000000000:
                    stop_reason.append('disk_reserve' if free<FLOOR else 'timeout')
                    break
                done.wait(SAMPLE)
        except Exception as exc:
            stop_reason.append('sampler '+repr(exc))
        if stop_reason and p.poll() is None:
            try:
                os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
    with (job/'build.err').open('xb') as err,(job/'build.log').open('xb') as log:
        start=time.monotonic_ns()
        p=subprocess.Popen(cmd,stdin=stdin,stdout=log,stderr=err,cwd=job,env=env,start_new_session=True)
        poll=threading.Thread(target=monitor,args=(p,start))
        try:
            poll.start()
            p.wait()
            end=time.monotonic_ns()
        finally:
            done.set()
            if poll.ident is not None:
                poll.join()
            if p.poll() is None:
                p.kill()
                p.wait()
    with (job/'samples.tsv').open('x') as out:
        print('relative_ns\tlogical_B\tother_B\tallocated_B\tfree_B',file=out)
        for ns,*rest in samples:
            print(ns-start,*rest,sep='\t',file=out)
    raw=(job/'build.err').read_text(errors='replace')
    rss=re.findall(r'^\s*(\d+)\s+maximum resident set size\s*$',raw,re.M)
    usage=re.findall(r'^\s*([\d.]+) real\s+([\d.]+) user\s+([\d.]+) sys\s*$',raw,re.M)
    return dict(wall_ns=end-start,exit=p.returncode,stops=stop_reason,samples=len(samples),
                workspace_B=peaks[0],non_image_B=peaks[1],allocated_B=peaks[2],
                rss_B=int(rss[0]) if len(rss)==1 else None,
                process_seconds=usage[0] if len(usage)==1 else None)

def evaluate(job, assets, item):
    arm,mode=ARM[item['arm']]
    exe=Path(assets[arm]['path'])
    data=Path(assets['input']['path'])
    job.mkdir()
    scratch=job/'scratch'
    scratch.mkdir()
    env=dict(PATH=os.environ["PATH"],TMPDIR=str(scratch),RAYON_NUM_THREADS=str(item['workers']),LANG="C")
    # Exercise the complete physical source immediately before each build.
    require(sha(exe)==assets[arm]['sha256'] and sha(data)==INPUT,'source or worker changed')
    with data.open('rb') as f:
        rec=build(job,exe,str(data) if mode=='path' else '/dev/stdin',
                  subprocess.DEVNULL if mode=='path' else f,item['workers'],env)
    result=job/'base'
    files={}
    if result.is_dir() and not result.is_symlink():
        for path in result.iterdir():
            if path.is_file() and not path.is_symlink():
                files[path.name]=[path.stat().st_size,sha(path)]
    manifest=''.join(f'{files[k][1]}  base/{k}\n' for k in sorted(files)).encode()
    (job/'hashes').write_bytes(manifest)
    rec.update(item,files=files,verify_exit=None,verified=False,source_match=sha(job/'hashes')==GOLD)
    if not rec['stops'] and 'MANIFEST' in files:
        with (job/'verification').open('xb') as log:
            verifier=subprocess.run([str(exe),'verify',str(result),'--scratch='+str(scratch),
                                      '--cache-mb=256'],stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,
                                      cwd=job,env=env,timeout=CAP)
        rec['verify_exit']=verifier.returncode
        rec['verified']=verifier.returncode==0 and b'snapshot verified' in (job/'verification').read_bytes()
    if rec['stops']:
        status='stopped'
    elif rec['exit']!=0:
        status='build_error'
    elif not rec['verified']:
        status='verification_failed'
    elif not rec['source_match']:
        status='verified_different'
    elif not rec['rss_B'] or not rec['samples'] or not rec['process_seconds']:
        status='missing_resources'
    elif any(scratch.iterdir()) or set(p.name for p in result.iterdir())!=NAMES:
        status='unexpected_files'
    else:
        status='match'
    rec['status']=status
    save(job/'record.json',rec)
    if status=='match':
        # Only freshly created, exactly reproduced disposable output.
        require(set(files)==NAMES and not result.is_symlink(),'unexpected output')
        for key in files:
            (result/key).unlink()
        result.rmdir()
    return rec

def run(root,pin):
    root=root.resolve(strict=True)
    reg=root/'protocol.json'
    require(pin and sha(reg)==pin,'untrusted plan')
    plan=json.loads(reg.read_bytes())
    require(plan['host']==identity() and plan['worker']==sha(Path(__file__)),'collector or boot changed')
    require(plan['schedule']==schedule() and plan['arms']=={k:list(v) for k,v in ARM.items()},'schedule drift')
    cells=root/'cells'
    cells.mkdir()
    ledger=[]
    for item in schedule():
        if shutil.disk_usage(cells).free<=FLOOR+950*MIB or any(x.get("stops") for x in ledger):
            row=dict(item,status='unissued')
        else:
            row=evaluate(cells/f"{item['sequence']:02d}",plan['assets'],item)
        ledger.append(row)
        print(row['sequence'],row['workers'],row['arm'],row['status'],row.get('wall_ns'),flush=True)
    require(plan['host']==identity(),'boot changed')
    save(root/'results.json',ledger)
    files=sorted(f for f in root.rglob('*') if f.is_file())
    with (root/'SHA256SUMS').open('x') as f:
        for file in files:
            print(f"{sha(file)}  {file.relative_to(root)}",file=f)
    print('seal='+sha(root/'SHA256SUMS'))
    return int(any(r['status']!='match' for r in ledger))

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    operations=ap.add_subparsers(required=True,dest='cmd')
    plan=operations.add_parser('plan')
    plan.add_argument('root',type=Path)
    for arm in ('old','new','input','gold'):
        plan.add_argument('--'+arm,required=True,type=Path)
    measure=operations.add_parser('run')
    measure.add_argument('root',type=Path)
    measure.add_argument('--pin',required=True)
    args=ap.parse_args()
    if args.cmd=='plan':
        info=root_info(args)
        args.root.mkdir()
        save(args.root/'protocol.json',info)
        print('pin='+sha(args.root/'protocol.json'))
        return 0
    return run(args.root,args.pin)

if __name__=='__main__':
    sys.exit(main())
