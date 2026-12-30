"""Optional native qualification on freshly generated synthetic fixtures only."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import restore as r


def launch(root, name, argv, rc=0):
    log = root/"logs"/name
    log.mkdir()
    cmd = list(map(str, argv))
    (log/"args.json").write_text(json.dumps(cmd)+"\n")
    with (log/"stdout").open("xb") as out, (log/"stderr").open("xb") as err:
        job = subprocess.run(cmd, cwd=root, stdin=subprocess.DEVNULL, stdout=out,
                             stderr=err, check=False)
    (log/"status").write_text(str(job.returncode)+"\n")
    r.need(job.returncode == rc, "unexpected status at "+name)
    print(name, job.returncode, flush=True)
    return log


def build(root, source):
    rust = ["rustc", "+1.100.0"]
    launch(root, "toolchain", rust+["-vV"])
    conf = ["--edition", "2024", "-Dwarnings", "-Coverflow-checks=yes",
            "-Ccodegen-units=1", "-O"]
    pins = {}
    for label, entry in (("forward",source/r.FORWARD/"main.rs"),
                         ("reverse",source/r.REVERSE/"main.rs"),
                         ("wire",source/r.WIRE/"src/main.rs")):
        exe = root/label
        unit = root/(label+"-unit")
        launch(root, label+"-unit-build", rust+conf+["--test",entry,"-o",unit])
        launch(root, label+"-unit", [unit,"--test-threads=1"])
        launch(root, label+"-build", rust+conf+[entry,"-o",exe])
        r.need(0 < exe.stat().st_size <= 32 << 20, "binary size")
        pins[label] = sha256(exe.read_bytes()).hexdigest()
    (root/"BINARY.sha256").write_text("".join(f"{value}  {name}\n" for name,value in pins.items()))
    return pins


def fixtures(root, source, py):
    tiny = root/"fixture"
    launch(root, "fixture", py+[source/r.REVERSE/"fixture.py", tiny])
    launch(root, "forward-fixture", py+[source/r.FORWARD/"mini.py",root/"forward",
                                       tiny,root/"forward-mini"])
    log = launch(root, "wire-fixture", py+[source/r.WIRE/"mini.py","--binary",root/"wire",
                                          "--out", root/"wire-mini"])
    r.need((log/"stdout").read_bytes() == (source/r.WIRE/"mini.txt").read_bytes(), "wire fixture output")
    for label in ("graph","unused-f"):
        dest = root/("reverse-"+label)
        launch(root,"reverse-"+label,[root/"reverse","build",tiny/(label+".seg"),dest])
        for name in ("joint.bin","direct.tsv"):
            r.need((dest/name).read_bytes() == (tiny/name).read_bytes(), "reverse output")
    refused = (tiny/"refusals.tsv").read_text().splitlines()
    r.need(len(refused)==11, "malformed fixtures")
    for i,line in enumerate(refused):
        name, reason = line.split("\t")
        label = f"refuse-{i:02}"
        log = launch(root,label,[root/"reverse","build",tiny/name,root/label],rc=1)
        r.need(reason in (log/"stderr").read_text(), "unexpected refusal")
    launch(root,"reverse-overwrite",[root/"reverse","build",tiny/"graph.seg",
                                     root/"reverse-graph"],rc=1)
    for name in ("joint.bin","direct.tsv"):
        r.need((root/"reverse-graph"/name).read_bytes() == (tiny/name).read_bytes(), "overwritten file")
    return tiny/"graph.seg"


def campaign(root, source, graph, pins, py):
    prefix = py + [source/r.DRIVER/"gate.py"]
    def run(action, *args):
        label = "controller-"+action
        log = launch(root, label, prefix+[action,r.PINS[r.DRIVER],*args])
        r.need((log/"stderr").stat().st_size == 0, "controller diagnostics")
        return json.loads((log/"stdout").read_bytes())
    run("sources", source/r.FORWARD, source/r.REVERSE, source/r.WIRE)
    tools = []
    for name, mark in pins.items():
        tools.extend(["--"+name,root/name,mark])
    reg = root/"tiny.json"
    acq, timed, released = root/"acquired", root/"timed", root/"release"
    rp = run("freeze","tiny",reg,"--seg",graph,*tools)["registration"]
    ap = run("acquire",reg,rp,acq)["evidence"]
    tp = run("time",reg,rp,acq,ap,timed)["evidence"]
    run("check",acq,ap,timed,tp)
    pp = run("publish",acq,ap,timed,tp,released)["release"]
    proof = run("replay",released,pp)
    r.need(proof == dict(acquire=ap,time=tp,release=pp,frames=521,q11=4358041,calls=36),
           "synthetic replay")
    return proof


def main():
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("--pin",required=True)
    cli.add_argument("--out",type=Path,required=True)
    args = cli.parse_args()
    raw = r.programs(r.read(args.pin))
    root = r.outside(args.out)
    root.mkdir(mode=0o700)
    (root/"logs").mkdir()
    source = r.export(raw, root/"source")
    py = [sys.executable,"-IBS","-Werror"]
    pins = build(root, source)
    graph = fixtures(root,source,py)
    result = campaign(root,source,graph,pins,py)
    print(json.dumps(dict(synthetic=result,executables=pins),sort_keys=True))


if __name__=="__main__":
    r.need(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
           and sys.version_info[:2] in ((3,12),(3,14)), "use CPython 3.12 or 3.14 -IBS")
    os.umask(0o077)
    os.environ.update(RUSTUP_NO_UPDATE_CHECK="1",RUSTUP_AUTO_INSTALL="0")
    main()
