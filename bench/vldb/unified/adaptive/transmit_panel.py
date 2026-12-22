"""Contractions on the same weighted layers and physical strips as revision 52."""
import json
import struct

import axis_panel
import certify_panel as board
import disk_panel
from panel import require
import screen_panel
import transmit_check as model

VERSION="tl-occurrence-layer-1"
CONTROLS=("aliases","flipped","stretches","scarce")
CASES=(*board.CASES,*CONTROLS)
MODES={"plain":["neighbors"],"best":["neighbors","reject","siblings"]}


def task(mode,reader):
    return mode if reader=="inverse" else mode+"+"+reader


def plans(modes):
    once=[task(m,r) for m in modes for r in model.ARMS]
    return once+once[::-1]


class Trial:
    version=VERSION
    layouts=list(MODES)
    plans={key:plans(modes) for key,modes in MODES.items()}

    @staticmethod
    def fixture(case,source,folder):
        if case not in CONTROLS:
            return board.fixture(case,source,folder)
        path=folder/"rows.bin"
        with path.open("xb") as file:
            for group in range(32):
                base=group*1024
                rows=[]
                for i in range(256):
                    if case=="scarce":
                        u=i
                        j=(83*i+17*group)%225
                    elif case=="stretches":
                        u=i
                        j=((i//4)*13+group)%24
                    else:
                        u,v=divmod(i,4)
                        j=(7*u+11*v+group)%24
                    x=base+u
                    y=base+512+j+j//(8 if case=="scarce" else 3)
                    rows.append((y,7,x) if case=="flipped" else (x,7,y))
                require(len(set(rows))==256,"fixture duplicates")
                for row in sorted(rows):
                    file.write(struct.pack("<3Q",*row))
        return path,dict(rows=path.stat().st_size//24,dump_sha256=disk_panel.sha(path))

    def forecast(self,head,row,src,image,tree,request):
        layout=row["arm"]
        if layout=="plain":
            self.index,row["fragments"]=model.audit(
                src,image,request[0]["rows"],head["cap"],request[0]["predicate"],head["prices"])
        row["forecast"]=model.forecast(src,tree,head["cap"],request,layout,MODES[layout],self.index)


def verify(row,build,accepted,positive):
    forecast=build["forecast"]
    mode,_,reader=row["task"].partition("+")
    expected=forecast["methods"][mode]
    if reader:
        actual=row["events"][0]
        expected=dict(expected,summary=dict(expected["summary"],**expected["transfer"][reader]))
        require(actual["decoded"]==actual["ordinary"]+actual["selected_events"] and
                actual["contacts"]+actual["ordinary"]==forecast["methods"][mode]["summary"]["decoded"],
                "neighbor charges")
        require(actual["hits"]+actual["probes"]==sum(actual["groups"]) and
                actual["emitted"]<=actual["contacts"] and actual["hits"]<=actual["cached"]
                and actual["peak_table"]<=2048,"event charges")
    return board.verify_steps(row,expected,forecast["oracle"]["optimum"],accepted,positive)


def compare(methods,layout):
    """The method can change probe and update counts, never the visited files."""
    for mode in MODES[layout]:
        ref=methods[mode]["events"]
        base=ref[0]
        controls={}
        for arm in model.ARMS[1:]:
            value,*rounds=methods[task(mode,arm)]["events"]
            screen_panel.same(value,base,
                              ("arrival_digest","arrivals","mass","accepted","bytes","images",
                               "directory","seeks","leaves","layers","rounds","peak_children"))
            require(rounds==ref[1:],"changed layer trace")
            charges=16*(value["probes"]+value["emitted"])+value["table_reads"]
            floor=value["local_read_bytes"]-charges
            updates=value["sorted"]-value["emitted"]
            if arm=="events":
                require(floor>=0 and updates>=0,"undercharged transfer")
                same=(floor,updates)
            else:
                require((floor,updates)==same,"unpriced local accesses")
            controls[arm]=charges+value["table_writes"]
        require(controls["funded"]<=controls["segments"]<=controls["events"],"admission bound")
    for n in range(1,len(MODES[layout])):
        for arm in model.ARMS:
            earlier,later=[methods[task(mode,arm)]["events"] for mode in MODES[layout][n-1:n+1]]
            board.dominates(later,earlier)


class Check(Trial):
    cases=CASES
    readers=model.ARMS
    verify=staticmethod(verify)
    compare=staticmethod(compare)


def replay(path,study=Check):
    head,*rows,footer=axis_panel.records(path)
    require((head["format"],head["portfolio"],head["plans"])==(study.version,study.layouts,study.plans)
            and head["data"] and set(head["data"])<=set(study.cases)
            and 1<=head["cap"]<=256 and len(head["prices"])==4 and
            all(0<=x<=65535 for x in head["prices"]),"schedule")
    require(footer["complete"] and all(footer[k]==head[k] for k in ("binary","boot")) and
            footer["data"]=={c:d["dump_sha256"] for c,d in head["data"].items()},"identity")
    for row,want in zip(rows,board.agenda(head),strict=True):
        require(tuple(row[k] for k in ("case","arm","task","index"))==want,"changed attempt")
        require(row["status"]==0 and row["rss"]>0 and "error" not in row and not row["timeout"],
                "process failure")
        case,name,method,index=want
        if method=="build":
            if name=="plain":
                base=row
                accepted,trace=board.validate_packet(case,head["data"][case],row["packet"])
                f=row["fragments"]
                event,=row["events"]
                require(f["rebuilt"]==row["image_sha256"] and f["slots"]==event["generated_slots"]
                        and f["pieces"]==event["generated_parts"] and f["parts"]==event["parts"]
                        and f["rows"]==event["rows"],"changed event fragment")
            build=row
            screen_panel.verify_build(head,row,base)
            require(row["trace_sha256"]==trace and
                    row["forecast"]["oracle"]==base["forecast"]["oracle"],"changed query")
            first={}
            continue
        proof_bytes=study.verify(row,build,accepted,base["packet"]["positive"])
        size=len(study.plans[name])
        if index<size//2:
            first[method]=row
            if index+1==size//2:
                study.compare(first,name)
                if name=="plain":
                    original=first
                else:
                    for arm in study.readers:
                        m=task("neighbors",arm)
                        for a,b in ((first[m],original[m]),(original[m],first[m])):
                            board.dominates(a["events"],b["events"])
            continue
        prior,*steps=first[method]["events"]
        cost,*rounds=row["events"]
        fixed={k:v for k,v in cost.items() if k not in ("ns","reads","accepted")}
        screen_panel.same(prior,fixed,fixed)
        require(steps==rounds,"unstable schedule")
        if index+1==size:
            require(row["trace_sha256"]==trace and row["image_sha256"]==build["image_sha256"],
                    "changed image or query")
        mode,_,reader=method.partition("+")
        yield dict(case=case,cap=head["cap"],layout=name,method=mode,reader=reader or "inverse",
                   pairs=len(accepted),optimum=build["forecast"]["oracle"]["optimum"],
                   proof_bytes=proof_bytes,archive=build["length"],times=[prior["ns"],cost["ns"]],
                   peak=max(first[method]["rss"],row["rss"]),**fixed)


def main():
    args=board.arguments(__doc__,CASES)
    if not args.replay:
        board.measure(args,Trial())
    print(json.dumps(list(replay(args.ledger)),indent=2))


if __name__=="__main__":
    main()
