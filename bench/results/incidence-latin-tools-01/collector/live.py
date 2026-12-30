"""One worker. Use the production driver for deadlines, HTTP framing and pipe transport."""
from base64 import b64encode
import os
from pathlib import Path
import resource
import shutil
import signal
import sys
import threading
import time
from types import SimpleNamespace

import prepare
import contract
import enrollment as p
from enrollment import require
sys.path.insert(0,str(p.HERE/"driver"))
import worker
import residency


def b64(data):
    return b64encode(data).decode()


def environment(job,limits,tmp):
    env = dict(PATH="/bin:/usr/bin",TZ="UTC",LANG="C",LC_ALL="C",TMPDIR=tmp,
               TRIPLELIGHT_HOST="127.0.0.1",TRIPLELIGHT_SCRATCH_DIR=tmp,RAYON_NUM_THREADS=str(limits["threads"]))
    if p.layout(job["arm"])=="seg":
        env["TL_SEGMENT_STORE"] = "1"
    if job["arm"]=="weighted" and not contract.SWITCH_OFF:
        env["TL_V5_WEIGHTED"] = "1"
    if p.ARMS[job["arm"]] is not None:
        env["TL_FACTOR_PAGE"] = p.ARMS[job["arm"]]
    if job["phase"]=="diag":
        env["TRIPLELIGHT_TRACE_PLAN"] = "1"
    return env


def launch(plan,job,tmp,port):
    lim = plan["limits"]
    argv = [p.program(plan,job)["path"]]
    if job["api"]=="http":
        p.integer(port,1,65535)
        argv += ["serve",p.store(plan,job),str(port),"--disk","--no-stats",f'--cache-mb={lim["cache_mb"]}',
                 f'--query-memory-mb={lim["memory_mb"]}',f'--query-timeout={lim["timeout"]}']
    else:
        require(port is None,"pipe socket")
        if job["api"]=="owned":
            argv.append("owned-v1")
        argv += [p.store(plan,job),*(str(lim[k]) for k in ("cache_mb","timeout","memory_mb","max_rows","max_bytes"))]
    return dict(argv=argv,env=environment(job,lim,tmp),port=port)


class Recorder:
    """Inactive outside an actual worker launch or ask. Never collect outside hooks."""
    current = None

    def __call__(self,event,args):
        w = self.current
        if w is None:
            return
        if event=="subprocess.Popen":
            actual,argv,cwd,env = args
            expect = launch(w.plan,w.job,w.scratch,getattr(w,"port",None))
            require("launch" not in w.rec and actual==expect["argv"][0] and argv==expect["argv"]
                    and cwd is None and env==expect["env"],"unregistered worker launch")
            w.rec["launch"] = expect
        elif event=="http.client.send":
            conn,chunk = args
            require(w.mode=="http" and conn.host=="127.0.0.1" and conn.port==w.port,"wrong endpoint")
            require(len(w.sent)<2 and len(chunk)<=4096,"HTTP write count")
            if w.sent:
                require(chunk==w.expected,"wrong HTTP body")
            else:
                require(chunk.startswith(b"POST /sparql HTTP/1.1\r\n") and chunk.endswith(b"\r\n\r\n"),
                        "wrong HTTP operation")
            w.sent.append(chunk)


ACTIVE = Recorder()
sys.addaudithook(ACTIVE)


class Tap:
    """Capture pipe frames for a parser independent of the driver's status decoder."""
    def __init__(self,stream,session):
        self.stream,self.w = stream,session

    def __getattr__(self,key):
        return getattr(self.stream,key)

    def write(self,data):
        require(not self.w.sent and data==self.w.expected+b"\n","wrong native request")
        self.w.sent.append(data)
        return self.stream.write(data)

    def readline(self,n):
        header = self.stream.readline(n)
        self.w.header = header
        return header

    def read(self,n):
        data = self.stream.read(n)
        self.w.response = data
        return data


class Session(worker.Worker):
    def setup(self,plan,job,rec,log_path):
        self.plan,self.job,self.rec,self.log_path = plan,job,rec,log_path
        self.sent,self.expected = [],p.COUNT
        self.process = None

    def await_ready(self):
        self.process = self.proc
        self.rec["pid"] = self.proc.pid
        with worker.deadline(self.args.startup_timeout):
            if self.mode=="http":
                marker = f"serving SPARQL at http://127.0.0.1:{self.port}/sparql\n".encode()
                while self.proc.poll() is None:
                    with self.log_path.open("rb") as f:
                        if marker in f.read(1 << 20):
                            break
                    time.sleep(.025)
                else:
                    raise ValueError("server startup")
                info,body = worker.post(self.port,p.COUNT,4096,self.wall_limit)
                self.rec.update(count=info,ready=b64(body or b""))
                require(info["status"]=="ok","readiness count refused")
                worker.check_count(body,p.N)
            else:
                reply = self.proc.stdout.readline(128)
                self.rec["ready"] = b64(reply)
                require(reply==f"ready {p.N}\n".encode(),"native startup count")
                self.proc.stdin = Tap(self.proc.stdin,self)
                self.proc.stdout = Tap(self.proc.stdout,self)
            require(self.proc.poll() is None,"startup exit")

    def open(self,log):
        cap = self.plan["limits"]["file_mb"]<<20
        previous = resource.getrlimit(resource.RLIMIT_FSIZE)
        require(previous[0]==resource.RLIM_INFINITY or previous[0]>=cap,"insufficient file size limit")
        try:
            resource.setrlimit(resource.RLIMIT_FSIZE,(cap,previous[1]))
            ACTIVE.current = self
            self.start(environment=environment(self.job,self.plan["limits"],self.scratch),stderr=log)
        finally:
            ACTIVE.current = None
            resource.setrlimit(resource.RLIMIT_FSIZE,previous)
            self.rec.update(ready_end=os.fstat(log.fileno()).st_size,ready_ns=time.monotonic_ns(),
                            starts=self.starts,initial=[b64(x) for x in self.sent])
        require(self.starts==1 and self.rec["launch"]["argv"]==self.proc.args,"startup")

    def call(self,case,log):
        raw = p.query(case)
        require(p.digest(raw)==self.job["sent"] and self.proc is not None and self.proc.poll() is None,"dispatch")
        self.expected,self.sent,self.header,self.response = raw,[],b"",b""
        item = dict(begin=time.monotonic_ns(),sent=self.job["sent"])
        self.rec["calls"].append(item)
        try:
            ACTIVE.current = self
            result,body = self.ask(raw)
            item["result"] = result
            if self.mode=="http":
                self.response = body or b""
            require((body or b"")==self.response or result.get("aborted"),"native frame drift")
        finally:
            ACTIVE.current = None
            item.update(end=time.monotonic_ns(),stderr_end=os.fstat(log.fileno()).st_size,
                        request=[b64(x) for x in self.sent],header=b64(self.header),body=b64(self.response))
        return result["status"]=="ok"

    def finish(self):
        proc = self.proc
        if proc is None:
            if self.process:
                self.rec["exit"] = self.process.returncode
            return
        try:
            with worker.deadline(5):
                require(proc.poll() is None,"premature exit")
                if self.mode=="http":
                    proc.terminate()
                else:
                    proc.stdin.close()
                    require(proc.stdout.read(1)==b"","trailing bytes")
                pid,status,usage = os.wait4(proc.pid,0)
                proc.returncode = os.waitstatus_to_exitcode(status)
                require(pid==proc.pid,"wrong process")
                self.rec.update(rss_bytes=usage.ru_maxrss*(1 if sys.platform=="darwin" else 1024),
                                user_us=round(usage.ru_utime*1e6),system_us=round(usage.ru_stime*1e6),
                                major_faults=usage.ru_majflt,minor_faults=usage.ru_minflt,
                                input_blocks=usage.ru_inblock,output_blocks=usage.ru_oublock)
        finally:
            self.stop()
            self.rec["exit"] = proc.returncode


class Monitor:
    """Best-effort linked scratch accounting and admission guard."""
    def __init__(self,w):
        self.w = w
        self.stop = threading.Event()
        self.t = threading.Thread(target=self.loop)
        self.w.rec.update(scratch_peak=0,samples=0)

    def observe(self):
        rec = self.w.rec
        used = 0
        try:
            for item in Path(self.w.scratch).rglob("*"):
                try:
                    if item.is_file() and not item.is_symlink():
                        used += item.stat().st_blocks*512
                except FileNotFoundError:
                    pass
            rec["samples"] += 1
            rec["scratch_peak"] = max(used,rec["scratch_peak"])
            limits = self.w.plan["limits"]
            if used>limits["scratch_mb"]<<20 or shutil.disk_usage(self.w.scratch).free<limits["min_free_mb"]<<20:
                rec["monitor_error"] = "scratch or free-space threshold"
        except OSError as exc:
            rec["monitor_error"] = type(exc).__name__
        if rec.get("monitor_error") and not self.stop.is_set():
            proc = self.w.proc
            if proc and proc.returncode is None:
                try:
                    os.kill(proc.pid,signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def loop(self):
        while not self.stop.wait(.05):
            self.observe()

    def __enter__(self):
        self.observe()
        require(not self.w.rec.get("monitor_error"),"insufficient disk")
        self.t.start()

    def __exit__(self,*args):
        self.stop.set()
        self.t.join()
        self.observe()


def error(rec,stage,exc):
    rec["exceptions"].append(stage+" "+type(exc).__name__+" "+str(exc)[:400])


def acquire(plan,job,case,directory,before,ready,after):
    scratch = directory/"scratch"
    scratch.mkdir()
    exe = p.program(plan,job)
    path = directory/"stderr"
    rec = dict(slot=job["slot"],exe=exe["sha"],calls=[],exceptions=[],hooks={},begin=time.monotonic_ns())
    w = Session(job["api"],exe["path"],SimpleNamespace(store=p.store(plan,job),**plan["limits"]),str(scratch))
    w.setup(plan,job,rec,path)

    def hook(stage,fn):
        if fn is None:
            return
        event = dict(stage=stage,slot=job["slot"],job=job.copy(),store=p.store(plan,job),scratch=str(scratch),
                     pid=rec.get("pid"),folder=str(directory))
        value = fn(event)
        data = p.wire(value)
        require(len(data)<=(256<<10),"hook payload cap")
        rec["hooks"][stage] = p.parse(data)

    with path.open("xb",buffering=0) as log:
        try:
            hook("before",before)
            prepare.check(job,rec["hooks"]["before"])
            with Monitor(w):
                rec["start"] = time.monotonic_ns()
                try:
                    w.open(log)
                    residency.observe(rec,"ready")
                    hook("ready",ready)
                    for i in range(job["warmup"]+job["calls"]):
                        if not w.call(case,log):
                            break
                finally:
                    try:
                        try:
                            if w.proc is not None and w.proc.returncode is None:
                                residency.observe(rec,"last")
                        finally:
                            w.finish()
                    except Exception as exc:
                        error(rec,"teardown",exc)
                    rec["end"] = time.monotonic_ns()
        except Exception as exc:
            error(rec,"startup or dispatch",exc)
        finally:
            try:
                hook("after",after)
            except Exception as exc:
                error(rec,"after",exc)
    rec.update(done=time.monotonic_ns(),scratch_empty=not any(scratch.iterdir()),log_sha=p.sha(path))
    return rec
