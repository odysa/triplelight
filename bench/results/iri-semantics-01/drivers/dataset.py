"""Secondary diagnostic. The disk-only endpoint is deliberately unchanged."""
from pathlib import Path
import json,os,subprocess
root=Path(os.environ["F"])
path=Path('default.nq')
data=(root/'graph.nt').read_bytes()
with path.open("xb") as f:f.write(data)
subject="http://example.org/lane/"
def triple(s,o):return "".join("<"+subject+x+"> " for x in [s,"small",o,"A"])+".\n"
other=Path("populated.nq")
with other.open("xb") as f:
    f.write(data)
    f.write((triple("answer","B")+triple("answer","A")+triple("answer","A")+triple("answer","Q")).encode())
query=(root/'queries/in_graph.rq').read_text()
expected=json.loads((root/'expected/in_graph.json').read_text())
assert expected["results"]["bindings"]==[]
def term(x):return dict(type='uri',value=subject+x)
for source in (path,other):
    want=json.loads(json.dumps(expected))
    if source==other:want['results']['bindings']=[dict(s=term('answer'),t=term(o)) for o in "AB"]
    for mode in ('stock','unset','ids','postings','ordered'):
        program=os.environ["T" if mode=="stock" else "E"]
        flags={} if mode in ('stock','unset') else {"TL_IRI_IN":mode}
        name=source.stem+"-"+mode
        with open(name+".err","xb") as err,open(name+".json","xb") as output:
            r=subprocess.run([program,"query",source,query],stderr=err,stdout=output,env={**os.environ,**flags},timeout=60)
        answer=Path(name+".json").read_bytes()
        print(name,r.returncode,bool(answer and json.loads(answer)==want),flush=True)
