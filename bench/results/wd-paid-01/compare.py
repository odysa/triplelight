"""Optional repository check against the two earlier public panels, without regrading answers."""
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import observations as o
from replay import outputs

SWITCHES = "b3d9d593f38e67cc8828e261fb74e81f2c580ce7a61c4fc68c763de62da7c4f0"
GUARDS = "c9c008920395fe4954aa3f8495de228f4680f945979effd5c198e48cbc179276"


def historical(name, pin):
    raw = (o.ROOT.parent / name).read_bytes()
    o.check(sha256(raw).hexdigest() == pin, "historical packet changed")
    return json.loads(gzip.decompress(raw) if name.endswith(".gz") else raw)


def result(row):
    return row["case"], row["status"], row.get("typed_rows"), row.get("trace")


def compare(data, switches, guards):
    outputs(data)
    current = {(s["mode"], s["arm"]): s for s in data["sessions"]}
    earlier = {(s["mode"], s["arm"]): s for s in switches["sessions"]}
    o.check(tuple(guards["answers"]) == o.CASES, "older panel order")
    for mode in o.MODES:
        settings = [s for (api, arm), s in earlier.items() if api == mode and arm != "gate"]
        o.check(len(settings) == 15, "earlier panel size")
        for s in settings:
            o.check(tuple(x["case"] for x in s["samples"]) == o.CASES, "earlier panel order")
            o.check(all(s["samples"][k]["status"] == "memory_limit" for k in (5, 7)),
                    "earlier memory refusals")
        for new, old in (("gate", "gate"), ("A", "X-combined")):
            a, b = current[mode, new], earlier[mode, old]
            o.check(a["options"] == b["settings"], "requested options")
            o.check([result(x) for x in a["samples"]] == [result(x) for x in b["samples"]],
                    "prior switch status, row count or trace")
        for arm, worker in (("B", "J71"), ("C", "W5")):
            old = guards["builds"][worker]["runs"][mode + "/both"]["observations"]
            changed = []
            for x in current[mode, arm]["samples"]:
                key = x["case"]
                state, answer, trace_key = old[key]
                o.check((state, answer[0] if answer else None) == (x["status"], x.get("typed_rows")),
                        "historical outcome")
                trace = guards["traces"][trace_key]
                shared = {k: v for k, v in x["trace"].items() if k != "error"}
                if trace != shared:
                    changed.append(key)
                    event, = trace["physical"]
                    o.check((event["axis"], event["mode"], event["outcome"], event["consumer"]) ==
                            ("product", "anchors", "accepted", "select"), "prior product evidence")
                    o.check(event["counters"]["out"] == 1134 and not x["trace"]["physical"],
                            "missing product contrast")
            o.check(changed == (["c2rpqs/176"] if arm == "B" else []), "unexpected trace difference")


if __name__ == "__main__":
    compare(o.read(), historical("wd-switches-01/observations.json.gz", SWITCHES),
            historical("wd-guards-01/evidence.json", GUARDS))
    print("In all 15 earlier settings both new targets failed on memory under both interfaces.")
    print("Both interfaces agree with earlier gate and combined-switch records.")
    print("C reproduces the earlier eight outcomes with both empty proofs.")
    print("B shares all eleven outcomes with the experimental build. Only c2rpqs/176 differs in trace fields.")
