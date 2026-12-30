"""One serial HDT-pipe campaign on one Darwin boot. Each arm is a separate invocation."""
import argparse
import os
from pathlib import Path
import shutil
import sys
from time import monotonic_ns

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit
import host
import identity as i
import payload
import spec as s
from strict import check, direct, load, packed, pin, read, save, sha


def plan_for(args):
    root = direct(args.out)
    plan = load(root/"plan.json",pin(args.plan))
    check(plan["kit"]==args.kit and plan["free_B"]>=s.MINIMUM and plan["hdt"][2]==i.HDT_B
          and packed(plan["spec"])==packed(s.protocol(plan["programs"],plan["fused_sha"])),
          "campaign registration")
    return root,plan


def next_arm(root,plan,mark):
    with host.locked(root,plan) as (locks,again):
        previous = audit.prefix(root,plan,mark)
        rank = len(previous)
        check(rank<len(s.ORDER), "campaign complete")
        audit.exact(root,["plan.json",*s.ORDER[:rank]])
        label = s.ORDER[rank]
        arm = label[-1]
        cell = root/label
        cell.mkdir(mode=0o700)
        stage = "reserve"
        try:
            save(cell/"begin.json",dict(label=label,plan=mark))
            host.reserve(root)
            record,work = cell/"record",cell/"work"
            record.mkdir()
            work.mkdir()
            stage = "worker"
            print("started",label,flush=True)
            host.guard(root,label,mark,locks)
            stage = "admission"
            start = monotonic_ns()
            payload.layout(work,arm)
            receipt = read(work/"map/stream.json",i.RECEIPT,692)
            audit.put(record/"stream.json",receipt)
            stats = b""
            if arm=="B":
                stats = read(work/s.STATS,limit=s.STAT_B)
                audit.put(record/"stats.tsv",stats)
            proof = payload.verify_files(work,arm,stats)
            save(record/"admission.json",proof)
            audit.seal_record(record,arm)
            summary = audit.verified(cell,plan,mark,label)
            if rank==2:
                check(summary["stats"]==previous[1]["summary"]["stats"],"treatment reproducibility")
            again()
            check(read(root/"plan.json",mark)==packed(plan), "registration changed")
            audit.exact(cell,(audit.CELL-{"verified.json","accepted.json"})|{"work"})
            verified = save(cell/"verified.json",summary)
            check(read(cell/"verified.json",verified)==packed(summary), "verification persistence")
            verified_at = monotonic_ns()
            stage = "release"
            payload.reclaim(work,arm,proof)
            end = monotonic_ns()
            audit.exact(cell,audit.CELL-{"accepted.json"})
            token = save(cell/"accepted.json",dict(verified=verified,admit_ns=verified_at-start,
                         release_ns=end-verified_at,free_B=shutil.disk_usage(cell).free))
        except BaseException as error:
            save(cell/"stop.json",dict(plan=mark,label=label,stage=stage,
                                      error=type(error).__name__,remaining=list(s.ORDER[rank+1:])))
            raise
        print("accepted",label,token,"wall_ns",summary["wall_ns"],flush=True)


def final(root,plan,mark,closed=None,joint=None):
    names = {"plan.json",*s.ORDER}
    if closed is None:
        with host.locked(root,plan) as (_,again):
            audit.exact(root,names)
            result = audit.comparison(mark,audit.prefix(root,plan,mark))
            again()
            token = save(root/"closed.json",result)
        print("closed",token,flush=True)
    else:
        audit.exact(root,names|{"closed.json"})
        result = audit.comparison(mark,audit.prefix(root,plan,mark,joint))
        check(read(root/"closed.json",pin(closed))==packed(result), "closing receipt")
        print("verified",closed,flush=True)
    print(packed(result["pairs"]).decode(),end="")


def status(root,plan,mark):
    states = {}
    for label in s.ORDER:
        cell = root/label
        if not os.path.lexists(cell):
            state = "unissued"
        elif (cell/"stop.json").is_file():
            state = load(cell/"stop.json")
        elif (cell/"accepted.json").is_file():
            state = "accepted marker"
        else:
            state = "incomplete"
        states[label] = state
    print(packed(dict(plan=mark,order=plan["spec"]["order"],states=states,
                      closed_marker=(root/"closed.json").is_file())).decode(),end="")
    raise SystemExit(1)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--kit",required=True)
    cmds = parser.add_subparsers(dest="op",required=True)
    freeze = cmds.add_parser("freeze",allow_abbrev=False)
    freeze.add_argument("out",type=Path)
    for key in ("guard","prior","bin","fused","source"):
        freeze.add_argument("--"+key,type=Path,required=True)
    freeze.add_argument("--bin-sha",default=s.BIN)
    freeze.add_argument("--fused-sha",required=True)
    freeze.add_argument("--rehearse",action="store_true")
    for op in ("arm","close","replay","status"):
        cmd = cmds.add_parser(op,allow_abbrev=False)
        cmd.add_argument("out",type=Path)
        cmd.add_argument("plan")
        if op=="replay":
            cmd.add_argument("closed")
            cmd.add_argument("--joint",type=Path)
    args = parser.parse_args()
    host.source_check(args.kit)
    if args.op=="freeze":
        plan = host.enroll(args)
        if args.rehearse:
            print("preflight only",plan["free_B"],"free bytes, no enrollment")
            return
        root = Path(plan["output"])
        root.mkdir(mode=0o700)
        print("plan",save(root/"plan.json",plan),flush=True)
        return
    root,plan = plan_for(args)
    if args.op=="arm":
        next_arm(root,plan,args.plan)
    elif args.op=="status":
        status(root,plan,args.plan)
    elif args.op=="close":
        final(root,plan,args.plan)
    else:
        final(root,plan,args.plan,args.closed,args.joint)


if __name__=="__main__":
    main()
