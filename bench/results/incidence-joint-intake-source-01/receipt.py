"""Project only numeric, enumerated and digest fields. Rebuild all four private closing receipts."""
import json
import math

import archive
import audit
import identity as i
import measure
import payload
import proofreader as feed
import spec as s
from strict import MiB,check,direct,load,packed,pin,read,sha


def unsigned(n):
    check(measure.number(n),"expected unsigned decimal")
    return n


def release(r):
    check(set(r)=={"verified","admit_ns","release_ns","free_B"},"post-build fields")
    pin(r["verified"])
    check(all(unsigned(r[k])>0 for k in ("admit_ns","release_ns","free_B")),"post-build values")
    return r


def build_times(r,wall):
    check(set(r)=={"begin_ns","elapsed_ns","complete","usage"} and r["complete"] is True,"build fields")
    duration = unsigned(r["elapsed_ns"])
    check(duration>0 and unsigned(r["begin_ns"])+duration<=unsigned(wall)<=s.DEADLINE,"build interval")
    check(set(r["usage"])=={"producer","writer"},"worker identities")
    for item in r["usage"].values():
        check(set(item)=={"exit","rss_B","user_s","sys_s","done_ns"} and unsigned(item["exit"])==0
              and 0<unsigned(item["rss_B"])<s.MEMORY and 0<unsigned(item["done_ns"])<=duration,"usage")
        for key in ("user_s","sys_s"):
            x = item[key]
            check(type(x) in (int,float) and math.isfinite(x) and x>=0,"CPU value")
    return r


def monitor(build,first):
    check(first in ("writer","producer"),"wait order")
    order = (first,"writer" if first=="producer" else "producer")
    keys = ("exit","rss_B","user_s","sys_s","done_ns")
    usage = {name:{k:build["usage"][name][k] for k in keys} for name in order}
    record = dict(begin_ns=build["begin_ns"],elapsed_ns=build["elapsed_ns"],complete=True,usage=usage)
    return ("build start\nbuild "+repr(record)+"\n").encode("ascii")


def producer(times,end):
    check(set(times)==set(feed.TIMES)|{"preflight_ns"},"feeder fields")
    meta = dict(dictionary_sha256=i.DICT,preflight_ns=unsigned(times["preflight_ns"]),receipt_sha256=i.RECEIPT)
    report = feed.NUMERIC|{k:unsigned(times[k]) for k in feed.TIMES}
    raw = (feed.DICT_LOG+json.dumps(meta,sort_keys=True).encode()+b"\n"
           +b"825288511 predicate groups, 1253567798 triples\n"*4
           +json.dumps(report,separators=(",",":")).encode()+b"\n")
    check(feed.stream(raw,"pipe",end)==times,"nested producer clocks")
    return raw


def watchdog(raw,wall):
    head,*lines = raw.split(b"\n")
    check(head==b"elapsed_ns\tfree_B" and len(lines)>=3 and lines.pop()==b"","watchdog header")
    end = gap = 0
    floor = 1<<64
    for row in lines:
        now,free = map(int,row.split(b"\t"))
        check(f"{now}\t{free}".encode()==row and end<now<=s.LIMITS["outer_deadline_ns"]
              and s.OUTER<=free<1<<64,"disk watchdog")
        gap = max(gap,now-end)
        floor = min(floor,free)
        end = now
    check(end>=wall and gap<=s.MAX_GAP,"unsupervised interval")
    return dict(sha256=sha(raw),duration_ns=end,samples=len(lines),max_gap_ns=gap,min_free_B=floor)


def workspace(row,base):
    fallback = base["charged"]+row["bitmap"]
    live = ((32<<20)+8*row["edges"]+4*row["objects"]+row["bitmap"]+row["counters"])
    return max(fallback,live)+(8<<20)


def stats_record(stats,ledger,joint):
    projected = payload.totals(stats,ledger)
    for row,base in zip(payload.stats_rows(stats),i.table(ledger,i.DIRECT,False),strict=True):
        check(row["workspace"]==workspace(row,base),"writer allocation bound")
    if joint is not None:
        payload.check_joint(joint,stats)
    return projected


def recover(cell,label,plan,writer,trace,disk,stats,profile):
    fields = {"start","admission","first","build","wall_ns","producer","release"}
    check(set(cell)==fields,"cell projection")
    arm = label[-1]
    wall = cell["wall_ns"]
    build = build_times(cell["build"],wall)
    end = build["usage"]["producer"]["done_ns"]
    dates = monitor(build,cell["first"])
    raw = producer(cell["producer"],end)
    proof = {"admission.json":pin(cell["admission"]),"start.json":pin(cell["start"]),
             "stream.json":i.RECEIPT,"writer.stdout":i.LEDGER,
             "writer.stderr":sha((json.dumps(feed.WRITER,separators=(",",":"))+"\n").encode()),
             "producer.stderr":sha(raw),"construction.json":sha(packed(dict(wall_ns=wall))),
             "build.json":sha(packed(build)),"build.tsv":sha(trace)}
    files = s.expected(arm)
    if arm=="B":
        proof["stats.tsv"] = sha(stats)
        files[s.STATS] = [len(stats),proof["stats.tsv"]]
    seal = "".join(f"{proof[name]}  {name}\n" for name in sorted(proof)).encode("ascii")
    sample = measure.trace(trace,arm,len(stats) if arm=="B" else 0,build["elapsed_ns"])
    peaks = {role:data["rss_B"] for role,data in build["usage"].items()}
    clocks = dict(wall_ns=wall,outside_phases_ns=wall-build["elapsed_ns"],
                  phases={"build":build|sample},peaks=sample["peaks"],wait4_maxrss_B=peaks,
                  minimum_free_B=sample["min_free_B"])
    return dict(label=label,plan=plan,record=sha(seal),writer=writer,producer=cell["producer"],
                wall_ns=wall,clocks=clocks,stats=profile if arm=="B" else None,payload=files,
                stdout=sha(dates),disk=watchdog(disk,wall))


def rebuild_cell(cell,label,plan,writer,trace,disk,stats,profile):
    summary = recover(cell,label,plan,writer,trace,disk,stats,profile)
    done = release(cell["release"])
    check(done["verified"]==sha(packed(summary)),"per-arm verification "+label)
    return dict(summary=summary,release=done)


def rebuild(book,samples,ledger,programs,joint=None):
    check(set(book)=={"plan","closed","cells"} and set(book["cells"])==set(s.ORDER),"evidence roster")
    plan = pin(book["plan"])
    spec = s.protocol(programs,archive.BINARY)
    profile = stats_record(samples["stats.tsv"],ledger,joint)
    def cell(label):
        arm = label[-1]
        return rebuild_cell(book["cells"][label],label,plan,spec["arms"][arm]["writer"],
                            samples[label+"-build.tsv"],samples[label+"-disk.tsv"],
                            samples["stats.tsv"],profile)
    result = audit.comparison(plan,[cell(label) for label in s.ORDER])
    check(sha(packed(result))==pin(book["closed"]),"original closed digest")
    return result


def project(root,mark,closed,programs):
    """Holder only. No path, diagnostic or host field can flow through the public schema."""
    direct(root)
    audit.exact(root,{"plan.json","closed.json",*s.ORDER})
    plan = load(root/"plan.json",pin(mark))
    policy = s.protocol(programs,archive.BINARY)
    check(plan["kit"]==archive.PROTOCOL and plan["host"]["machine"]=="arm64"
          and plan["programs"]==programs and plan["fused_sha"]==archive.BINARY
          and plan["hdt"][2]==i.HDT_B and plan["free_B"]>=s.MINIMUM
          and packed(plan["spec"])==packed(policy),"private registration")
    accepted = audit.prefix(root,plan,mark)
    result = audit.comparison(mark,accepted)
    check(read(root/"closed.json",pin(closed))==packed(result),"private close")
    samples,cells = {},{}
    for label,entry in zip(s.ORDER,accepted,strict=True):
        base = root/label
        record = base/"record"
        report = entry["summary"]
        seal = archive.manifest(read(record/"SEAL",report["record"]))
        build = load(record/"build.json",seal["build.json"])
        first, = [k for k in ("producer","writer") if sha(monitor(build,k))==report["stdout"]]
        cells[label] = dict(start=seal["start.json"],admission=seal["admission.json"],first=first,
                            build=build,wall_ns=report["wall_ns"],producer=report["producer"],
                            release=entry["release"])
        samples[label+"-build.tsv"] = read(record/"build.tsv",seal["build.tsv"],32*MiB)
        samples[label+"-disk.tsv"] = read(base/"disk.tsv",report["disk"]["sha256"],4*MiB)
        if label.endswith("B"):
            data = read(record/"stats.tsv",seal["stats.tsv"],s.STAT_B)
            check(samples.setdefault("stats.tsv",data)==data,"treatment diagnostics differ")
    return dict(plan=mark,closed=closed,cells=cells),samples
