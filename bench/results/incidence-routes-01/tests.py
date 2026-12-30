"""Independent refusal and boundary probes against ephemeral object copies."""
from copy import deepcopy
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))

from audit import lifecycle, stats
from exposure import credited
from records import decode, one, protocol, require


def refused(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return 1
    raise AssertionError("accepted a malformed record")


def probes(data):
    campaign, roster, runs, _ = data
    failed = 0
    for key,wrong in [
        ("group","optimized"), ("delivery","unbounded"), ("cool",False),
        ("recycle_every",1), ("owned",True), ("pages","on")
    ]:
        edited = deepcopy(campaign)
        edited["design"][key] = wrong
        failed += refused(protocol,edited,roster)
    for key,wrong in [("variant","domain"),("trace",True)]:
        edited = deepcopy(campaign)
        edited["design"]["treatment"][key] = wrong
        failed += refused(protocol,edited,roster)
    for key,wrong in [("max_bytes",0),("max_rows",100001),("threads",2),("timeout",59)]:
        edited = deepcopy(campaign)
        edited["design"]["limits"][key] = wrong
        failed += refused(protocol,edited,roster)
    edited = deepcopy(campaign)
    edited["design"]["jobs"].reverse()
    failed += refused(protocol,edited,roster)
    failed += refused(protocol,campaign,roster[:-1])
    failed += refused(protocol,campaign,[roster[1],*roster[1:]])
    mutations = (
        (0,"ok",dict(answer=1)), (0,"ok",dict(primary="mismatch")),
        (0,"ok",dict(primary="unverified")), (0,"ok",dict(secondary="match")),
        (0,"ok",dict(rows=100001,reported_rows=100001)), (1,"ok",dict(bytes=33554433)),
        (0,"ok",dict(issued=False)), (0,"ok",dict(position=2)), (0,"ok",dict(sweep=1)),
        (0,"ok",dict(wall_ns=0)), (0,"ok",dict(call_ns=1)),
        (0,"ok",dict(native_ns=10**16)), (0,"ok",dict(reported_rows=7)),
        (1,"ok",dict(http_status=503)), (1,"timeout",dict(http_status=200)),
        (0,"unissued",dict(wall_ns=0)), (0,"unissued",dict(native_ns=0)),
        (0,"unissued",dict(call_ns=0)), (0,"unissued",dict(start=1)),
        (0,"unissued",dict(reason=None)), (0,"unissued",dict(issued=True)),
        (0,"client_timeout",dict(aborted=False)), (0,"client_timeout",dict(native_ns=1)),
        (0,"transport_error",dict(worker_exit=-15)), (0,"transport_error",dict(guard=None)),
        (1,"oversized_rows",dict(minimum_rows=100000)),
        (2,"oversized_bytes",dict(minimum_bytes=33554432)),
        (2,"unsupported_bnode",dict(answer=0)), (2,"unsupported_bnode",dict(wire_status="rejected")),
        (2,"memory_limit",dict(primary="match")), (2,"timeout",dict(rows=0)),
    )
    for idx,status,changes in mutations:
        r = next(r for r in runs[idx] if r["status"] == status)
        failed += refused(one,r | changes,roster[r["position"]-1],idx)
    for changes in (dict(closed=False),dict(activation="trace"),dict(allocation_failures=[]),
                    dict(start=0),dict(exit=0),dict(guard=None)):
        sw = deepcopy(campaign["sweeps"][0])
        sw["segments"][-1].update(changes)
        failed += refused(lifecycle,sw,runs[0])
    require(stats(range(100,0,-1)) == dict(n=100,sum=5050,p50=50,p95=95,p99=99),"rank boundary")
    require(stats([7]) == dict(n=1,sum=7,p50=7,p95=7,p99=7) and stats([]) == dict(n=0,sum=0),
            "short cohort")
    candidate = runs[0][0]
    require(credited(candidate,candidate["wall_ns"]) and not credited(candidate,candidate["wall_ns"]-1)
            and not credited(runs[0][1],10**16), "deadline credit")
    require(failed == 52,"refusal test count")
    return failed


if __name__ == "__main__":
    print(f"Rejected {probes(decode())} malformed variants and passed rank and deadline probes.")
