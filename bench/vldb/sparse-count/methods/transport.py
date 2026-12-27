"""Child process guard and replay of binding and loopback responses."""
import base64
import hashlib
import os
import shutil
import signal
import subprocess
import time

import protocol as c


def write(path, data):
    with path.open("xb") as f:
        f.write(c.canonical(data))


def admission(folder, initial):
    free=shutil.disk_usage(folder).free
    c.require(free>=c.STOP_FREE and initial-free<c.VOLUME_LOSS,"sampled scratch stop")
    return free


def stage(mode,api,slot,path,work,initial,deadline,pin):
    env=dict(PATH="/usr/bin:/bin:/usr/sbin:/sbin",LANG="en_US.UTF-8",HOME=str(work),
             TMPDIR=str(work),RAYON_NUM_THREADS=str(c.THREADS),SPARSE_ADMISSION=pin)
    argv=[c.PY,"-IBS",c.HERE/"worker.py",mode,api,str(slot),path,work]
    low=admission(path,initial)
    with (path/(mode+".log")).open("xb") as log:
        start=time.monotonic_ns()
        proc=subprocess.Popen(argv,cwd=work,stdin=subprocess.DEVNULL,stdout=log,
                              stderr=log,env=env,start_new_session=True)
        try:
            while True:
                c.require(time.monotonic()<deadline,"cycle deadline")
                low=min(low,admission(path,initial))
                try:
                    rc=proc.wait(timeout=.05)
                    break
                except subprocess.TimeoutExpired:
                    continue
        except BaseException:
            try:
                os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
            raise
    low=min(low,admission(path,initial))
    return dict(mode=mode,start=start,end=time.monotonic_ns(),rc=rc,low_free=low)


def samples(body,labels,answers,life):
    # The schedule and reference are external to the retained engine replies.
    wanted=[(-1,"gate")]+[(p,q) for p in (0,1) for q in labels]
    if body and not body.endswith(b"\n"):
        c.require(life is None,"unterminated completed log")
        body=body[:body.rfind(b"\n")+1]
    rows=body.splitlines()
    c.require(len(rows)<=len(wanted),"extra call")
    times=[[],[]]
    good=bad=0
    prev=life["ready"] if life else 0
    gate="ungraded"
    for line,(phase,q) in zip(rows,wanted):
        r=c.decode(line)
        c.require((r["sample"],r["label"])==(phase,q), "changed call order")
        c.require(type(r["start"]) is type(r["end"]) is int and prev<=r["start"]<r["end"],"clock")
        prev=r["end"]
        raw=base64.b64decode(r["body"],validate=True)
        c.require(hashlib.sha256(raw).hexdigest()==r["wire"],"changed wire bytes")
        try:
            c.exact(raw,answers[q])
            ok=True
        except (ValueError,TypeError):
            ok=False
        if phase<0:
            gate="matched" if ok else "different"
        elif not ok:
            bad+=1
        else:
            good+=1
            times[phase].append(r["end"]-r["start"])
    if life:
        c.require(life["start"]<=life["ready"]<=prev<=life["end"],"lifecycle clock")
    return dict(gate=gate,matched=good,different=bad,ungraded=30-good-bad),times


def closed(api,life,stages,initial):
    c.require([s["mode"] for s in stages]==["create","measure"],"worker stages")
    for s in stages:
        c.require(s["rc"]==0 and s["start"]<s["end"],"process status")
        c.require(s["low_free"]>=c.STOP_FREE and initial-s["low_free"]<c.VOLUME_LOSS,"space")
    c.require(stages[0]["end"]<=stages[1]["start"]<=life["start"]<=life["end"]<=stages[1]["end"],
              "worker intervals")
    c.require(stages[1]["end"]-stages[0]["start"]<=c.DEADLINE*10**9,"elapsed cap")
    if api=="http":
        c.require(life["listener_verified"] is True and life["exit"] in (0,-signal.SIGTERM)
                  and life["pid"]>0 and 0<life["port"]<65536,"server exit")
