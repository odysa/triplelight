"""Darwin wait4, private process groups and deduplicated logical/allocated storage."""
import os
import shutil
import signal
import stat
import subprocess as sp
import time

from spec import DEADLINE, FLOOR, MEMORY as MAX_RSS, capacity, CELLS, STATS
from strict import packed as encode, check as need

clock = time.monotonic_ns
ROLES = ("dictionary", "producer", "writer", "importer")
KINDS = ("dictionary", "codes", "staged", "image", "metadata", "joint", "stats", "other")
COLUMNS = ("elapsed_ns", "rss_sum_B", "logical_B", "allocated_B", "free_B",
           *(k + "_rss_B" for k in ROLES),
           *(k + "_" + field for k in KINDS for field in ("logical_B","allocated_B")))
HEADER = "\t".join(COLUMNS) + "\n"
KINDS_BY_NAME = {"map/dictionary.unified":"dictionary", "map/codes.u64le":"codes",
                 "map/stream.json":"metadata", "map/codes.json":"metadata", "image.coarse":"image",
                 CELLS:"joint", STATS:"stats"}


def flush(directory):
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save(path, obj):
    with path.open("xb") as f:
        f.write(encode(obj))
        f.flush()
        os.fsync(f.fileno())


def disk(work):
    # Walk without following symlinks. The COARSE publish link may coexist
    # with its temporary name. A disappeared entry is a documented sample race.
    files = {}
    device = work.stat().st_dev

    def visit(folder):
        for p in folder.iterdir():
            try:
                s = p.lstat()
                need(s.st_dev == device, "unexpected mount")
                if stat.S_ISDIR(s.st_mode):
                    visit(p)
                    continue
                need(stat.S_ISREG(s.st_mode), "nonregular artifact")
                name = str(p.relative_to(work))
                kind = KINDS_BY_NAME.get(name, "other")
                if name.startswith(".rect-") and name.endswith(".tmp"):
                    kind = "staged"
                if s.st_ino not in files or kind in ("image", "joint", "stats"):
                    files[s.st_ino] = (kind, s.st_size, 512 * s.st_blocks)
            except FileNotFoundError:
                continue

    visit(work)
    values = {k:[0, 0] for k in KINDS}
    for kind, logical, allocated in files.values():
        values[kind][0] += logical
        values[kind][1] += allocated
    return {k + "_" + field: values[k][i] for k in KINDS
            for i, field in enumerate(("logical_B","allocated_B"))}


def parse_ps(raw, leaders, allow_importer):
    usage = {}
    seen = set()
    for line in raw.splitlines():
        if not line.strip():
            continue
        pid, parent, group, kib = map(int, line.split())
        need(pid > 0 and pid not in seen and kib >= 0 and group in leaders, "process identity")
        seen.add(pid)
        role = leaders[group]
        if pid != group:
            need(allow_importer and role == "producer" and parent == group, "unexpected child")
            role = "importer"
        need(role not in usage, "duplicate worker")
        usage[role] = kib * 1024
    return usage


def sample_ps(leaders, pipe):
    # Darwin ps -g selects process groups under UNIX2003, -x includes
    # workers with no terminal. Each direct worker leads its own new session.
    args = ["/bin/ps", "-x", "-g", ",".join(map(str, leaders)),
            "-o", "pid=", "-o", "ppid=", "-o", "pgid=", "-o", "rss="]
    result = sp.run(args, env={"LC_ALL":"C", "COMMAND_MODE":"unix2003"},
                    capture_output=True, check=False, timeout=5)
    need(result.returncode in (0,1) and not result.stderr, "ps error")
    return parse_ps(result.stdout, leaders, pipe)


def sample(work, elapsed, usage):
    row = disk(work)
    for field in ("logical_B", "allocated_B"):
        row[field] = sum(row[k + "_" + field] for k in KINDS)
    row.update({tag + "_rss_B": usage.get(tag, 0) for tag in ROLES})
    row.update(elapsed_ns=elapsed, rss_sum_B=sum(usage.values()), free_B=shutil.disk_usage(work).free)
    return row


def thresholds(row, arm):
    need(row["free_B"] >= FLOOR, "disk floor")
    need(row["rss_sum_B"] < MAX_RSS and row["logical_B"] <= capacity(arm), "resource ceiling")
    need(not row["codes_logical_B"] and not row["codes_allocated_B"], "spilled map")
    need(arm=="B" or not row["joint_logical_B"] and not row["stats_logical_B"], "control extra")


def launch(cmd, tag, work, record, stdin, last):
    env = dict(PATH="/usr/bin:/bin:/usr/sbin:/sbin", TMPDIR=str(work),
               RAYON_NUM_THREADS="1", LC_ALL="C")
    with (record / (tag + ".stderr")).open("xb") as err:
        opts = dict(stdin=stdin, stderr=err, cwd=work, env=env, start_new_session=True)
        if last:
            with (record / (tag + ".stdout")).open("xb") as out:
                return sp.Popen(cmd, stdout=out, **opts)
        return sp.Popen(cmd, stdout=sp.PIPE, **opts)


def terminate(pid):
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def reap(live, usage, start, wait=False):
    for pid, (name, proc) in list(live.items()):
        gone, status, r = os.wait4(pid, 0 if wait else os.WNOHANG)
        if gone:
            proc.returncode = os.waitstatus_to_exitcode(status)
            usage[name] = dict(exit=proc.returncode, rss_B=r.ru_maxrss, user_s=r.ru_utime,
                               sys_s=r.ru_stime, done_ns=clock()-start)
            del live[pid]
            if name == "producer" and proc.returncode != 0 and not wait:
                # A killed producer might have left its importer in the group.
                terminate(pid)


def phase(arm, chain, work, record, origin, checkpoint):
    label = "build"
    start = clock()
    live, usage = {}, {}
    complete = False
    print(label, "start", flush=True)
    try:
        stdin = sp.DEVNULL
        for i, (tag, cmd) in enumerate(chain):
            checkpoint()
            proc = launch(cmd, tag, work, record, stdin, i + 1 == len(chain))
            live[proc.pid] = tag, proc
            if stdin != sp.DEVNULL:
                stdin.close()
            stdin = proc.stdout
        with (record / (label + ".tsv")).open("x", encoding="ascii") as out:
            out.write(HEADER)

            def write(usage_now):
                row = sample(work, clock()-start, usage_now)
                out.write("\t".join(str(row[k]) for k in COLUMNS) + "\n")
                out.flush()
                thresholds(row, arm)
                checkpoint()
                need(clock()-origin <= DEADLINE, "wall deadline")

            while live:
                reap(live, usage, start)
                need(all(item["exit"] == 0 for item in usage.values()), "worker failure")
                if not live:
                    break
                observed = sample_ps({pid: t for pid, (t, _) in live.items()}, True)
                # If ps saw no direct worker, it must have exited between polls.
                if not all(t in observed for t, _ in live.values()):
                    reap(live, usage, start)
                    need(all(t in observed for t, _ in live.values()), "missing live worker")
                    need(all(item["exit"] == 0 for item in usage.values()), "worker failure")
                write(observed)
                if live:
                    time.sleep(0.18)
            flush(work / "map")
            flush(work)
            write({})
        complete = True
    finally:
        if not complete:
            for pid in live:
                terminate(pid)
            for _, proc in live.values():
                if proc.stdout is not None:
                    proc.stdout.close()
            reap(live, usage, start, wait=True)
        report = dict(begin_ns=start-origin, elapsed_ns=clock()-start, complete=complete, usage=usage)
        save(record / (label + ".json"), report)
        print(label, report, flush=True)
