"""Single release entry point. Native acquisition is always outside this program."""
import argparse
import gzip
import io
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import archive
import receipt
import report
import spec as s
from strict import MiB,check,direct,index,load,packed,pin,read,sha

LIMITS = {"stats.tsv":s.STAT_B}|{name+"-build.tsv":32*MiB for name in s.ORDER}
LIMITS.update({name+"-disk.tsv":4*MiB for name in s.ORDER})


def physical(value):
    p = Path(value)
    check(not p.is_symlink(),"linked path")
    return p.resolve(strict=True)


def output(value):
    p = Path(value)
    check(p.name not in ("",".",".."),"output name")
    return direct(p.parent.resolve(strict=True)/p.name,True)


def inflate(blob,cap):
    with gzip.GzipFile(fileobj=io.BytesIO(blob)) as stream:
        data = stream.read(cap+1)
    check(len(data)<=cap,"sample size limit")
    return data


def public_files(book,samples,root):
    documents = {"records.json":packed(book)}
    check(samples.keys()==LIMITS.keys(),"trace inventory")
    for name,raw in samples.items():
        path = name+".gz"
        if root is None:
            documents[path] = gzip.compress(raw,compresslevel=6,mtime=0)
        else:
            documents[path] = read(root/path,limit=34*MiB)
            check(inflate(documents[path],LIMITS[name])==raw,"trace replay")
    return documents


def seal(files):
    return "".join(f"{sha(files[name])}  {name}\n" for name in sorted(files)).encode("ascii")


def write(folder,documents):
    folder.mkdir(mode=0o700)
    manifest = seal(documents)
    for name,raw in (documents|{"SHA256SUMS":manifest}).items():
        with (folder/name).open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    mark = sha(manifest)
    index(folder,"SHA256SUMS",mark,34*MiB)
    return mark


def campaign(args,programs):
    prior = physical(args.joint) if args.joint is not None else None
    if args.action=="publish":
        private = physical(args.private)
        folder = output(args.public)
        check(all(not folder.is_relative_to(p) for p in (private,archive.ROOT)),"separate publication root")
        book,samples = receipt.project(private,args.plan,args.closed,programs)
        original = None
    else:
        folder = physical(args.public)
        original = index(folder,"SHA256SUMS",args.commitment,34*MiB)
        book = load(folder/"records.json",original["records.json"])
        samples = {k:inflate(read(folder/(k+".gz"),original[k+".gz"],34*MiB),cap)
                   for k,cap in LIMITS.items()}
        if args.plan is not None or args.closed is not None:
            check(book["plan"]==pin(args.plan) and book["closed"]==pin(args.closed),"external custody")
    result = receipt.rebuild(book,samples,archive.ledger(args.results),programs,prior)
    documents = report.documents(args.pin,book,result,samples["stats.tsv"])
    documents.update(public_files(book,samples,folder if original else None))
    if original is None:
        token = write(folder,documents)
    else:
        token = pin(args.commitment)
        check(sha(seal(documents))==token and original.keys()==documents.keys(),"publication reproduction")
    print("closed",book["closed"])
    print("pairs",packed(result["pairs"]).decode().strip())
    print("published" if original is None else "verified",token)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--pin",required=True)
    parser.add_argument("--results",type=physical,default=archive.ROOT.parent)
    sub = parser.add_subparsers(dest="action",required=True)
    sub.add_parser("check")
    sub.add_parser("sources")
    sub.add_parser("restore").add_argument("target",type=output)
    publish = sub.add_parser("publish",allow_abbrev=False)
    for key in ("private","plan","closed","public"):
        publish.add_argument(key)
    replay = sub.add_parser("replay",allow_abbrev=False)
    replay.add_argument("public")
    replay.add_argument("commitment")
    replay.add_argument("--plan")
    replay.add_argument("--closed")
    for task in (publish,replay):
        task.add_argument("--joint")
    args = parser.parse_args()
    programs = archive.own(args.pin)
    if args.action=="check":
        import controls
        controls.main()
        print("source and synthetic checks passed",args.pin)
    elif args.action=="sources":
        archives = archive.sources(args.results)
        print("verified",len(archives),"historical source manifests")
    elif args.action=="restore":
        archive.restore(args.results,args.target)
    else:
        campaign(args,programs)


if __name__=="__main__":
    main()
