"""Native capture and grading. Offsets are local to one Rust worker."""
import os
import selectors
import signal
import subprocess
import time

import protocol as c
import transport as legacy

CAPTURE_LIMIT = 32 * (c.BODY + 128)


class Replies:
    def __init__(self, job, counts):
        self.order = [(-1, "gate")] + [(p,q) for p in (0,1) for q in job["labels"]]
        self.counts = counts
        self.buf = bytearray()
        self.ready = self.done = self.last = None
        self.next = self.wrong = 0
        self.times = [[], []]
        self.gate = "ungraded"

    def feed(self, data):
        self.buf.extend(data)
        while self.buf:
            c.require(self.done is None, "trailing native data")
            end = self.buf.find(b"\n")
            if end < 0:
                c.require(len(self.buf) < 128, "unterminated native header")
                break
            c.require(0 < end < 128, "native header too long")
            kind, *args = bytes(self.buf[:end]).split(b" ")
            c.require(all(v.isdigit() and len(v) <= 20 and str(int(v)).encode() == v for v in args),
                      "noncanonical integer")
            fields = [int(v) for v in args]
            if self.ready is None:
                c.require(kind == b"ready" and len(fields) == 1, "expected ready")
                self.ready = self.last = fields[0]
                del self.buf[:end+1]
            elif self.next == len(self.order):
                c.require(kind == b"closed" and len(fields) == 1 and self.last <= fields[0],
                          "expected close after final answer")
                self.done = fields[0]
                del self.buf[:end+1]
            else:
                c.require(kind == b"reply" and len(fields) == 4, "expected reply")
                idx,start,stop,n = fields
                c.require(idx == self.next and self.last <= start < stop, "native call order or clock")
                c.require(0 < n <= c.BODY, "native body length")
                boundary = end + 1 + n
                if len(self.buf) <= boundary:
                    break
                c.require(self.buf[boundary] == 10, "body framing")
                body = bytes(self.buf[end+1:boundary])
                del self.buf[:boundary+1]
                phase, label = self.order[idx]
                try:
                    c.exact(body, self.counts[label])
                except (ValueError, TypeError) as exc:
                    if phase < 0:
                        self.gate = "different"
                    else:
                        self.wrong += 1
                    raise ValueError(f"{label} at position {idx} failed Jena verification") from exc
                if phase < 0:
                    self.gate = "matched"
                else:
                    self.times[phase].append(stop - start)
                self.last = stop
                self.next += 1

    def finish(self, span):
        c.require(self.gate == "matched" and self.next == 31 and self.done is not None and not self.buf,
                  "unclosed native transcript")
        c.require(self.done <= span, "native clock exceeds process interval")

    def grades(self):
        passed = sum(map(len, self.times))
        return dict(gate=self.gate, matched=passed, different=self.wrong,
                    ungraded=30-passed-self.wrong)


def measure(exe,job,counts,folder,work,initial,deadline):
    # The trusted Python parent issues one byte only after an exact answer.
    argv = [exe, work/"db", c.COUNT] + [c.FIX/(label+".rq") for label in job["labels"]]
    env = dict(PATH="/usr/bin:/bin:/usr/sbin:/sbin", HOME=str(work), TMPDIR=str(work),
               LANG="en_US.UTF-8", RAYON_NUM_THREADS=str(c.THREADS))
    channel = Replies(job, counts)
    low = legacy.admission(folder,initial)
    with (folder/"measure.log").open("xb") as err, (folder/"replies.bin").open("xb") as raw:
        start=time.monotonic_ns()
        with subprocess.Popen(argv,cwd=work,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=err,start_new_session=True,bufsize=0) as proc:
            try:
                with selectors.DefaultSelector() as poll:
                    poll.register(proc.stdout, selectors.EVENT_READ)
                    while True:
                        c.require(time.monotonic()<deadline, "cycle deadline")
                        low=min(low,legacy.admission(folder,initial))
                        if not poll.select(.05):
                            continue
                        data=os.read(proc.stdout.fileno(),c.BODY+256)
                        if not data:
                            break
                        raw.write(data)
                        raw.flush()
                        c.require(raw.tell()<=CAPTURE_LIMIT,"capture limit")
                        before=channel.next
                        channel.feed(data)
                        if channel.next>before:
                            c.require(channel.next==before+1 and not channel.buf and channel.done is None,
                                      "unacknowledged response")
                            c.require(proc.stdin.write(b"+")==1, "incomplete acknowledgment")
                rc=proc.wait(timeout=max(0,deadline-time.monotonic()))
            except BaseException:
                if proc.poll() is None:
                    try:
                        os.killpg(proc.pid,signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    proc.wait()
                raise
        end=time.monotonic_ns()
    low=min(low,legacy.admission(folder,initial))
    channel.finish(end-start)
    return dict(mode="measure",start=start,end=end,rc=rc,low_free=low)


def check_stages(stages,session,previous):
    c.require([s["mode"] for s in stages]==["create","measure"], "two stages required")
    for stage in stages:
        c.require(stage["rc"]==0 and previous<=stage["start"]<stage["end"],"native stage interval")
        c.require(stage["low_free"]>=c.STOP_FREE and
                  session["initial"]-stage["low_free"]<c.VOLUME_LOSS,"space budget")
        previous=stage["end"]
    c.require(previous-stages[0]["start"]<=c.DEADLINE*10**9,"native cycle cap")
    return previous
