"""A frozen pair of physically independent, read-only graph inventories."""
from contextlib import contextmanager, ExitStack
import fcntl
import hashlib
import os
from pathlib import Path
import re
import stat
import struct

N = 1253567798
SEG_BYTES = 8004449712
DICT = "dictionary.unified"
SEG = "graph.seg"
LAYOUTS = ("v5","seg")


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def direct(path, *, fresh=False):
    root = Path(path).absolute()
    require(".." not in root.parts and root.resolve(strict=not fresh)==root,"ambiguous or linked path")
    return root


def stamp(path):
    path = direct(path)
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode),"not a regular file")
    return identity(st)


def identity(st):
    return [st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_mode,st.st_nlink]


def layout(arm):
    return "seg" if arm.startswith("inc_") else "v5"


def policy(arm):
    return "weighted-sparse" if arm=="inc_sparse" else arm.removeprefix("inc_")


def selected(plan,job):
    return plan["stores"][layout(job["arm"])]


def manifest(base,seg_sha,seg_bytes,dict_sha,dict_bytes=None,triples=N):
    require(type(triples) is int and triples==base["triples"]==N,"external census")
    require(type(seg_bytes) is int and seg_bytes==SEG_BYTES,"numeric segment length")
    require(type(seg_sha) is str and re.fullmatch("[0-9a-f]{64}",seg_sha)
            and seg_sha not in base["sha256"].values(),"independent segment digest")
    size = base["bytes"][DICT]
    require(dict_sha==base["sha256"][DICT] and (dict_bytes is None or
            (type(dict_bytes) is int and dict_bytes==size)),"dictionary identity")
    return dict(triples=N,v5={k:base[k] for k in ("sha256","bytes")},
                seg={"sha256":{SEG:seg_sha,DICT:dict_sha},"bytes":{SEG:seg_bytes,DICT:size}})


def verify_manifest(base,images):
    seg = images["seg"]
    expected = manifest(base,seg["sha256"][SEG],seg["bytes"][SEG],
                        seg["sha256"][DICT],seg["bytes"][DICT],images["triples"])
    require(images==expected,"inventory mismatch")


def inventory(paths,images):
    require(set(paths)==set(LAYOUTS),"missing layout")
    records,seen = {},set()
    for backend in LAYOUTS:
        root = direct(paths[backend])
        require(root.is_dir(),"missing store")
        ident = identity(root.lstat())
        require(tuple(ident[:2]) not in seen,"duplicate store root")
        seen.add(tuple(ident[:2]))
        image = images[backend]
        require({x.name for x in root.iterdir()}==image["sha256"].keys()==image["bytes"].keys(),
                "unexpected inventory in "+backend)
        records[backend] = dict(directory=ident,files={})
        for name,size in sorted(image["bytes"].items()):
            meta = stamp(root/name)
            require(meta[2]==size,"unexpected length for "+name)
            ref = tuple(meta[:2])
            require(ref not in seen,"aliased file within or between layouts")
            seen.add(ref)
            records[backend]["files"][name] = meta
    return records


def check_segment(file,length):
    # Independent TLSEG001 footer and extent census. The externally pinned
    # content digest binds the payload itself.
    file.seek(length-32)
    magic,parts,rows,start = struct.unpack("<8sQQQ",file.read(32))
    require(magic==b"TLSEG001" and 1<=parts<=rows==N and length-start==32*(parts+1),"bad SEG footer")
    file.seek(start)
    previous,total,tail = -1,0,0
    for i in range(parts):
        pred,count,offset,size = struct.unpack("<QQQQ",file.read(32))
        require(previous<pred and 1<=count<=rows-total and offset==tail and size%8==0
                and 248<=size<=248+40*count and size<=start-tail,"bad SEG extent")
        previous = pred
        total += count
        tail += size
    require(tail==start and total==rows,"bad SEG totals")


@contextmanager
def snapshot(paths,images,expected=None,full=False):
    """Hold advisory locks on all files. Only freeze and close read their contents."""
    with ExitStack() as stack:
        first = inventory(paths,images)
        require(expected is None or first==expected,"store changed")
        handles = {}
        for backend in LAYOUTS:
            for name,st in first[backend]["files"].items():
                path = Path(paths[backend])/name
                flags = os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC|os.O_NONBLOCK
                handle = stack.enter_context(os.fdopen(os.open(path,flags),"rb"))
                fcntl.flock(handle,fcntl.LOCK_SH|fcntl.LOCK_NB)
                require(identity(os.fstat(handle.fileno()))==st,"lock identity drift")
                handles[backend,name] = handle
        if full:
            for (backend,name),file in handles.items():
                require(hashlib.file_digest(file,"sha256").hexdigest()==images[backend]["sha256"][name],
                        "content mismatch "+backend+" "+name)
            pso = handles["v5","pso"]
            pso.seek(0)
            require(pso.read(24)==struct.pack("<8sQQ",b"RDFIDX05",N,256),"bad V5 census")
            check_segment(handles["seg",SEG],images["seg"]["bytes"][SEG])
        require(inventory(paths,images)==first,"input drift")
        try:
            yield first
        finally:
            require(inventory(paths,images)==first,"store changed inside lock")
