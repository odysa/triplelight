"""Darwin admission, exclusive input and destination locks, and independent watchdog."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import resource
import shutil
import signal
import subprocess
import sys
from time import monotonic_ns

import identity as i
import proofreader
import spec as s
from strict import MiB, ROOT, check, direct, index, inspect, pin, read, save, sha, stamp


def machine():
    check(sys.platform=="darwin","Darwin acquisition only")
    boot = subprocess.check_output(["/usr/sbin/sysctl","-n","kern.bootsessionuuid"],
                                   stdin=subprocess.DEVNULL,env={"LC_ALL":"C"},timeout=5)
    check(re.fullmatch(rb"[0-9A-Fa-f-]{36}\n",boot),"missing boot marker")
    return dict(boot=sha(boot),machine=os.uname().machine,kernel=os.uname().release,
                cpu_count=os.cpu_count(),python=sys.version.split()[0])


def source_check(token):
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,"require -IBS")
    index(ROOT,"SHA256SUMS",token,MiB)


def originals(guard, prior):
    # stage.sh leaves parent.check outside its declared source inventory.
    raw = read(guard/"SHA256SUMS",s.GUARD)
    for line in raw.decode("ascii").splitlines():
        token,name = line.split("  ")
        inspect(direct(guard/name),8*MiB,token)
    driver = guard/"driver"
    index(driver,"SHA256SUMS",s.DRIVER,4*MiB)
    check(i.known(driver)==s.KNOWN and i.approved(prior,guard/"src/plan.tsv")==s.AUTH,
          "prior layout or full order evidence")


def tools(folder, fused, fpin):
    names = proofreader.programs(read(folder/"SHA256SUMS"),s.BIN)
    check(index(folder,"SHA256SUMS",s.BIN,128*MiB)==names, "control programs")
    check(all(os.access(folder/k,os.X_OK) for k in names) and os.access(fused,os.X_OK),
          "non-executable program")
    inspect(fused,128*MiB,pin(fpin))
    return names


def reserve(path):
    free = shutil.disk_usage(path).free
    check(free>=s.MINIMUM, "need 12 GiB free before a fresh arm")
    return free


def enroll(args):
    root = direct(args.out,True)
    paths = {k:direct(getattr(args,k)) for k in ("guard","prior","bin","source","fused")}
    check(not any(root.is_relative_to(p) for p in (*paths.values(),ROOT)), "output inside input")
    check(args.bin_sha==s.BIN, "control manifest")
    stamp0 = stamp(paths["source"].lstat())
    check(stamp0[2]==i.HDT_B, "HDT length")
    originals(paths["guard"],paths["prior"])
    names = tools(paths["bin"],paths["fused"],args.fused_sha)
    return dict(kit=args.kit, host=machine(), output=str(root), hdt=stamp0,
                **{k:str(v) for k,v in paths.items()}, free_B=reserve(root.parent),
                programs=names, fused_sha=args.fused_sha, spec=s.protocol(names,args.fused_sha))


@contextmanager
def locked(root,plan):
    check(str(root)==plan["output"] and not root.stat().st_mode&0o077,"private acquisition root")
    fd = os.open(root,os.O_DIRECTORY|os.O_RDONLY|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        source = direct(plan["source"])
        with source.open("rb") as hdt:
            fcntl.flock(hdt,fcntl.LOCK_EX|fcntl.LOCK_NB)
            def again():
                check(stamp(os.fstat(hdt.fileno()))==stamp(source.lstat())==plan["hdt"],"HDT changed")
                check(os.path.samestat(root.lstat(),os.fstat(fd)) and machine()==plan["host"],"host drift")
                source_check(plan["kit"])
                check(tools(direct(plan["bin"]),direct(plan["fused"]),plan["fused_sha"])==plan["programs"],
                      "binary change")
            again()
            yield (fd,hdt.fileno()),again
    finally:
        os.close(fd)


def guard(root, label, mark, locks):
    cell = root/label
    soft,hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    check(all(v==resource.RLIM_INFINITY or v>=i.BYTES for v in (soft,hard)),"inherited file cap")
    resource.setrlimit(resource.RLIMIT_FSIZE,(i.BYTES,i.BYTES))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    command = [sys.executable,"-IBS","-Werror",str(ROOT/"worker.py"),str(root),mark,label,
               str(os.getpid()),*map(str,locks)]
    stop = []
    def halt(number,frame):
        stop.append(number)
    old = {sig:signal.signal(sig,halt) for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP)}
    try:
        with (cell/"stdout").open("xb") as out,(cell/"stderr").open("xb") as err, \
             (cell/"disk.tsv").open("x",encoding="ascii") as trace:
            trace.write("elapsed_ns\tfree_B\n")
            start = monotonic_ns()
            proc = subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=out,stderr=err,
                                    start_new_session=True,pass_fds=locks,cwd=root,
                                    env=dict(PATH="/usr/bin:/bin:/usr/sbin:/sbin",LC_ALL="C",TMPDIR=str(cell)))
            try:
                while True:
                    free = shutil.disk_usage(root).free
                    elapsed = monotonic_ns()-start
                    trace.write(f"{elapsed}\t{free}\n")
                    trace.flush()
                    check(not stop and free>=s.OUTER and elapsed<=s.LIMITS["outer_deadline_ns"],
                          "watchdog interruption, disk floor or deadline")
                    if proc.poll() is not None:
                        break
                    try:
                        proc.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if proc.poll() is None:
                    proc.terminate()
                status = proc.wait()
                save(cell/"exit.json",dict(code=status,signals=stop,limit_B=i.BYTES))
            check(status==0 and not stop,"worker refusal")
    finally:
        for sig,handler in old.items():
            signal.signal(sig,handler)
