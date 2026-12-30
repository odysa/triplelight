"""Independent receipt checks. Replay reads only private metadata and optional prior cells."""
from ast import literal_eval
import json
import os

import identity as i
import measure
import payload
import proofreader
import spec as s
from strict import MiB, check, direct, index, load, packed, read, sha
from worker import chain

RECORD = {"build.tsv","build.json","producer.stderr","writer.stderr","writer.stdout",
          "construction.json","start.json","admission.json","stream.json"}
CELL = {"begin.json","record","stdout","stderr","disk.tsv","exit.json","verified.json","accepted.json"}


def exact(folder, names):
    direct(folder)
    check({p.name for p in folder.iterdir()}==set(names), "unexpected entries in "+folder.name)


def put(path,data):
    with path.open("xb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())


def seal_record(folder,arm):
    names = RECORD | ({"stats.tsv"} if arm=="B" else set())
    exact(folder,names)
    raw = "".join(f"{sha(read(folder/k,limit=32*MiB))}  {k}\n" for k in sorted(names))
    put(folder/"SEAL",raw.encode())


def watchdog(cell,wall):
    data = read(cell/"disk.tsv",limit=4*MiB)
    lines = data.decode("ascii").split("\n")
    check(len(lines)>=4 and lines.pop()=="" and lines.pop(0)=="elapsed_ns\tfree_B", "disk coverage")
    last = gap = 0
    low = 1<<64
    for line in lines:
        elapsed,free = map(int,line.split("\t"))
        check(line==f"{elapsed}\t{free}" and last<elapsed<=s.LIMITS["outer_deadline_ns"]
              and s.OUTER<=free<1<<64, "independent disk guard")
        gap = max(gap,elapsed-last)
        low = min(low,free)
        last = elapsed
    check(last>=wall and gap<=s.MAX_GAP, "watchdog clock or sample gap")
    return dict(sha256=sha(data),duration_ns=last,samples=len(lines),max_gap_ns=gap,min_free_B=low)


def admission(proof,arm,stats):
    expected = s.expected(arm)
    if arm=="B":
        expected[s.STATS] = [len(stats),sha(stats)]
    check(set(proof)=={"files","directories","verified"} and proof["verified"]==expected
          and proof["files"].keys()==expected.keys() and set(proof["directories"])=={".","map"},
          "admission inventory")
    objects = []
    for name,identity in proof["files"].items():
        check(len(identity)==6 and all(measure.number(x) for x in identity)
              and identity[-1]==1 and identity[2]==expected[name][0], "file identity")
        objects.append(tuple(identity[:2]))
    for item in proof["directories"].values():
        check(len(item)==2 and all(measure.number(x) for x in item), "directory identity")
        objects.append(tuple(item))
    check(len(set(objects))==len(objects) and len({dev for dev,_ in objects})==1,
          "payload aliases or mounts")
    return expected


def verified(cell,plan,mark,label,joint=None):
    arm = label[-1]
    record = direct(cell/"record")
    seal = sha(read(record/"SEAL"))
    entries = index(record,"SEAL",seal,32*MiB)
    check(set(entries)==RECORD|({"stats.tsv"} if arm=="B" else set()), "record names")
    begin = load(cell/"begin.json")
    check(begin==dict(label=label,plan=mark) and load(cell/"exit.json")==dict(code=0,signals=[],limit_B=i.BYTES),
          "attempt or process status")
    start = load(record/"start.json")
    commands = [[role,list(map(str,args))] for role,args in chain(plan,arm)]
    free = start["free_B"]
    check(measure.number(free) and free>=s.MINIMUM and start==dict(plan=mark,label=label,free_B=free,
          file_limit=i.BYTES,commands=commands), "worker binding")
    lines = read(cell/"stdout",limit=8192).decode("ascii").split("\n")
    check(len(lines)==3 and lines[0]=="build start" and lines[1].startswith("build ") and not lines[2]
          and not read(cell/"stderr") and packed(literal_eval(lines[1][6:]))==read(record/"build.json"),
          "monitor diagnostics")
    check(entries["stream.json"]==i.RECEIPT and len(read(record/"stream.json"))==692, "map receipt")
    ledger = read(record/"writer.stdout")
    proofreader.ledger(ledger)
    check(read(record/"writer.stderr")==(
        json.dumps(proofreader.WRITER,separators=(",",":"))+"\n").encode(), "writer counters")
    stats = read(record/"stats.tsv",limit=s.STAT_B) if arm=="B" else b""
    projected = payload.totals(stats,ledger) if arm=="B" else None
    if joint is not None and arm=="B":
        payload.check_joint(joint,stats)
    files = admission(load(record/"admission.json"),arm,stats)
    clocks = measure.timeline(record,arm,len(stats))
    end = clocks["phases"]["build"]["usage"]["producer"]["done_ns"]
    feeder = proofreader.stream(read(record/"producer.stderr"),"pipe",end)
    return dict(label=label,plan=mark,record=seal,writer=plan["spec"]["arms"][arm]["writer"],
                producer=feeder,wall_ns=clocks["wall_ns"],clocks=clocks,stats=projected,payload=files,
                stdout=sha(read(cell/"stdout")),disk=watchdog(cell,clocks["wall_ns"]))



def prefix(root,plan,mark,joint=None):
    accepted = []
    for label in s.ORDER:
        cell = root/label
        if not os.path.lexists(cell):
            break
        exact(cell,CELL)
        summary = verified(cell,plan,mark,label,joint)
        check(packed(summary)==read(cell/"verified.json"), "derived metrics")
        release = load(cell/"accepted.json")
        check(set(release)=={"verified","admit_ns","release_ns","free_B"} and
              release["verified"]==sha(packed(summary)) and
              all(measure.number(release[k]) and release[k]>0 for k in ("admit_ns","release_ns","free_B")),
              "verified release")
        accepted.append(dict(summary=summary,release=release))
    check(not any(os.path.lexists(root/k) for k in s.ORDER[len(accepted):]), "out-of-order cell")
    if len(accepted)>=3:
        check(accepted[1]["summary"]["stats"]==accepted[2]["summary"]["stats"], "fused stats changed")
    return accepted


def comparison(mark,accepted):
    check(len(accepted)==4, "all four arms required")
    summaries = [item["summary"] for item in accepted]
    def pair(a,b):
        left,right = summaries[a],summaries[b]
        x,y = left["wall_ns"],right["wall_ns"]
        return dict(control=left["label"],fused=right["label"],a_ns=x,b_ns=y,
                    b_minus_a_ns=y-x,b_over_a=y/x)
    return dict(plan=mark,order=list(s.ORDER),cells=accepted,pairs=[pair(0,1),pair(3,2)],
                logical_product_B=dict(control=i.BYTES+i.DICT_B,fused=i.BYTES+i.DICT_B+s.JOINT_B),
                released_after_verification=True)
