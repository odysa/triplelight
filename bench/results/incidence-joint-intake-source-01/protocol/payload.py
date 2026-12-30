"""Authenticate complete files twice and reclaim only owned inodes."""
from collections import Counter
import hashlib
import os
from struct import Struct

import identity as i
from spec import CELLS, STATS, JOINT, JOINT_B, expected
from strict import MiB, check, direct, inspect, sha, stamp

HEADER = "frame edges objects row_classes col_classes cells pivot skipped visits bitmap counters workspace"
HEAD, CELL = Struct("<8sI"), Struct("<IIQ")
WORKSPACE = 2304 * MiB


def stats_rows(data):
    lines = data.decode("ascii").split("\n")
    check(lines.pop()=="" and lines and lines.pop(0)=="\t".join(HEADER.split()), "stats framing")
    for index, line in enumerate(lines):
        words = line.split("\t")
        check(all(0 < len(w) <= 20 and w.isdecimal() and w == str(int(w)) and int(w)<1<<64
                  for w in words), "stats unsigned integers")
        row = dict(zip(HEADER.split(), map(int, words), strict=True))
        check(row["frame"]==index, "stats order")
        yield row


def geometry(r, writer):
    n, g, k = r["edges"], r["objects"], r["cells"]
    x, y = r["row_classes"], r["col_classes"]
    check((r["frame"],n,g)==(writer["i"],writer["n"],writer["g"]), "stats geometry")
    check(0 < max(x,y) <= k <= min(n,x*y) and 0 < r["pivot"] <= g
          and 0 < r["skipped"] <= n and r["visits"] + r["skipped"] == n
          and (r["skipped"]==n if y==1 else r["skipped"]%r["pivot"]==0), "stats incidence")
    check(r["bitmap"]==8*((n+63)//64) and r["counters"]==4*x*y
          and 0 < r["workspace"] <= WORKSPACE, "stats memory")


def totals(stats, ledger):
    grand, peaks = Counter(), Counter()
    for row, writer in zip(stats_rows(stats), i.table(ledger, i.DIRECT, False), strict=True):
        geometry(row, writer)
        grand.update({k:row[k] for k in ("edges","objects","cells","skipped","visits")})
        peaks |= Counter({k:row[k] for k in ("row_classes","col_classes","cells","bitmap","counters","workspace")})
        grand["frames"] += 1
    check((grand["frames"],grand["edges"],grand["objects"])==(i.FRAMES,i.ROWS,369686747)
          and HEAD.size+CELL.size*(i.FRAMES+grand["cells"])==JOINT_B,"joint extent")
    return dict(totals=dict(grand), peaks=dict(peaks), size=len(stats), sha256=sha(stats))


def census(stream, rows, count):
    """Check occupied classes, omitted incidence and the exact pivot against the cells."""
    digest = hashlib.sha256()
    def take(n):
        data = stream.read(n)
        check(len(data)==n, "joint short read")
        digest.update(data)
        return data
    check(HEAD.unpack(take(HEAD.size))==(b"TLJDM001",count), "joint magic")
    for ordinal, row in zip(range(count), rows, strict=True):
        f, k, n = CELL.unpack(take(CELL.size))
        check((f,k,n)==(ordinal,row["cells"],row["edges"]) and 1<=k<=JOINT_B//CELL.size,
              "joint frame")
        left, right = Counter(), Counter()
        prev = (0,0)
        for d,e,m in CELL.iter_unpack(take(k*CELL.size)):
            check(d and e and m and prev<(d,e), "occupied class order")
            left[d] += m
            right[e] += m
            prev = d,e
        pivot = min(left,key=lambda d:(-left[d],d))
        skipped = n if len(right)==1 else left[pivot]
        check(len(left)==row["row_classes"] and len(right)==row["col_classes"] and sum(left.values())==n
              and all(v%degree==0 for side in (left,right) for degree,v in side.items())
              and sum(v//degree for degree,v in right.items())==row["objects"]
              and pivot==row["pivot"] and skipped==row["skipped"], "class masses or skipped incidence")
    check(stream.read(1)==b"", "joint suffix")
    return digest.hexdigest()


def check_joint(path, stats):
    direct(path)
    before = stamp(path.lstat())
    check(before[2]==JOINT_B, "joint size")
    with path.open("rb") as stream:
        check(stamp(os.fstat(stream.fileno()))==before and census(stream,stats_rows(stats),i.FRAMES)==JOINT
              and stamp(os.fstat(stream.fileno()))==before==stamp(path.lstat()), "joint content")



def layout(work, arm):
    direct(work)
    names = {"image.coarse", "map"}
    if arm=="B":
        names.update((STATS,CELLS))
    sub = direct(work/"map")
    check({p.name for p in work.iterdir()}==names
          and {p.name for p in sub.iterdir()}=={"dictionary.unified","stream.json"}, "payload inventory")
    st = work.lstat()
    check(st.st_dev==sub.lstat().st_dev==work.parent.lstat().st_dev, "mount inside trial")
    return {name:[p.lstat().st_dev,p.lstat().st_ino] for name,p in ((".",work),("map",sub))}


def hash_again(path, identity, wanted):
    digest = hashlib.sha256()
    fd = os.open(path,os.O_NOFOLLOW|os.O_RDONLY|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        check(stamp(os.fstat(fd))==identity, "payload inode")
        while block:=stream.read(4*MiB):
            digest.update(block)
        check(stamp(os.fstat(fd))==identity==stamp(path.lstat()) and digest.hexdigest()==wanted,
              "independent rehash")


def verify_files(work, arm, stats):
    dirs = layout(work, arm)
    specs = expected(arm)
    if arm=="B":
        specs[STATS] = [len(stats),sha(stats)]
    identities = {}
    for name,(size,token) in specs.items():
        before = inspect(work/name,size,token)
        check(before[0]==dirs["."][0] and before[2]==size and before[-1]==1, "size or aliases")
        identities[name]=before
    for name,(_,token) in specs.items():
        path = work/name
        if name==CELLS:
            check_joint(path,stats)
        else:
            hash_again(path,identities[name],token)
        check(stamp(path.lstat())==identities[name], "unstable payload")
    check(layout(work,arm)==dirs, "payload directory changed")
    return dict(directories=dirs, files=identities, verified=specs)


def reclaim(work,arm,proof):
    """Only after independent verification in this process. No recursive deletion."""
    check(layout(work,arm)==proof["directories"], "replacement work directory")
    names = set(expected(arm)) | ({STATS} if arm=="B" else set())
    check(names==proof["files"].keys() and all(stamp((work/k).lstat())==proof["files"][k] for k in names),
          "unexpected payload change")
    flags = os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW
    parent = os.open(work.parent,flags)
    try:
        top = os.open(work.name, flags,dir_fd=parent)
        try:
            sub = os.open("map",flags,dir_fd=top)
            try:
                for key,fd in ((".",top),("map",sub)):
                    s = os.fstat(fd)
                    check([s.st_dev,s.st_ino]==proof["directories"][key], "directory identity")
                for name in sorted(names):
                    fd = sub if name.startswith("map/") else top
                    leaf = name.split("/")[-1]
                    check(stamp(os.stat(leaf,dir_fd=fd,follow_symlinks=False))==proof["files"][name],
                          "payload identity at removal")
                    os.unlink(leaf,dir_fd=fd)
                os.fsync(sub)
            finally:
                os.close(sub)
            os.rmdir("map",dir_fd=top)
            os.fsync(top)
        finally:
            os.close(top)
        os.rmdir(work.name,dir_fd=parent)
        os.fsync(parent)
    finally:
        os.close(parent)
