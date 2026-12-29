"""Run one local pinned qualification matrix; a fresh CLI process for each SELECT."""
from pathlib import Path
import hashlib, json, os, subprocess, sys
from time import monotonic
base=Path(os.environ["B"])
fixture=Path(os.environ["F"])
tdir=base/"input01/tbase"
odir=base/"input01/obase"
T,E,O=(os.environ[k] for k in ("T","E","O"))
budget=90
start=monotonic()
assert not [k for k in os.environ if k.startswith(("TL_","TRIPLELIGHT_"))]
queries=sorted((fixture/"queries").glob("*.rq"))
assert len(queries)==37
def execute(folder, args, env, stem, path, suffix):
    rc=None
    with path.open("xb") as out, (folder/(stem+"."+suffix+".err")).open("xb") as err:
        try:
            rc=subprocess.run(args,stdout=out,stderr=err,env=env,timeout=budget).returncode
        except subprocess.TimeoutExpired:
            rc="timeout"
    return [rc,hashlib.sha256(path.read_bytes()).hexdigest(),path.stat().st_size]
def measure(mode,program,options,plans=False):
    folder=Path(mode)
    folder.mkdir()
    answer=folder/"answer"
    answer.mkdir()
    env={**os.environ,**options}
    with (folder/"results.jsonl").open("x") as log:
        for f in queries:
            if monotonic()-start>1200:
                raise RuntimeError("time guard")
            name=f.stem
            q=f.read_text()
            assert len(q.splitlines())==1
            args=([O,"query","--location",odir,"--query-file",f,"--results-format","application/sparql-results+json"]
                  if program==O else [program,"query",tdir,q,"--disk"])
            data=dict(case=name,options=options,binary=Path(program).name)
            data["query"]=execute(folder,args,env,name,answer/(name+".json"),"query")
            if plans:
                data["plan"]=execute(folder,[program,"explain",tdir,q,"--disk"],env,name,folder/(name+".plan"),"explain")
            print(json.dumps(data,sort_keys=True),file=log,flush=True)
    for py in ("3.12","3.14"):
        with (folder/(py+".grade")).open("xb") as out,(folder/(py+".err")).open("xb") as err:
            rc=subprocess.run(["python"+py,"-IBS","-Werror",base/"suite.py","grade",fixture,answer],stdout=out,stderr=err,timeout=60).returncode
        (folder/(py+".rc")).write_text(str(rc)+"\n")
    assert (folder/"3.12.grade").read_bytes()==(folder/"3.14.grade").read_bytes()
    result=json.loads((folder/"3.12.grade").read_bytes())["cases"]
    print(mode,[q for q,v in result.items() if v["status"]!="exact"],flush=True)
if __name__=="__main__":
    measure("ox",O,{})
    measure("stock",T,{})
    measure("unset",E,{},True)
    for seed in ("ids","postings","ordered"):
        measure(seed,E,{"TL_IRI_IN":seed},True)
    for fence in ("absent","fence"):
        for step in ("absent","linear","gallop","checked"):
            if fence==step=="absent":
                continue
            flags={"TL_IRI_IN":"ids"}
            if step!="absent": flags["TL_MERGE_STEP"]=step
            if fence!="absent": flags["TL_MERGE_SIP"]=fence
            measure(fence+"-"+step,E,flags,True)
