"""Repeat a pinned synthetic panel with five arms. Requires an exclusive host."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import protocol as p

PRIOR = "bede34e86dc5099e35f25267d281e59bc31e3b16c0ec33535423d5dd1ea5759d"
TREE = "6b81b30ced124a3cde78e9207181ab84305171b08aaee1fd4a20051378480e8f"
STOCK_TREE = "dca4af6770dced863df2198fd8082d483f2caf46d88523e80751f823cf6731cd"
ORACLE = HERE/"oracle.py"


def previous():
    return p.read(HERE/"previous.json",PRIOR)


def check_plan(plan,name,kit,stock_pin,candidate_pin):
    ref = previous()
    template = ref["templates"][name]
    graph = ref["datasets"][template["dataset"]]
    p.need(plan["kit"]==kit and plan["version"]==p.V, "protocol")
    for key in ("modes","blocks","calls","scope","subset","standalone","seconds","limits","oracle"):
        p.need(plan[key]==template[key], "settings changed "+key)
    p.need(p.digest(p.wire(plan["cases"]))==template["prior_cases"],"registered cases")
    p.need(plan["jobs"]==p.schedule(plan["cases"],template["modes"],template["blocks"]),"full roster")
    p.need(p.digest(p.wire(p.prior_jobs(plan["jobs"])))==template["prior_jobs"],"prior arm order")
    for key in ("inputs","snapshot"):
        p.need({f:m["sha"] for f,m in plan[key].items()}==graph[key],"different "+key)
    stock,candidate = (plan["builds"][k] for k in ("stock","candidate"))
    p.need(stock["pin"]==stock_pin and candidate["pin"]==candidate_pin,"build changed")
    p.need(stock["members"]["tree"]==STOCK_TREE,"different stock tree")
    p.need(candidate["members"]["tree"]==TREE,"different candidate tree")


def execute(log,args,digest_file,label,allow_incomplete=False):
    command = [sys.executable,"-IBS","-Werror",*args]
    with log.open("xb") as out:
        status = subprocess.run(command,stdout=out,stderr=subprocess.STDOUT)
    codes = (0,2) if allow_incomplete else (0,)
    if status.returncode not in codes:
        print("failed stage",label,"see",log,flush=True)
        status.check_returncode()
    token = p.sha(digest_file)
    p.need(log.read_bytes().splitlines().count((label+"="+token).encode())==1,"missing stage seal")
    print(label+"="+token,"exit",status.returncode,flush=True)
    return token


def run(a):
    p.need(a.exclusive, "reserve the acquisition host")
    p.proof(a.kit)
    prior = previous()
    name = a.panel
    ref = prior["templates"][name]
    dataset = a.datasets.resolve(strict=True)/ref["dataset"]
    query_sha = prior["datasets"][ref["dataset"]]["inputs"]["queries.json"]
    base = a.out.resolve(strict=True)
    p.need(base.is_dir() and not any(base.is_relative_to(x.resolve()) for x in
           (HERE,dataset,a.stock/"target",a.candidate/"target")),"use a distinct output parent")
    target = base/name
    reserved = ("", ".freeze.log", ".diagnose.log", ".diagnostic", ".diagnostic.log", ".time.log",
                ".report", ".report.log", ".pins")
    p.need(not any((base/(name+x)).exists() for x in reserved),"panel already started")
    p.need(p.sha(a.candidate/"tree")==TREE,"wrong candidate")
    p.need(p.sha(ORACLE)==ref["oracle"],"checker changed")
    opts = ["--kit",a.kit,"--oracle",ORACLE,"--oracle-pin",ref["oracle"],"--scope",ref["scope"],
            "--stock",a.stock,"--stock-pin",a.stock_pin,"--candidate",a.candidate,
            "--candidate-pin",a.candidate_pin,"--fixture",dataset/"fixture","--store",dataset/"store",
            "--queries-pin",query_sha,"--modes",*ref["modes"],"--blocks",str(ref["blocks"]),
            "--calls",str(ref["calls"]),"--seconds",str(ref["seconds"]),
            "--memory",str(ref["limits"]["memory_mb"]),"--timeout",str(ref["limits"]["timeout"])]
    if ref["subset"]:
        opts += ["--cases",*ref["subset"]]
    if ref["standalone"]:
        opts.append("--standalone")
    cli = HERE/"panel.py"
    pin = execute(base/(name+".freeze.log"),[cli,"freeze",target,*opts],target/"plan.json","plan_sha")
    plan = p.read(target/"plan.json",pin)
    check_plan(plan,name,a.kit,a.stock_pin,a.candidate_pin)
    print("roster",len(plan["jobs"]),"cases",len(plan["cases"]),"prior projection verified",flush=True)
    common = [target,"--pin",pin,"--oracle",ORACLE]
    def phase(key,args):
        return execute(base/(name+"."+key+".log"),[cli,key,*args,"--exclusive"],
                       target/key/"close.json",key+"_sha",True)
    def report(key,args):
        folder = base/(name+"."+key)
        token = execute(base/(name+"."+key+".log"),[HERE/"audit.py",*args,"--out",folder],
                        folder/"SHA256SUMS","audit_sha",True)
        identities = {line.split("  ",1)[1]:line[:64] for line in (folder/"SHA256SUMS").read_text().splitlines()}
        p.need(p.sha(folder/"SHA256SUMS")==token,"changed audit")
        return {k:p.read(folder/k,identities[k]) for k in ("qa.json","summary.json")}
    diag = phase("diagnose",common)
    common.extend(["--diagnostic",diag])
    checked = report("diagnostic",common)
    p.need(checked["qa.json"]["trusted"],"untrusted diagnosis")
    p.need(any(x["diagnostic"]["allowed"] for x in checked["summary.json"]),"no admitted treatment")
    timed = phase("time",common)
    final = report("report",[*common,"--timed",timed])["qa.json"]
    receipt = base/(name+".pins")
    with receipt.open("xb") as fp:
        fp.write((" ".join((name,pin,diag,timed))+"\n").encode())
    print("pins_sha="+p.sha(receipt))
    print({k:v for k,v in final.items() if k!="sessions"})
    return final


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out",type=Path,help="existing parent for fresh panel and siblings")
    cli.add_argument("panel",choices=tuple(previous()["templates"]))
    for option in ("datasets","stock","candidate"):
        cli.add_argument("--"+option,type=Path,required=True)
    cli.add_argument("--stock-pin",required=True)
    cli.add_argument("--candidate-pin",required=True)
    cli.add_argument("--kit",required=True)
    cli.add_argument("--exclusive",action="store_true",required=True)
    if not run(cli.parse_args())["complete"]:
        raise SystemExit(2)


if __name__=="__main__":
    main()
