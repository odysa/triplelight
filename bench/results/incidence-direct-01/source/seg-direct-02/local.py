"""Optional independent source and stock receipt checks on an already staged copy."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import contract as c
from contract import need,parse,pinned,small
import run


def code(repo,codemap,feeder):
    for folder,pin in ((codemap,c.CODEMAP),(feeder,c.HDT_FEED)):
        for line in pinned(folder/"SHA256SUMS",pin).decode().splitlines():
            key,name=line.split("  ",1)
            pinned(folder/name,key)
    expected=parse(small(codemap/"pins.json"))
    for area in ("after","unchanged"):
        for name,pin in expected[area].items():
            pinned(repo/name,pin)
    for name,pin in expected["feeder"].items():
        pinned(feeder/name,pin)
        if name.startswith("src/"):
            pinned(repo/"bench/vldb/hdt/src/bin/hdt-pso"/name[4:],pin)
    print("both staged source subsets match")


def previous(folder):
    data=small(folder/"check-0.out",4<<20)
    ids=[int(c.parse(row)["predicate"]) for row in data.splitlines()]
    print(c.parts(data,ids),c.PARTITION)
    for label,cmd,order in (("compare-PSO-1","read","PSO"),("compare-POS-1","read","POS"),
                            ("encode-1","build","-"),("check-0","check","-")):
        c.image(small(folder/(label+".err")),cmd,order)
    need((c.RECT+"  rect") in small(folder.parent/"RECORD").decode().splitlines(),"prior writer")
    print("stock writer and directory match")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--staged",type=Path,nargs=3,metavar=("REPOSITORY","CODEMAP_KIT","FEEDER_KIT"))
    p.add_argument("--whole",type=Path)
    p.add_argument("--patch",type=Path)
    a=p.parse_args()
    print(run.software())
    if a.patch:
        pinned(a.patch,c.PATCH)
    if a.staged:
        code(*a.staged)
    if a.whole:
        previous(a.whole)
