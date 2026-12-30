"""Restore the byte-identical page study and the pinned companion margin code."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
import sys

ROOT=Path(__file__).resolve().parent
MARGIN=ROOT.parent/"incidence-margin-source-01"
MARGIN_PIN="489a8931d42adaee22d3b00502078e517948a4aba006cc7a0fa52c83da6a1e87"
HIST="d9a338550cffbf441822f097c7f91602459bb137a2cb20d1aa84f9900e510413"
EXEC="b8ea8ca936087a8af0074ee98199ffb1b4ada17055171183390aade209c720e5"
RELEASE="b9f7c4414161da4bf3974724de79799625fb531a446ca1302eec72a683108fb7"
KIT="0584e163493e513eee6dacd40e9271135917be6d70e3000d5460d2d6773239a3"
RUST="70deff9e77355e70aca2c67df63e04e9009302d3b386f455eac1d72d8a49de69"
SHARED={"lookup.rs":"exec","policy.rs":"exec","margins.rs":"hist"}
SEAL="SHA256SUMS"
MAX=32<<20


def need(ok,why):
    if not ok:
        raise ValueError(why)


def pin(s):
    need(type(s) is str and re.fullmatch("[0-9a-f]{64}",s),"SHA-256 syntax")
    return s


def sha(b):
    return sha256(b).hexdigest()


def physical(p):
    need(p.is_absolute() and p.resolve()==p,"physical absolute path required")
    return p


def read(p,cap=MAX):
    st=physical(p).lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_size<=cap,"unsafe or oversized input")
    raw=p.read_bytes()
    end=p.lstat()
    need((st.st_dev,st.st_ino,st.st_mtime_ns,st.st_ctime_ns,st.st_size)==
         (end.st_dev,end.st_ino,end.st_mtime_ns,end.st_ctime_ns,len(raw)),"input changed")
    return raw


def write(p,b):
    with physical(p).open("xb") as f:
        f.write(b)


def manifest(data):
    return "".join(f"{sha(data[name])}  {name}\n" for name in sorted(data)).encode("ascii")


def names(blob,expected):
    need(sha(blob)==pin(expected) and blob.endswith(b"\n"),"inventory commitment")
    out={}
    for raw in blob.decode("ascii").split("\n")[:-1]:
        mark,key=raw.split("  ")
        need(key not in out and all(re.fullmatch("[A-Za-z0-9_][A-Za-z0-9_.-]*",p)
                                    for p in key.split("/")),"unsafe source name")
        out[key]=pin(mark)
    return out


def closed(folder,roster):
    children={}
    for name in roster:
        p=Path(name)
        for parent in p.parents:
            children.setdefault(parent,set()).add(p.parts[len(parent.parts)])
    for parent,allowed in children.items():
        need({p.name for p in physical(folder/parent).iterdir()}==allowed,"unexpected member")


def verified(folder,expected,seal=SEAL):
    blob=read(folder/seal,1<<20)
    roster=names(blob,expected)
    need(seal not in roster,"self registration")
    closed(folder,set(roster)|{seal})
    out={}
    for key,mark in roster.items():
        data=read(folder/key)
        need(sha(data)==mark,"member drift "+key)
        out[key]=data
    need(manifest(out)==blob,"inventory ordering")
    return out


def nested(files,prefix,inventory,expected):
    claims=names(files[prefix+inventory],expected)
    for key,mark in claims.items():
        need(sha(files[prefix+key])==mark,"dependency mismatch "+prefix+key)
    return claims


def reconstruct(margin,page):
    out={k:b for k,b in margin.items() if k.startswith(
        ("marginreal1264/","margin1261/","supporttruth1179/","marginaudit1262/"))}
    for name in ("gate.py", "tests.py"):
        path = "marginreal1264/exec/" + name
        need(path not in out and path + ".in" in out, "missing source template")
        out[path] = out.pop(path + ".in") + b"\n"
    for key,digest in (("exec",EXEC),("hist",HIST)):
        nested(out,"marginreal1264/"+key+"/",SEAL,digest)
    prefix="pageexec1281/"
    src=prefix+"src/"
    out.update({k:b for k,b in page.items() if k.startswith(prefix)})
    tails={'corner_qa.py': 1, 'src/replay.py': 1, 'src/tests.py': 1, 'src/trial.py': 1}
    for name, count in tails.items():
        path = prefix + name
        need(path not in out and path + ".in" in out, "missing page template")
        out[path] = out.pop(path + ".in") + b"\n" * count
    for name,area in SHARED.items():
        need(src+name not in out,"duplicate shared file")
        out[src+name]=out["marginreal1264/"+area+"/"+name]
    nested(out,prefix,"RELEASE.sha256",RELEASE)
    members=nested(out,src,SEAL,KIT)
    rust=nested(out,src,"SOURCE.sha256",RUST)
    need({k for k in members if k.endswith(".rs")}==set(rust),"native inventory")
    need({k[len(src):] for k in out if k.startswith(src)}==set(members)|{SEAL},"page inventory")
    return out


def restore(commit,margin,folder=None):
    files=reconstruct(verified(margin,MARGIN_PIN),verified(ROOT,commit))
    if folder is not None:
        need(not any(physical(folder).is_relative_to(p) for p in (ROOT,margin)),"separate output")
        folder.mkdir(mode=0o700)
        for name,data in files.items():
            p=folder/name
            p.parent.mkdir(parents=True,exist_ok=True)
            write(p,data)
            need(read(p)==data,"restore readback")
        closed(folder,files)
    return files


if __name__=="__main__":
    os.umask(0o077)
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,"use -IBS")
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("check","restore"))
    parser.add_argument("pin")
    parser.add_argument("destination",type=Path,nargs="?")
    parser.add_argument("--margin-source",type=Path,default=MARGIN)
    args=parser.parse_args()
    need((args.action=="restore")==bool(args.destination),"destination only with restore")
    files=restore(args.pin,args.margin_source,args.destination)
    print(KIT,len(files))
