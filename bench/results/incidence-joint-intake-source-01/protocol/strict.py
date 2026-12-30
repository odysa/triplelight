"""Strict storage, receipt and identity checks. No shell commands."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat

MiB = 1 << 20
GiB = 1 << 30
ROOT = Path(__file__).resolve().parent


def check(value, explanation):
    if not value:
        raise ValueError(explanation)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pin(value):
    check(isinstance(value,str) and re.fullmatch("[0-9a-f]{64}",value), "digest syntax")
    return value


def direct(path, fresh=False):
    path = Path(path).absolute()
    check(".." not in path.parts and path.resolve(strict=not fresh)==path,"noncanonical path")
    if fresh:
        check(not os.path.lexists(path) and path.parent.is_dir(),"existing or inaccessible output")
    return path


def stamp(st):
    check(stat.S_ISREG(st.st_mode),"nonregular file")
    return [st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_nlink]


def inspect(path,limit,expected=None,collect=False):
    before = stamp(path.lstat())
    check(before[2]<=limit,"object too large: "+path.name)
    fd = os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        check(stamp(os.fstat(fd))==before,"file replaced")
        if collect:
            result = stream.read(limit+1)
            digest = sha(result)
        else:
            digest = hashlib.file_digest(stream,"sha256").hexdigest()
            result = before
        check(stamp(os.fstat(fd))==stamp(path.lstat())==before,"unstable file")
    check(expected is None or digest==pin(expected),"digest drift: "+path.name)
    return result


def read(path,expected=None,limit=2*MiB):
    return inspect(path,limit,expected,True)


def packed(value):
    return (json.dumps(value,sort_keys=True,allow_nan=False,separators=(",",":"))+"\n").encode()


def parse(raw):
    def unique(items):
        check(len(items)==len(dict(items)),"duplicate key")
        return dict(items)
    value = json.loads(raw,object_pairs_hook=unique)
    packed(value)
    return value


def load(path,expected=None):
    data = read(path,expected)
    value = parse(data)
    check(packed(value)==data,"noncanonical record")
    return value


def save(path,value):
    raw = packed(value)
    with path.open("xb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    fd = os.open(path.parent,os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return sha(raw)


def index(root,filename,expected,limit):
    manifest = read(root/filename,expected)
    names = {}
    for line in manifest.decode("ascii").splitlines():
        digest,name = line.split("  ")
        name = name.removeprefix("./")
        check(re.fullmatch("[A-Za-z0-9._/-]+",name) and not ({"",".",".."} & set(name.split("/")))
              and name not in names and name!=filename,"unsafe or duplicate manifest entry")
        names[name] = pin(digest)
    check(manifest.endswith(b"\n") and names,"manifest framing")
    entries = list(root.rglob("*"))
    check(not any(p.is_symlink() for p in entries) and
          {str(p.relative_to(root)) for p in entries if not p.is_dir()}==set(names)|{filename},
          "directory inventory")
    for name,digest in names.items():
        inspect(root/name,limit,digest)
    return names
