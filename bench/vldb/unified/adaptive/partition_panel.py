"""Star covers for paired Boolean products over immutable rank matrices."""
import json
import struct

import certify_panel as board
import disk_panel
from panel import require
import partition_check as model
import screen_panel
import transmit_check
import transmit_panel as physical

VERSION="tl-rank-products-1"
READERS=("inverse","funded",*model.POLICIES)


def plans(modes):
    once=[physical.task(m,r) for m in modes for r in READERS]
    return once+once[::-1]


def verify(row,build,accepted,positive):
    mode,_,reader=row["task"].partition("+")
    actual=row["events"][0]
    if reader not in model.POLICIES:
        if reader:
            require(not any(v for k,v in actual.items() if k.startswith("factor_") and k!="factor_rows")
                    and actual["factor_rows"]==[0]*6,"unexpected products")
        return physical.verify(row,build,accepted,positive)
    forecast=build["forecast"]
    prediction=forecast["methods"][mode]
    transfer=prediction["transfer"][reader]
    expected=dict(prediction,summary=dict(prediction["summary"],**transfer))
    def count(field):
        return actual["factor_"+field]
    require(actual["decoded"]==actual["selected_events"] and not actual["ordinary"],"edge expansion")
    require(count("arcs")<=64*count("classes") and (reader=="cover" or not count("arcs")) and
            count("row_terms")<=count("chosen") and count("active")<=count("ranks")
            and count("strict")<=count("hybrid") and count("updates")<=count("ranks"),"basis")
    minimum=(8*(count("planning")+count("arcs")+count("ranks"))+count("parts")
             +32*(count("deposits")+count("splits"))+40*count("tests"))
    require(count("peak")<=65536 and bool(count("peak"))==bool(count("parts"))
            and count("reads")>=minimum and actual["local_read_bytes"]>=count("reads")
            +24*count("ranks")+16*count("updates"),"local charge")
    return board.verify_steps(row,expected,forecast["oracle"]["optimum"],accepted,positive)


def compare(methods,layout):
    for mode in physical.MODES[layout]:
        base,*reference=methods[mode]["events"]
        for reader in READERS[1:]:
            result,*rounds=methods[physical.task(mode,reader)]["events"]
            screen_panel.same(result,base,
                              ("arrival_digest","arrivals","mass","accepted","bytes","images",
                               "directory","seeks","leaves","layers","rounds","peak_children"))
            require(rounds==reference,"changed layer receipt")
        by_reader=[methods[physical.task(mode,r)]["events"][0] for r in model.POLICIES]
        rows,columns,choice=by_reader
        require(rows["factor_deposits"]<=choice["factor_deposits"]<=columns["factor_deposits"]
                and choice["factor_tests"]<=min(rows["factor_tests"],columns["factor_tests"]),
                "cover dominance")
        require(len({r["local_read_bytes"]-r["factor_reads"] for r in by_reader})==1,
                "unpriced projection difference")
    for i in range(1,len(physical.MODES[layout])):
        for reader in READERS:
            earlier,later=[methods[physical.task(m,reader)]["events"] for m in physical.MODES[layout][i-1:i+1]]
            board.dominates(later,earlier)


class Trial:
    version=VERSION
    cases=(*physical.CASES,"hybrid")
    layouts=list(physical.MODES)
    plans={key:plans(modes) for key,modes in physical.MODES.items()}
    readers=READERS
    verify=staticmethod(verify)
    compare=staticmethod(compare)

    @staticmethod
    def fixture(case,source,folder):
        if case!="hybrid":
            return physical.Trial.fixture(case,source,folder)
        # Under the unchanged 17x17 sampler, every 64th edge is a root
        # pair. Five consecutive sources feed a compressible interval.
        rows=[]
        for x in range(8):
            hits=[100+i for i,bits in enumerate([1,2,3,20,24]) if bits>>x&1]
            values=[10+x,*hits,*range(10000+64*x,10063+64*x-len(hits))]
            rows.extend((x,7,y) for y in values)
        rows.extend((100+i//51,7,200+i%51) for i in range(256))
        rows.extend((300+i//64,7,20000+i) for i in range(256))
        require(len(rows)==1024 and rows==sorted(set(rows)),"fixture ordering")
        path=folder/"rows.bin"
        path.write_bytes(b"".join(struct.pack("<3Q",*r) for r in rows))
        return path,dict(rows=len(rows),dump_sha256=disk_panel.sha(path))

    def forecast(self,head,row,src,image,tree,request):
        layout=row["arm"]
        if layout=="plain":
            self.fragments={}
            p=request[0]["predicate"]
            self.index,row["fragments"]=transmit_check.audit(
                src,image,request[0]["rows"],head["cap"],p,head["prices"],
                model.recognize(p,self.fragments))
            require(all(self.index[begin][2] is None for begin in self.fragments),"overlapping fields")
        row["forecast"]=model.forecast(src,tree,head["cap"],request,layout,
                                       physical.MODES[layout],self.index,self.fragments)


def replay(path):
    yield from physical.replay(path,Trial)


def main():
    args=board.arguments(__doc__,Trial.cases)
    if not args.replay:
        board.measure(args,Trial())
    print(json.dumps(list(replay(args.ledger)),indent=2))


if __name__=="__main__":
    main()
