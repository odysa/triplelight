"""Offline toy receipts. No native code or acquisition."""
import audit
import measure
import proofreader
import receipt
import report
import spec as s
from strict import check,packed,sha


def refuse(fn,*args):
    try:
        fn(*args)
    except ValueError:
        return
    raise ValueError("accepted a negative control")


def trace(arm,size):
    start = dict.fromkeys(measure.COLUMNS,0)
    finish = start.copy()
    start.update(elapsed_ns=3,rss_sum_B=4096,producer_rss_B=1024,importer_rss_B=2048,
                 writer_rss_B=1024,free_B=s.MINIMUM)
    finish.update(elapsed_ns=88,free_B=s.OUTER)
    for key,length in measure.limit(arm,size).items():
        finish[key+"_logical_B"] = length
        finish["logical_B"] += length
        alloc = 512*((length+511)//512)
        finish[key+"_allocated_B"] = alloc
        finish["allocated_B"] += alloc
    return report.table(" ".join(measure.COLUMNS),[list(row.values()) for row in (start,finish)])


def arm(label,wall):
    who = label[-1]
    stats = b"toy" if who=="B" else b""
    times = {k:1 for k in proofreader.TIMES}
    times.update(wall_ns=40,preflight_ns=1)
    usage = {k:dict(exit=0,rss_B=1024,user_s=0.1,sys_s=0.2,done_ns=j)
             for k,j in (("writer",60),("producer",65))}
    phase = dict(begin_ns=1,elapsed_ns=93,complete=True,usage=usage)
    cell = dict(start="1"*64,admission="2"*64,first="writer",build=phase,wall_ns=wall,producer=times,
                release=dict(verified="0"*64,admit_ns=3,release_ns=2,free_B=s.OUTER))
    disk = f"elapsed_ns\tfree_B\n2\t{s.MINIMUM}\n200\t{s.OUTER}\n".encode()
    profile = {"totals":{"cells":1,"visits":1,"skipped":1}}
    other = (label,"3"*64,"4"*64,trace(who,len(stats)),disk,stats,profile)
    item = receipt.recover(cell,*other)
    check(item["stdout"]==sha(("build start\nbuild "+str(phase)+"\n").encode()),"monitor order")
    cell["release"]["verified"] = sha(packed(item))
    refuse(receipt.rebuild_cell,cell|dict(first="producer"),*other)
    refuse(receipt.rebuild_cell,cell|dict(host="private"),*other)
    refuse(receipt.rebuild_cell,cell|dict(build=phase|dict(argv=["hidden"])),*other)
    return receipt.rebuild_cell(cell,*other)


def main():
    import tests
    tests.joints()
    tests.trace("A")
    tests.trace("B")
    values = [100,109,112,109]
    result = audit.comparison("3"*64,[arm(k,w) for k,w in zip(s.ORDER,values,strict=True)])
    check(report.crossed(values)[:8]==[100,109,9,109,112,3,6,12],"crossing direction")
    check(all(row[-1]==0 and row[3]==30 for row in report.residuals(values)),"linear drift")
    check([r[-1] for r in report.residuals([101,109,112,109])]==[1,-3,3,-1],"residual sign")
    view = report.campaign(result)
    check(len(view["phases.tsv"].splitlines())==5 and len(view["processes.tsv"].splitlines())==9,
          "all slots and both direct workers")
    check(receipt.workspace(dict(edges=1,objects=1,bitmap=8,counters=4),dict(charged=32<<20))
          ==(40<<20)+24,"fused workspace")
    check(b"0-A / 1-B" in report.overview("9"*64,dict(plan="3"*64,closed="5"*64),result),
          "both chronological pairs")
