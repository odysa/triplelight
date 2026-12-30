"""Linux foreground process groups, wait4, private-tree and unlinked disk samples."""
import os
from pathlib import Path
import resource
import signal
import stat
import subprocess
import sys
from time import monotonic_ns, sleep, time_ns

from contract import CODES, DICT, FLOOR, MEMORY, PAYLOAD, SEG, encode, need


def save(file,record):
    with file.open("xb") as out:
        out.write(encode(record))
        out.flush()
        os.fsync(out.fileno())


def cgroot():
    rel=Path("/proc/self/cgroup").read_text().strip()
    need(rel.startswith("0::/") and len(rel.splitlines())==1,"unified cgroup required")
    return Path("/sys/fs/cgroup")/rel[4:]


def cgroup(group):
    value=lambda name:(group/name).read_text().strip()
    fields=lambda name:{k:int(v) for k,v in [x.split() for x in value(name).splitlines()]}
    def optional(name):
        try:
            return value(name)
        except (PermissionError,FileNotFoundError):
            return None
    return {"current":int(value("memory.current")),"peak":int(value("memory.peak")),
            "max":value("memory.max"),"swap_max":value("memory.swap.max"),
            "events":fields("memory.events"),"cpu":fields("cpu.stat"),
            "cpu_max":optional("cpu.max"),"io":optional("io.stat")}


def clean(data):
    need(data["max"]==str(MEMORY) and data["swap_max"]=="0","expected 12 GiB service without swap")
    need(data["events"]["oom"]==data["events"]["oom_kill"]==0,"memory failure")
    need(data["peak"]>0,"missing joint memory peak")


def free(root):
    fs=os.statvfs(root)
    return fs.f_frsize*fs.f_bavail


def sufficient(available,credit):
    # Do not count delayed extent allocation beyond EOF as finished payload.
    return available>=FLOOR+PAYLOAD-credit


def account(entries,device):
    # Names first. A link to a completed stage takes priority over its temporary name.
    files={}
    for name,s in entries:
        if name is None:
            if s.st_nlink or not stat.S_ISREG(s.st_mode):
                continue
            kind="unlinked"
        else:
            need(stat.S_ISREG(s.st_mode) and s.st_dev==device,"invalid output")
            if name in ("map/dictionary.unified","map/codes.u64le","image.seg"):
                kind={"map/dictionary.unified":"dictionary","map/codes.u64le":"codes",
                      "image.seg":"published"}[name]
            else:
                kind="staged" if name.startswith(".rect-") and name.endswith(".tmp") else "other"
        key=s.st_dev,s.st_ino
        if key not in files or kind=="published":
            files[key]=kind,s.st_size,s.st_blocks*512
    groups={key:[0,0] for key in ("dictionary","codes","published","staged","other","unlinked",
                                  "scratch","transient","total")}
    for kind,b,a in files.values():
        for k in [kind,"total"]:
            groups[k][0]+=b
            groups[k][1]+=a
    for k,members in (("scratch",("codes","other","unlinked")),
                      ("transient",("codes","other","unlinked","staged"))):
        groups[k]=[sum(groups[name][i] for name in members) for i in (0,1)]
    credit=min(DICT,*groups["dictionary"])+min(CODES,*groups["codes"])+min(
        SEG,max(min(groups["published"]),min(groups["staged"])))
    return groups,credit


class Space:
    def __init__(self,root):
        self.root,self.device=root,root.stat().st_dev
        self.races=self.samples=self.gap=0
        self.prev=None
        self.minimum=1<<63
        self.peak={}

    def entries(self,pids):
        for directory,dirs,files in os.walk(self.root,onerror=self.changed):
            base=Path(directory)
            for name in dirs:
                s=(base/name).lstat()
                need(stat.S_ISDIR(s.st_mode) and s.st_dev==self.device,"untrusted subdirectory")
            for name in files:
                p=base/name
                try:
                    yield p.relative_to(self.root).as_posix(),p.lstat()
                except FileNotFoundError:
                    self.races+=1
        for pid in pids:
            try:
                for fd in Path(f"/proc/{pid}/fd").iterdir():
                    try:
                        yield None,fd.stat()
                    except FileNotFoundError:
                        self.races+=1
            except (FileNotFoundError,ProcessLookupError):
                self.races+=1

    def changed(self,exc):
        if not isinstance(exc,FileNotFoundError):
            raise exc
        self.races+=1

    def sample(self,pids,available=None):
        now=monotonic_ns()
        if self.prev is not None:
            self.gap=max(self.gap,now-self.prev)
        self.prev=now
        self.samples+=1
        groups,credit=account(self.entries(pids),self.device)
        avail=free(self.root) if available is None else available
        self.minimum=min(self.minimum,avail)
        for k,v in groups.items():
            self.peak[k]=list(map(max,self.peak.get(k,[0,0]),v))
        return {"at":now,"free":avail,"credit":credit,"usage":groups}

    def report(self):
        return dict(samples=self.samples,max_gap_ns=self.gap,races=self.races,
                    min_free=self.minimum,peaks=self.peak)


def terminate(procs):
    for p in procs:
        if p.returncode is None:
            try:
                os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:
                pass


def reap(children,records,block=False):
    for label,p in children.items():
        if p.returncode is None:
            got,rc,usage=os.wait4(p.pid,0 if block else os.WNOHANG)
            if got:
                p.returncode=os.waitstatus_to_exitcode(rc)
                records[label].update(rc=p.returncode,reaped=monotonic_ns(),
                                      peak_rss=usage.ru_maxrss*(1024 if sys.platform=="linux" else 1),
                                      user_s=usage.ru_utime,system_s=usage.ru_stime,
                                      major_faults=usage.ru_majflt,minor_faults=usage.ru_minflt,
                                      inblock=usage.ru_inblock,oublock=usage.ru_oublock)


def limits(name):
    cap={"dictionary":DICT,"writer":SEG,"check":4<<20}.get(name,1<<20)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_FSIZE,(cap,cap))


def launch(name,argv,root,consumer=None,piped=False):
    data=root/"work"
    env=dict(LC_ALL="C",TZ="UTC",HOME=str(data/"tmp"),TMPDIR=str(data/"tmp"),
             PATH="/usr/bin:/bin",RAYON_NUM_THREADS="1")
    with (root/(name+".stderr")).open("xb") as err:
        opts=dict(start_new_session=True,cwd=data,env=env,preexec_fn=lambda:limits(name),stderr=err)
        if consumer is not None:
            return subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=consumer.stdin,**opts)
        with (root/(name+".stdout")).open("xb") as out:
            return subprocess.Popen(argv,stdin=subprocess.PIPE if piped else subprocess.DEVNULL,stdout=out,**opts)


def phase(root,name,cmds,group,deadline):
    """Commands in data flow order. Start the consumer before its sole producer."""
    need(len(cmds) in (1,2),"stage")
    log=root/(name+".samples")
    result=dict(commands=cmds,children={},before=cgroup(group),utc_ns=time_ns())
    clean(result["before"])
    meter=Space(root/"work")
    save(root/(name+".start"),result)
    children={}
    with log.open("xb") as stream:
        def sample(force=False):
            pids=[p.pid for p in children.values() if p.returncode is None]
            info=meter.sample(pids)
            # A publication rename can straddle readdir and lstat. Reopen immediately,
            # but never delay an absolute floor violation.
            if info["free"]>=FLOOR and not sufficient(info["free"],info["credit"]):
                info=meter.sample(pids)
            if force or meter.samples%50==1:
                stream.write(encode(info))
                stream.flush()
            if not sufficient(info["free"],info["credit"]):
                stream.write(encode(info))
                stream.flush()
                raise OSError("live free-space guard")
        sample(True)
        if monotonic_ns()>=deadline:
            raise TimeoutError("deadline before spawn")
        result["start"]=monotonic_ns()
        try:
            receiver=None
            for label,argv in reversed(cmds):
                child=launch(label,argv,root,receiver,len(cmds)>1)
                children[label]=child
                result["children"][label]=dict(pid=child.pid,spawned=monotonic_ns())
                if receiver:
                    receiver.stdin.close()
                receiver=child
            while True:
                reap(children,result["children"])
                if any(p.returncode for p in children.values()):
                    raise RuntimeError("child failed")
                if all(p.returncode is not None for p in children.values()):
                    break
                if monotonic_ns()>=deadline:
                    raise TimeoutError("whole-run deadline")
                sample()
                sleep(.1)
        except BaseException as exc:
            result["failure"]=repr(exc)
            raise
        finally:
            terminate(children.values())
            for p in children.values():
                if p.stdin is not None:
                    p.stdin.close()
            reap(children,result["children"],True)
            result["end"]=monotonic_ns()
            result["after"]=cgroup(group)
            try:
                sample(True)
            finally:
                result["space"]=meter.report()
                save(root/(name+".json"),result)
    clean(result["after"])
    return result
