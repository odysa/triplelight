"""Separate admission, acquisition, warm sweeps, replay and redacted local export."""
import argparse
import gzip
import os
from pathlib import Path
import shutil
import re
import signal
import sys
from time import monotonic_ns as now

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (BAD, HOME, KIT, MIB, NS, POLICY, SEAL, SEG, SOURCES, digest, encode, fresh,
                    load, need, physical, pin, save, schedule, seal, sha, signed, stamp, verify)
from records import artifacts, ledger, plan, projected_inputs, receipt, trials, valid_plan
from supervise import acquired, entries, free, guarded, layout, machine, observe
from truth import authority, prove


def freeze(args):
    host = machine(args.kind)
    files, witness = entries(args)
    tools = {k: layout(files)[k] for k in SOURCES}
    public = plan(args.kit, args.kind, tools, witness, args.hist[1] if args.hist else None, host[:2])
    reg = dict(plan=public, files=files, boot=host, python=list(sys.version_info[:2]))
    with guarded(files):
        validate_reg(args.kit, reg)
    target = fresh(args.out)
    if args.hist:
        need(not target.is_relative_to(physical(args.hist[0])), "output in histogram")
    return dict(registration=signed(target, reg), profile=args.kind, sources=SOURCES,
                acquisition=len(public["acquire"]), workers=len(public["time"]))


def validate_reg(kit, reg):
    need(set(reg) == {"plan", "files", "boot", "python"}, "registration fields")
    p = reg["plan"]
    valid_plan(kit, p)
    need(reg["python"] in ([3,12], [3,14]) and reg["boot"][:2] == p["platform"], "runtime")
    pin(reg["boot"][2])
    expected = projected_inputs(p)
    observed = layout(reg["files"])
    need(observed.keys() == expected.keys(), "frozen inputs")
    for name, (size, token) in expected.items():
        n, value = observed[name]
        need((size is None or size == n) and token == value, "frozen identity")


def registration(kit, path, mark):
    file = physical(path)
    need(sha(file, 8*MIB) == pin(mark), "registration pin")
    reg = load(file)
    need(digest(encode(reg)) == mark, "registration changed")
    validate_reg(kit, reg)
    return reg


def facts(root, p):
    source = authority(p["profile"], p["hist_pin"], p["authority"])
    with (root/"forward/joint.bin").open("rb") as stream:
        return prove(stream, p["profile"], source)


def captured(root, key):
    base = root/"events"/key
    need(base.with_suffix(".err").stat().st_size == 0, "unexpected stderr")
    out = base.with_suffix(".out")
    need(out.stat().st_size <= POLICY["stdio_bytes"], "unbounded stdout")
    return dict(rc=load(base.with_suffix(".json")), stdout=out.read_bytes().decode("ascii"))


def audit(kit, directory, mark, base=None):
    root = physical(directory)
    inventory = verify(root, mark)
    header = load(root/"header.json")
    reg = registration(kit, root/"registration.json", header["registration"])
    need(header["registration_bytes"] == (root/"registration.json").stat().st_size
         and encode(reg["plan"]) == encode(header["plan"]), "registration binding")
    p = reg["plan"]
    if base is None:
        proof, prior = facts(root, p), None
    else:
        proof, prior = base["proof"], base["ledger"]
    events = [captured(root, job["key"]) for job in schedule("time" if base else "acquire")]
    tracks = dict(header=header, before=load(root/"before.json"),
                  after=load(root/"after.json"), events=events)
    for k, v in layout(reg["files"]).items():
        need(tracks["before"]["files"][k] == v, "registered input observed")
    expected = ledger(kit, tracks, proof, prior)
    need({k:v[1] for k,v in expected["files"].items() if k != SEAL} == inventory and
         expected["pin"] == mark, "raw transcript replay")
    return dict(root=root, proof=proof, ledger=expected, tracks=tracks)


def validate_outputs(cwd, proof):
    for name, (size, token) in proof["files"].items():
        path = physical(cwd/name)
        need(stamp(path.lstat())[2] == size and sha(path) == token, "numerical disagreement "+name)


def launch(kit, regfile, regpin, dest, prior=None):
    reg = registration(kit, regfile, regpin)
    p = reg["plan"]
    need(machine(p["profile"]) == reg["boot"] and list(sys.version_info[:2]) == reg["python"],
         "changed boot or interpreter")
    phase = "time" if prior else "acquire"
    target = fresh(dest)
    for name, f in reg["files"].items():
        if name.startswith("hist/"):
            need(not target.is_relative_to(Path(f["path"]).parent), "output in parent receipts")
    parent = None
    if prior:
        parent = prior["ledger"]
        need(parent["header"]["registration"] == regpin and
             not target.is_relative_to(prior["root"]), "parent or destination")
    target.mkdir(mode=0o700)
    status = {job["key"]:"unissued" for job in schedule(phase)}
    try:
        start = now()
        free(target)
        header = dict(phase=phase, plan=p, parent=parent["pin"] if parent else None,
                      registration=regpin, registration_bytes=len(encode(reg)))
        save(target/"header.json", header)
        save(target/"registration.json", reg)
        (target/"events").mkdir()
        handles = reg["files"].copy()
        if prior:
            handles.update(acquired(prior["root"], parent["pin"]))
        cwd = prior["root"] if prior else target
        records = []
        with guarded(handles) as (steady, scan):
            before = scan()
            save(target/"before.json", before)
            previous = 0
            try:
                for job in schedule(phase):
                    key = job["key"]
                    status[key] = "attempted"
                    rc, text = observe(target, cwd, handles, job, start, steady)
                    previous = receipt(job, rc, previous)
                    if prior:
                        trials(job, rc, text, prior["proof"], p["seg"][0])
                    elif key == "02":
                        for name in ("joint.bin", "direct.tsv"):
                            need(sha(cwd/"forward"/name) == sha(cwd/"reverse"/name),
                                 "two-direction mismatch "+name)
                    status[key] = "returned"
                    records.append(dict(rc=rc, stdout=text))
            finally:
                after = scan()
                save(target/"after.json", after)
            proof = prior["proof"] if prior else facts(cwd, p)
            if not prior:
                validate_outputs(cwd, proof)
            steady()
        need(now()-start <= POLICY["ttl_s"]*NS, "phase overrun")
        tracks = dict(header=header, before=before, after=after, events=records)
        for name, body in artifacts(kit, tracks, proof, parent).items():
            if name.endswith((".tsv","summary.json")):
                save(target/name, body)
            else:
                need((target/name).read_bytes() == body, "evidence changed")
        verify(HOME, kit, KIT)
        expected = ledger(kit, tracks, proof, parent)
        from common import inventory
        need(inventory(target) == {k:v[1] for k,v in expected["files"].items() if k != SEAL},
             "unregistered artifacts")
        token = seal(target)
        need(token == expected["pin"], "final seal drift")
        return dict(phase=phase, evidence=token, workers=len(records), totals=proof["totals"],
                    occupancy=proof["queries"]["nnz"], selector=proof["selector"])
    except BaseException as exc:
        reason = dict(phase=phase, type=type(exc).__name__, reason=str(exc)[:1024], status=status)
        save(target/"failure.json", reason)
        token = seal(target, BAD)
        sys.stderr.buffer.write(encode(dict(incomplete=token, **reason)))
        raise


def publish(kit, base, timed, dest):
    out = fresh(dest)
    need(not any(out.is_relative_to(x["root"]) for x in (base,timed)), "do not alter raw evidence")
    out.mkdir(mode=0o700)
    capsule = dict(acquire=base["tracks"], time=timed["tracks"])
    # Only blinded names, public commitments, aggregate cells and protocol fields.
    need(not re.search(rb"/(?:users|home|private|tmp|volumes)/", encode(capsule), re.I), "private path")
    save(out/"receipt.json", capsule)
    for phase, trial in (("acquire",base), ("time",timed)):
        for name, body in trial["ledger"]["tables"].items():
            save(out/(phase+"-"+name), body)
    with (base["root"]/"forward/joint.bin").open("rb") as src, (out/"cells.gz").open("xb") as dest:
        with gzip.GzipFile(filename="", fileobj=dest, mode="wb", mtime=0, compresslevel=6) as z:
            shutil.copyfileobj(src,z,MIB)
    seal_body = dict(acquire=base["ledger"]["pin"], time=timed["ledger"]["pin"])
    save(out/"original.json", seal_body)
    return replay(kit, out, seal(out))


def replay(kit, directory, mark):
    out = physical(directory)
    manifest = verify(out, mark)
    capsule = load(out/"receipt.json")
    need(set(capsule) == {"acquire","time"}, "capsule")
    h = capsule["acquire"]["header"]
    p = h["plan"]
    valid_plan(kit, p)
    hist = authority(p["profile"], p["hist_pin"], p["authority"])
    with gzip.open(out/"cells.gz","rb") as data:
        proof = prove(data, p["profile"], hist)
    parent = ledger(kit, capsule["acquire"], proof)
    timed = ledger(kit, capsule["time"], proof, parent)
    pins = dict(acquire=parent["pin"], time=timed["pin"])
    need((out/"original.json").read_bytes() == encode(pins), "original manifests")
    expected = {"original.json","cells.gz","receipt.json"}
    for phase, trial in (("acquire",parent), ("time",timed)):
        for name, body in trial["tables"].items():
            leaf = phase+"-"+name
            need((out/leaf).read_bytes() == body, "released tables")
            expected.add(leaf)
    need(set(manifest) == expected, "release inventory")
    return dict(release=mark, **pins, frames=proof["totals"]["predicates"],
                q11=proof["totals"]["answer"], calls=36)


def arguments():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)
    for action, fields in {
        "sources":"forward reverse wire", "freeze":"kind out", "acquire":"reg regpin out",
        "time":"reg regpin acquire apin out", "check":"acquire apin",
        "publish":"acquire apin time tpin out", "replay":"out mark", "failed":"out mark"
    }.items():
        cmd = sub.add_parser(action, allow_abbrev=False)
        for name in ("kit "+fields).split():
            cmd.add_argument(name)
        if action == "freeze":
            cmd.add_argument("--seg", required=True)
            for worker in SOURCES:
                cmd.add_argument("--"+worker, required=True, nargs=2, metavar=("PATH","SHA"))
            cmd.add_argument("--hist", nargs=2, metavar=("ROOT","PIN"))
        if action == "check":
            cmd.add_argument("time", nargs="?")
            cmd.add_argument("tpin", nargs="?")
    return parser.parse_args()


def main():
    args = arguments()
    k = args.kit
    verify(HOME, k, KIT)
    a = args.command
    if a == "sources":
        for worker, digest_ in SOURCES.items():
            verify(physical(getattr(args, worker)), digest_, KIT)
        return SOURCES
    if a == "freeze":
        need(args.kind in SEG, "profile must be tiny or real")
        return freeze(args)
    if a == "acquire":
        return launch(k, args.reg, args.regpin, args.out)
    if a == "replay":
        return replay(k, args.out, args.mark)
    if a == "failed":
        verify(physical(args.out), args.mark, BAD)
        failure = load(physical(args.out)/"failure.json")
        sys.stderr.buffer.write(encode(dict(incomplete=args.mark, eligible=False, failure=failure)))
        raise SystemExit(1)
    base = audit(k, args.acquire, args.apin)
    if a == "time":
        return launch(k, args.reg, args.regpin, args.out, base)
    need(bool(args.time) == bool(args.tpin), "both timing arguments required")
    if not args.time:
        return dict(acquire=args.apin, proof=base["proof"])
    timed = audit(k, args.time, args.tpin, base)
    if a == "publish":
        return publish(k, base, timed, args.out)
    return dict(acquire=args.apin, time=args.tpin, proof=base["proof"])


if __name__ == "__main__":
    need(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
         and sys.version_info[:2] in ((3,12),(3,14)), "use Python 3.12 or 3.14 -IBS")
    def interrupt(signum, _):
        raise InterruptedError(f"signal {signum}")
    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig,interrupt)
    os.umask(0o077)
    sys.stdout.buffer.write(encode(main()))
