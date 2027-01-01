"""Check the measured rotations and exercise both Rust codecs on generated relations."""
import csv
import itertools
from pathlib import Path
import re
from statistics import median
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
GROUPS = ROOT.parent/"embedded-star-groups-01"
CASES = ("151","435","144")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def replay():
    hashes = dict(line.split() for line in (GROUPS/"decoded.sha256").read_text().splitlines())
    with (GROUPS/"stream1640.tsv").open() as f:
        refs = {row["key"]:(int(row["groups"]),int(row["total"]))
                for row in csv.DictReader(f,delimiter="\t") if row["panel"]=="audit"}
    products = {file:sha for sha,file in (line.split() for line in (ROOT/"derived.sha256").read_text().splitlines())}
    for prefix in ("","second/"):
        require(products[prefix+"435.lift"]==products[prefix+"144.lift"],"shared measure")
    for case in CASES:
        key = "multiple_bgps/"+case
        require((ROOT/"first"/(case+".digest")).read_text().split()[0]==hashes[key],key)
        tags=set()
        for name in ("first","second"):
            folder = ROOT/name
            data = [list(map(int,line.split())) for line in (folder/(case+".tsv")).read_text().splitlines()]
            require(len(data)==18,key)
            orders=[]
            for i in range(6):
                run=data[3*i:3*i+3]
                orders.append(tuple(row[2] for row in run))
                for k,r,mode,ns,n,total,tag in run:
                    require((str(k),r)==(case,i) and ns>0 and (n,total)==refs[key],run)
                    tags.add(tag)
            require(set(orders)==set(itertools.permutations(range(3))),orders)
            times=[median(row[3] for row in data if row[2]==m)/1e6 for m in range(3)]
            head=(folder/(case+".log")).read_text().splitlines()[0]
            fields=dict(re.findall(r"(\w+)=(\d+)",head))
            n=int(fields["rows"])
            require(0<=int(fields["exc"])<=n and int(fields["packed"])>0,head)
            print(case,name,"bytes",fields["packed"],"raw",4*n,"ms",*(round(t,3) for t in times))
        require(len(tags)==1,tags)


def generated():
    # Exercise complete, sparse and dense blocks, both escape lengths,
    # a final short block, missing outer keys, zero and u32::MAX.
    words=struct.Struct("<I")
    pair=struct.Struct("<II")
    answer=struct.Struct("<IQ")
    degrees=[1]*256+[0,2,15]+[1]*253+[x%16 for x in range(256)]
    for n in (126,127,128,255,256):
        degrees.extend([128]*n+[2]*(256-n))
    degrees.extend([127,128,16384,2**32-1,0])
    values=list(enumerate(degrees,1))
    left={i:1+i%3 for i,_ in values if i%5}
    expected=b"".join(answer.pack(i,left[i]*w) for i,w in values if i in left and w)
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)
        with (p/"test.bin").open("wb") as f:
            for stream in (left.items(),values):
                for i,w in stream:
                    if w:
                        f.write(pair.pack(i,w))
                f.write(words.pack(0))
            for i,_ in values:
                f.write(pair.pack(i,1)+words.pack(i))
        source=p/"lift.rs"
        source.write_bytes((ROOT/"lift.rs").read_bytes())
        for version in ("second","first"):
            if version=="first":
                subprocess.run(["patch","-s","lift.rs"],cwd=p,input=(ROOT/"first.patch").read_bytes(),check=True)
            subprocess.run(["rustc","--edition","2024","lift.rs"],cwd=p,check=True)
            subprocess.run(["./lift","test"],cwd=p,check=True,stdout=subprocess.DEVNULL)
            require((p/"test.ans").read_bytes()==expected,version)


if __name__=="__main__":
    replay()
    generated()
