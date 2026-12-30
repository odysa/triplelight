"""Private, supervised worker. The run directory and HDT locks survive the parent."""
import os
from pathlib import Path
import resource
import shutil
import signal
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import meter
import identity as i
import spec as s
from strict import check, direct, load, save, stamp


def chain(plan, arm):
    folder = Path(plan["bin"])
    writer = folder/"coarse" if arm=="A" else Path(plan["fused"])
    producer = [folder/"hdt-pso", "--codemap-pipe", folder/"triplelight-import-hdt",
                plan["source"], "map", "6894095612", i.CODES, "6144", "9", "full"]
    return [("producer", producer), ("writer", [writer, str(i.ROWS), "image.coarse", str(i.BYTES)])]


def acquire(root, mark, label, parent, lock, source):
    check(label in s.ORDER and sys.platform=="darwin", "worker identity")
    root = direct(root)
    plan = load(root/"plan.json",mark)
    cell = direct(root/label)
    record, work = cell/"record", cell/"work"
    check(plan["output"]==str(root) and os.path.samestat(root.stat(),os.fstat(lock))
          and stamp(os.fstat(source))==plan["hdt"]
          and resource.getrlimit(resource.RLIMIT_FSIZE)==(i.BYTES,i.BYTES)
          and resource.getrlimit(resource.RLIMIT_CORE)==(0,0), "supervision or limits")
    check(record.is_dir() and work.is_dir() and not any(work.iterdir()) and not any(record.iterdir()),
          "fresh arm directories")
    stop = []
    for sig in (signal.SIGINT,signal.SIGHUP,signal.SIGTERM):
        signal.signal(sig,lambda signum,frame:stop.append(signum))

    def checkpoint():
        check(not stop and os.getppid()==parent, "interrupted or lost supervisor")

    checkpoint()
    free = shutil.disk_usage(work).free
    check(free>=s.MINIMUM, "worker reserve")
    arm = label[-1]
    commands = chain(plan,arm)
    save(record/"start.json",dict(plan=mark, label=label, free_B=free, file_limit=i.BYTES,
                                  commands=[[role,list(map(str,args))] for role,args in commands]))
    origin = meter.clock()
    meter.phase(arm,commands,work,record,origin,checkpoint)
    elapsed = meter.clock()-origin
    save(record/"construction.json",dict(wall_ns=elapsed))
    checkpoint()


if __name__=="__main__":
    acquire(*sys.argv[1:4],*map(int,sys.argv[4:7]))
