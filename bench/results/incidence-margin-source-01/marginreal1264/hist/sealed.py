"""Local trusted supervisor, compact file inventories and Darwin wait4 accounting."""
from contextlib import ExitStack, contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import signal
import stat
import subprocess
import sys
import time

HOME = Path(__file__).resolve().parent
SEAL = "EVIDENCE.sha256"
KIT = "SHA256SUMS"
GRAPHS = {
    "tiny": (40880,"86ccb889b19a13d71be2587eac753a32edce62fd3639c658d3a0d0ee4a8c6f4c"),
    "real": (8004449712,"4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8"),
}
NS = 10**9


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def physical(path):
    need(path.is_absolute() and path==path.resolve(),"physical absolute path")
    return path


def stamp(st):
    need(stat.S_ISREG(st.st_mode),"regular file required")
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def digest(path):
    before = stamp(physical(path).lstat())
    with path.open("rb") as f:
        result = sha256()
        while b := f.read(1<<20):
            result.update(b)
        need(stamp(os.fstat(f.fileno()))==before==stamp(path.lstat()),"file drift")
    return result.hexdigest()


def write(path,raw):
    with path.open("xb") as f:
        f.write(raw)


def encode(item):
    return (json.dumps(item,separators=(",",":"),sort_keys=True,allow_nan=False)+"\n").encode()


def save(path,value):
    write(path,encode(value))


def load(path):
    need(stamp(physical(path).lstat())[2]<=8<<20,"metadata cap")
    data = path.read_bytes()
    obj = json.loads(data)
    need(data==encode(obj),"noncanonical receipt")
    return obj


def manifest(folder,name):
    return "".join(digest(f)+"  "+f.name+"\n" for f in sorted(physical(folder).iterdir())
                   if f.name!=name).encode("ascii")


def verify(folder,pin,name=SEAL):
    need(digest(folder/name)==pin and (folder/name).read_bytes()==manifest(folder,name),
         "inventory "+name)


def close(folder,name=SEAL):
    body = manifest(folder,name)
    write(folder/name,body)
    return sha256(body).hexdigest()


@contextmanager
def immutable(paths):
    """Values are tuples of physical path, exact length or None, and expected digest."""
    with ExitStack() as stack:
        handles = []
        identities = set()
        for path,size,_ in paths.values():
            before = stamp(physical(path).lstat())
            need(before[:2] not in identities and
                 (before[2]==size if size is not None else 0<before[2]<=32<<20),"extent or alias")
            identities.add(before[:2])
            f = stack.enter_context(path.open("rb"))
            fcntl.flock(f,fcntl.LOCK_SH|fcntl.LOCK_NB)
            handles.append((f,path,before))

        def steady():
            for f,path,before in handles:
                need(stamp(os.fstat(f.fileno()))==before==stamp(path.lstat()),"immutable files")

        def check():
            steady()
            metadata = {}
            begin = time.monotonic_ns()
            for name,(path,size,mark) in paths.items():
                need(digest(path)==mark,"wrong "+name)
                st = path.stat()
                metadata[name] = [st.st_size,mark,512*st.st_blocks]
            steady()
            return dict(files=metadata,ns=time.monotonic_ns()-begin)

        yield steady,check


def observe(folder,key,argv,stdout,stderr,timeout,steady,stdin=None):
    """One trusted standalone process, with receipts retained on interruptions."""
    need(sys.platform=="darwin" and os.uname().machine=="arm64","Darwin arm64 acquisition")
    record = dict(budget_s=timeout,killed=False,started_ns=time.monotonic_ns())
    deadline = record["started_ns"]+timeout*NS
    process = None

    def limits():
        for kind,value in ((resource.RLIMIT_CPU,timeout),(resource.RLIMIT_CORE,0),
                           (resource.RLIMIT_FSIZE,320<<20)):
            resource.setrlimit(kind,(value,value))

    def reap(wait):
        pid,status,usage = os.wait4(process.pid,0 if wait else os.WNOHANG)
        if pid:
            process.returncode = os.waitstatus_to_exitcode(status)
            record.update(exit=process.returncode,peak_bytes=usage.ru_maxrss,
                          user_us=int(usage.ru_utime*10**6),system_us=int(usage.ru_stime*10**6),
                          minor=usage.ru_minflt,major=usage.ru_majflt)
        return bool(pid)

    try:
        steady()
        with ExitStack() as stack:
            output = stack.enter_context((folder/stdout).open("xb"))
            err = stack.enter_context((folder/stderr).open("xb"))
            src = subprocess.DEVNULL if stdin is None else stack.enter_context(stdin.open("rb"))
            process = subprocess.Popen(argv,stdin=src,stdout=output,stderr=err,cwd=folder,
                 env={"TZ":"UTC","LC_ALL":"C","PATH":"/usr/bin:/bin"},
                 preexec_fn=limits,start_new_session=True,close_fds=True)
            while not reap(False):
                steady()
                if time.monotonic_ns()>=deadline:
                    raise TimeoutError("worker deadline")
                disk = os.statvfs(folder)
                need(disk.f_frsize*disk.f_bavail>=1<<30,"disk floor")
                time.sleep(0.02)
            steady()
    finally:
        if process is not None and process.returncode is None:
            record["killed"] = True
            try:
                os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
            reap(True)
        record["ended_ns"] = time.monotonic_ns()
        save(folder/(key+".rc"),record)
    validate(record,timeout)
    return record


def validate(record,timeout):
    need(record["budget_s"]==timeout and not record["killed"] and record["exit"]==0 and
         0<record["ended_ns"]-record["started_ns"]<=timeout*NS and
         0<record["peak_bytes"]<=8<<30,"process acceptance")
    need(all(type(record[k]) is int and record[k]>=0 for k in
             ("minor","major","peak_bytes","user_us","system_us","started_ns","ended_ns","exit")),
         "process quantities")
