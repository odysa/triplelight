"""Replay 24 malformed controls against the ordered list workers."""

import argparse
from pathlib import Path
import subprocess
import tempfile

from evidence import require
from root_check import keys


def replay(builder, driver, joint, direct=False, stream_owners=False, packed=False, leaves=False, slab=False):
    rows = sorted({(i,p,(i*11+j)%67) for i in range(701) for p in (1,21) for j in range(3)})
    n = len(rows)
    env = dict(TL_SUCCINCT_SWEEP="all", TL_SUCCINCT_FORK_SCAN="merge",
               TL_SUCCINCT_WIDE="pages", TL_SUCCINCT_SWEEP_MIB="8",
               TL_SUCCINCT_SELECT="table", TL_SUCCINCT_MONOTONE="64")
    if joint:
        env.update(TL_SUCCINCT_MONOTONE_SUBTREE="once", TL_SUCCINCT_MONOTONE_ARENA="fit")
    if slab:
        env.update(TL_SUCCINCT_MONOTONE_DIRECTORY="slab")
    if leaves or slab:
        env.update(TL_SUCCINCT_MONOTONE_CENSUS="leaves")
    if direct or stream_owners or packed or leaves or slab:
        owner = "direct" if direct else "stream" if stream_owners else "packed"
        env.update(TL_SUCCINCT_MONOTONE_FRONTIER="split", TL_SUCCINCT_MONOTONE_OWNERS=owner)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        image, spo = root/"image", root/"spo"
        spo.write_bytes(keys(rows))
        pos = keys(sorted((p,o,s) for s,p,o in rows))
        build = subprocess.run([builder,"build",str(n),"701","64","-",spo,image],
                               input=pos,env={},capture_output=True,check=True)
        print(build.stdout)
        for p in ("all","1"):
            target = sorted((o,k,s) for s,k,o in rows if p == "all" or str(k) == p)
            tape = keys((s,k,o) for o,k,s in target)
            total = len(target)
            args = [image,str(n),str(16<<20),p,str(total),"0,64,1024",f"1,124,{total}","proof"]
            result = subprocess.run([driver,*args],env=env,input=tape,capture_output=True,check=True)
            print(p,result.stdout.splitlines()[-1])
            failures = [(args,tape+b"0"),(args,tape[:-1]),(args,tape[:24]+tape[:-24]),
                        (args,tape[24:48]+tape[:24]+tape[48:])]
            for i,x in [(1,"0"),(2,"200"),(3,"71"),(4,"0"),(5,"0,0"),
                        (5,"1,4294967296"),(6,"0"),(7,"oops")]:
                patch = list(args)
                patch[i] = x
                failures.append((patch,tape))
            for bad,data in failures:
                result = subprocess.run([driver,*bad],env=env,input=data,capture_output=True)
                require(result.returncode == 1 and not result.stdout and
                        result.stderr.startswith(b"Error:"),result)
                print("refused",p,result.stderr.decode(errors="replace").strip().splitlines()[0])
            print(len(failures),"rejections")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stream",type=Path,required=True)
    parser.add_argument("--driver",type=Path,required=True)
    parser.add_argument("--joint",action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--direct",action="store_true")
    mode.add_argument("--stream-owners",action="store_true")
    mode.add_argument("--packed",action="store_true")
    mode.add_argument("--leaves",action="store_true")
    mode.add_argument("--slab",action="store_true")
    options = parser.parse_args()
    replay(options.stream,options.driver,options.joint,options.direct,options.stream_owners,options.packed,
           options.leaves,options.slab)
