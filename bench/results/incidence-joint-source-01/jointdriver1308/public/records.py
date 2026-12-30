"""Derive all admitted records, summary tables and paired ratios from worker receipts."""
from decimal import Decimal, localcontext
from common import (MIB, NS, OUTPUTS, POLICY, SEAL, SEG, SOURCES, VERSION,
                    digest, encode, need, number, pin, schedule)
from truth import authority, row

FORWARD = "trial mode frames n q11 decode_ns bytes scratch_bytes axis_bytes lookup_bytes"
WIRE = "trial mode frames n nnz q11 decode_ns bytes scratch_bytes"
CALLS = "job block arm mode trial interval decode_ns bytes scratch_bytes axis_bytes lookup_bytes"
PROCESS = "job worker arm mode block wall_ns user_us system_us rss_bytes minor major"


def plan(kit, kind, binaries, witness, hp, platform):
    need(kind in SEG and set(binaries) == set(SOURCES), "workload")
    for size, token in binaries.values():
        number(size, 1, 32*MIB)
        pin(token)
    need(len({p for n, p in binaries.values()}) == 3, "three distinct programs")
    need(platform == ["darwin", "arm64"] or (kind == "tiny" and platform[0] in ("darwin", "linux")),
         "acquisition platform")
    authority(kind, hp, witness)
    return dict(version=VERSION, kit=pin(kit), profile=kind, platform=platform, tools=binaries,
                seg=SEG[kind], sources=SOURCES, hist_pin=hp, authority=witness,
                acquire=schedule("acquire"), time=schedule("time"), limits=POLICY)


def valid_plan(kit, d):
    expected = plan(kit, d["profile"], d["tools"], d["authority"], d["hist_pin"], d["platform"])
    need(encode(d) == encode(expected), "registration drift")


def receipt(job, worker, previous):
    fields = {"job", "killed", "start_ns", "end_ns", "wall_ns", "exit", "user_us",
              "system_us", "minor", "major", "rss_bytes"}
    need(set(worker) == fields and encode(worker["job"]) == encode(job), "incorrect worker")
    need(worker["killed"] is False and number(worker["exit"]) == 0, "refused worker")
    start = number(worker["start_ns"], previous)
    end = number(worker["end_ns"], start+1, POLICY["ttl_s"]*NS)
    need(number(worker["wall_ns"], 1, job["timeout"]*NS) == end-start, "elapsed time")
    number(worker["rss_bytes"], 1, POLICY["peak_bytes"])
    for field in ("minor", "major", "user_us", "system_us"):
        number(worker[field])
    return end


def trials(job, worker, text, facts, graph_bytes):
    mode, arm = job["mode"], job["arm"]
    fields = (FORWARD if arm == "direct" else WIRE).split()
    lines = text.encode("ascii").splitlines(keepends=True)
    need(len(lines) == 4 and lines[0] == row(fields), "trial framing")
    total = facts["totals"]
    answer = []
    for i, line in enumerate(lines[1:]):
        parts = line[:-1].decode().split("\t")
        values = [v if j == 1 else number(int(v)) for j, v in enumerate(parts)]
        t = dict(zip(fields, values, strict=True))
        need(line == row(values) and t["mode"] == mode and t["trial"] == i and
             t["frames"] == total["predicates"] and t["n"] == total["triples"]
             and t["q11"] == total["answer"] and 0 < t["decode_ns"] <= worker["wall_ns"],
             "query answer, coverage or clock")
        if arm == "direct":
            need(t["bytes"] == graph_bytes and 0 < t["axis_bytes"] < graph_bytes and
                 0 < t["lookup_bytes"] <= t["scratch_bytes"], "direct resources")
        else:
            need(t["bytes"] == facts["files"]["wire/"+arm+".bin"][0] and
                 t["nnz"] == facts["queries"]["nnz"] and
                 (arm != "sparse" or t["scratch_bytes"] == 0), "wire resources")
        need(t["scratch_bytes"] <= POLICY["peak_bytes"], "scratch ceiling")
        answer.append(t)
    need(sum(x["decode_ns"] for x in answer) <= worker["wall_ns"], "overlapping timers")
    return answer


def ratio(a, b):
    with localcontext() as ctx:
        ctx.prec = 50
        return format(Decimal(a)/Decimal(b), ".6f")


def paired(series):
    table = bytearray(row("mode numerator denominator basis b1_a b1_b b2_a b2_b b1_ratio b2_ratio paired_geo".split()))
    for mode in ("q11", "batch"):
        for a, b in (("direct","sparse"), ("direct","adaptive"), ("sparse","adaptive")):
            for basis in ("warmup_ns", "pooled_ns", "wall_ns"):
                x, y, z, t = (series[block, arm, mode][basis] for block in (1, 2) for arm in (a, b))
                with localcontext() as ctx:
                    ctx.prec = 50
                    geo = (Decimal(x*z)/Decimal(y*t)).sqrt()
                    table += row([mode, a, b, basis, x, y, z, t, ratio(x,y), ratio(z,t), format(geo, ".6f")])
    return bytes(table)


def projected_inputs(p):
    result = dict(p["tools"], seg=p["seg"])
    if p["profile"] == "real":
        # Lengths and identities are coordinates of the historical authority.
        from common import parse_manifest
        marks = parse_manifest(p["authority"]["inventory"].encode())
        result.update({"hist/"+k: [None, v] for k, v in (marks | {SEAL:p["hist_pin"]}).items()})
    return result


def artifacts(kit, tracks, facts, parent=None):
    """All reproducible files except the registration and authenticated numeric payloads."""
    phase = "acquire" if parent is None else "time"
    need(set(tracks) == {"header","before","after","events"}, "receipt fields")
    h = tracks["header"]
    p = h["plan"]
    valid_plan(kit, p)
    need(set(h) == {"phase","plan","parent","registration","registration_bytes"}
         and h["phase"] == phase and h["parent"] == (None if not parent else parent["pin"]),
         "phase lineage")
    pin(h["registration"])
    number(h["registration_bytes"], 1, 8*MIB)
    initial = projected_inputs(p)
    if parent:
        prior = parent["header"]
        need(h["registration"] == prior["registration"] and h["registration_bytes"] == prior["registration_bytes"]
             and encode(p) == encode(prior["plan"]), "changed registration")
        initial.update({"acquire/"+k:v for k,v in parent["files"].items()})
    before, after = tracks["before"], tracks["after"]
    for observation in (before, after):
        need(set(observation) == {"files","ns"}, "input observation")
        number(observation["ns"], 1)
        files = observation["files"]
        need(files.keys() == initial.keys(), "input set")
        for name, (size, mark) in initial.items():
            actual, value = files[name]
            number(actual, 0)
            need(mark == value and (size is None or size == actual), "input descriptor")
    need(encode(before["files"]) == encode(after["files"]), "posthash disagreement")
    if parent:
        need(all(before["files"][k] == v for k,v in parent["inputs"].items()), "input size drift")
    output = {"header.json":encode(h), "before.json":encode(before), "after.json":encode(after)}
    jobs = schedule(phase)
    series, work = {}, {}
    proc = bytearray(row(PROCESS.split()))
    calls = bytearray(row(CALLS.split()))
    previous = before["ns"]
    for job, packet in zip(jobs, tracks["events"], strict=True):
        need(set(packet) == {"rc","stdout"}, "job packet")
        worker, text = packet["rc"], packet["stdout"]
        previous = receipt(job, worker, previous)
        stem = "events/"+job["key"]
        output[stem+".json"] = encode(worker)
        output[stem+".out"] = text.encode("ascii")
        output[stem+".err"] = b""
        proc += row([job["key"], job["worker"], job.get("arm","-"), job.get("mode","-"),
                     job.get("block","-"), *(worker[k] for k in PROCESS.split()[5:])])
        if phase == "acquire":
            need(text == "", "expected silent success")
            continue
        b, arm, mode = job["block"], job["arm"], job["mode"]
        results = trials(job, worker, text, facts, p["seg"][0])
        for result in results:
            i = result["trial"]
            fields = [result.get(k, "-") for k in CALLS.split()[6:]]
            key = (arm, "-" if arm == "direct" else mode)
            need(work.setdefault(key, fields[1:]) == fields[1:], "changing scratch or extent")
            calls += row([job["key"], b, arm, mode, i, "warmup" if not i else "measured", *fields])
        series[b,arm,mode] = dict(warmup_ns=results[0]["decode_ns"],
                                  pooled_ns=sum(t["decode_ns"] for t in results[1:]),
                                  wall_ns=worker["wall_ns"])
    need(previous + after["ns"] <= POLICY["ttl_s"]*NS, "controller deadline")
    output["process.tsv"] = bytes(proc)
    if parent:
        output["calls.tsv"] = bytes(calls)
        output["paired.tsv"] = paired(series)
    process = [a["rc"] for a in tracks["events"]]
    summary = dict(profile=p["profile"], phase=phase, complete=True, workers=len(process),
                   prehash_ns=before["ns"], posthash_ns=after["ns"],
                   sum_process_ns=sum(a["wall_ns"] for a in process),
                   max_process_rss=max(a["rss_bytes"] for a in process),
                   input=p["seg"], proof=facts)
    if parent:
        aggregate = {}
        for mode in ("q11","batch"):
            for arm in ("direct","sparse","adaptive"):
                agg = {}
                for field in ("warmup_ns", "pooled_ns", "wall_ns"):
                    agg[field] = sum(series[b,arm,mode][field] for b in (1,2))
                agg["max_rss_bytes"] = max(w["rss_bytes"] for w in process
                                            if w["job"]["mode"] == mode and w["job"]["arm"] == arm)
                aggregate[arm+"-"+mode] = agg
        summary["sessions"] = aggregate
        summary["measured_sweeps_per_arm_mode"] = 4
        summary["warmups_per_arm_mode"] = 2
    else:
        summary["forward_process_ns"] = process[0]["wall_ns"]
        summary["reverse_process_ns"] = process[1]["wall_ns"]
        summary["jointwire_build_both_process_ns"] = process[3]["wall_ns"]
        summary["remaining_worker_check_ns"] = process[2]["wall_ns"]+sum(w["wall_ns"] for w in process[4:])
    output["summary.json"] = encode(summary)
    return output


def ledger(kit, tracks, facts, parent=None):
    outputs = artifacts(kit, tracks, facts, parent)
    h = tracks["header"]
    files = {key: [len(val), digest(val)] for key, val in outputs.items()}
    files["registration.json"] = [h["registration_bytes"], h["registration"]]
    if parent is None:
        need(set(facts["files"]) == set(OUTPUTS), "builder inventory")
        files.update(facts["files"])
    manifest = "".join(f"{files[name][1]}  {name}\n" for name in sorted(files)).encode("ascii")
    files[SEAL] = [len(manifest), digest(manifest)]
    return dict(files=files, pin=digest(manifest), header=h, inputs=tracks["before"]["files"],
                tables={k:v for k,v in outputs.items() if "/" not in k and k not in
                        ("header.json", "before.json", "after.json")})
