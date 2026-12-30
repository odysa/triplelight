"""Regenerate every synthetic receipt, compare to the frozen outputs and cross-check controls."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from exact import packed, check


def verify():
    root=Path(__file__).resolve().parent
    jobs=[(name,["exact.py",name]) for name in ("tiny","seed","padding","boundary")]
    jobs.extend([("witness",["witness.py"]),("counts",["counts.py","2","3","4","5","6"])])
    outputs={}
    marks={}
    for name,args in jobs:
        raw=subprocess.check_output([sys.executable,"-IBS","-Werror",*args],cwd=root,timeout=30)
        expected=(root/(name+".json")).read_bytes()
        check(raw==expected,name+" replay")
        outputs[name]=json.loads(raw)
        check(raw==packed(outputs[name])+b"\n",name+" canonical")
        marks[name]=sha256(raw).hexdigest()
    for name in ("seed","padding","boundary"):
        result=outputs[name]
        for fee in ("whole","initial","dynamic"):
            for axis in ("both","rows","cols"):
                trial=result["adaptive"][fee][axis]
                check(sum(n for cost,n in trial["costs"])==result["count"],"tree coverage")
                check(sum(cost*n for cost,n in trial["costs"])==trial["total"],"tree cost")
    seed, padded, edge=map(outputs.get,("seed","padding","boundary"))
    check(seed["count"]==padded["count"]==108,"seed extent")
    check(seed["adaptive"]["whole"]["both"]["worst"]==4 and
          seed["fixed"]["whole"]["both"][0]==6,"seed fees")
    for axis in ("both","rows","cols"):
        check(seed["adaptive"]["whole"][axis]["worst"]==padded["adaptive"]["initial"][axis]["worst"],
              "padding fees")
    small,member=outputs["counts"][:2]
    check(small["total"]==edge["count"]==750 and
          [n for value,n in edge["answers"]]==[small[x] for x in ("high_P","high_Q","low")],
          "independent t=2 counts")
    check(edge["adaptive"]["dynamic"]["rows"]["worst"]==7,"boundary effect")
    sub=outputs["witness"]
    check(sub["count"]<member["total"] and member["t"]==3,"subset scope")
    check(sub["lower_bounds"]["whole"]["both"]["worst"]==7 and
          sub["lower_bounds"]["dynamic"]["both"]["worst"]==6 and
          sub["fixed"]["both"][0]==18,"t=3 adversary")
    check(sub["lower_bounds"]["whole"]["rows"]["worst"]==22 and
          sub["lower_bounds"]["whole"]["cols"]["worst"]==18,"t=3 one-way")
    return marks


if __name__=="__main__":
    sys.stdout.buffer.write(packed(verify())+b"\n")
