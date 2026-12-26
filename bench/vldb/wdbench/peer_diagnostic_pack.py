"""Regenerate the public record from the original small stage receipts only."""
import argparse
import gzip
import io
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import peer_diagnostic as replay
from peer_diagnostic import decode, encode, read, require, sha

SOURCE = "b4adbc44c4f9118a4ff4070c577768a76f38d8f6792859da33aa994c35c55133"
FIRST = "9d24212cd6528b8fc124d9c72869554ef0dd4954462e1d09e03c183755d6ad1d"
RETRY = "daae2b5ac218a4a4009632c032249f124270f861a29b44d92f3dfa72c13127c2"
TYPES = {
    "http://www.w3.org/2001/XMLSchema#decimal": "decimal",
    "http://www.w3.org/2001/XMLSchema#dateTime": "dateTime",
    "http://www.opengis.net/ont/geosparql#wktLiteral": "wkt",
    "http://www.w3.org/1998/Math/MathML": "math",
}
PROBE = ("alias81-01", "alias81-native01", "alias82-dump01", "alias82-compare01",
         "keys83-01", "lookup83-prep01")
EXCLUDED = {"multi.nt", "ours.nt", "their.nt", "collisions.tsv", "keys.tsv", "inputs.jsonl"}


def integers(pattern, text):
    match = re.fullmatch(pattern, text)
    require(match, "unexpected receipt layout")
    return list(map(int, match.groups()))


def take(d, names):
    return {name: d[name] for name in names.split()}


def source_files():
    for name in ("start.json", "ok.json", "probe.exit.json", "inputs.json", "probe.out"):
        yield "preflight/" + name
    for stage in ("prefix", "full-prep"):
        names = ["start.json", "ok.json", "store-before.out", "store-after.out", "rust.json",
                 "export.out", "export-resources.json", "encoded.out"]
        jobs = ["store-before", "export", "store-after", "encoded"]
        if stage == "prefix":
            jobs += ["recheck", "load", "check-load"]
            names += ["recheck.out", "oxi/load.json", "oxi/cgroups.jsonl"]
        else:
            jobs.append("prior-load")
        for name in names + [x+".exit.json" for x in jobs]:
            yield stage + "/" + name


def attempt_files():
    yield "binding.json"
    for stage, prior in (("prefix", "original-prefix"), ("full-load", "prior-prefix")):
        for name in ("start.json", "ok.json", "recheck.out", "oxi/load.json", "oxi/cgroups.jsonl"):
            yield stage + "/" + name
        for job in (prior, "recheck", "load", "check-load"):
            yield stage + "/" + job + ".exit.json"


def cumulative(folder, paths, expected, pins):
    root = folder.parent
    raw = {}
    entries = {}
    for name in paths:
        path = folder / name
        if path.exists():
            raw[name] = read(path)
        entries[name] = sha(raw[name]) if name in raw else None
    for label, prefix in (("prefix-01", True), (folder.name, False)):
        subset = {k: v for k, v in entries.items() if not prefix or not k.startswith("full-")}
        seal = sha(json.dumps(subset, sort_keys=True, separators=(",", ":")).encode())
        require(read(root/(label+".seal")) == (seal+"\n").encode() and (prefix or seal == expected),
                "cumulative inventory or predecessor changed")
        pins[label] = seal
    return raw


def prefix(files):
    load = decode(files["prefix/oxi/load.json"])
    require(load["status"] == "ok" and load["trial"] and load["exit_code"] == 0 and
            load["machine"]["binary_sha256"] == replay.BINARY and
            load["verification_log_sha256"] == sha(files["prefix/oxi/cgroups.jsonl"]), "prefix")
    return dict(count=load["count"], exit=decode(files["prefix/load.exit.json"])["exit"],
                wall_ns=load["wall_ns"], verify_ns=load["verify_ns"], store_bytes=load["store"]["bytes"],
                receipt_sha256=sha(files["prefix/oxi/load.json"]))


def metrics(raw, state):
    worker = decode(raw)
    require(worker["mode"] == "http" and worker["worker_exit"] == -15 and worker["reason"] == state,
            "verification worker")
    return worker["final"]


def attempt(root, identity, source, pins):
    files = cumulative(root/"full-load-01", attempt_files(), identity, pins)
    outer = read(root/"full-load-01.out")
    audit = decode(outer)
    item = audit["campaign"]["full-load"]
    binding = decode(files["binding.json"])
    load = decode(files["full-load/oxi/load.json"])
    machine = load["machine"]
    require(machine == decode(files["prefix/oxi/load.json"])["machine"] and
            machine["engine"] == "oxigraph 0.5.14", "runtime drift")
    feed = decode(source["full-prep/ok.json"])["feed"]
    require(audit["seal"] == identity and audit["w1"] == replay.ROSTER
            and audit["binding"] == binding and binding["binary"] == machine["binary_sha256"] == replay.BINARY
            and binding["load_arg"] == "--non-atomic" and binding["revision"] == machine["driver"],
            "different binary or driver")
    require(load["source"] == decode(source["preflight/probe.out"])["graph"]
            and load["expected"] == feed["exported"] and
            files["full-load/recheck.out"] == source["full-prep/encoded.out"] and
            decode(files["full-load/start.json"])["source_prep_seal"] == SOURCE, "feed drift")
    require(machine["cgroup"] == {"memory.max": replay.CAP, "memory.swap.max": 0, "memory.oom.group": 1}
            and machine["rayon_threads"] == load["loader_cpus"] == 4 and not load["trial"],
            "changed limits")
    require(not set(files).intersection({"full-load/ok.json", "full-load/check-load.exit.json"})
            and "count" not in load and "mapped_witnesses" not in load
            and audit["campaign"]["prefix"]["accepted"] and item["exit_codes"]["load"] == 1
            and item["unsealed_failure"]["recorded_load_status"] == load["status"], "attempt disposition")
    pins.update(audit=sha(outer), driver=binding["revision"], launcher=binding["launcher"],
                loader=binding["loader"], program=sha(files["binding.json"]))
    disk = load["disk"]
    leaf = files.get("full-load/oxi/cgroups.jsonl")
    projected = take(load, "status phase error_type exit_code wall_ns feed resources limits")
    projected.update(accepted=item["accepted"], load_sha256=sha(files["full-load/oxi/load.json"]),
                     nofile_soft=binding.get("nofile"), service=decode(files["full-load/load.exit.json"]),
                     store=load.get("store"), verify_ns=load.get("verify_ns"),
                     verifier=metrics(leaf, "interrupted") if leaf else None,
                     disk=dict(peak=disk["sampled_peak"], samples=disk["samples"], stop=disk["stop"],
                               free_drop=disk["initial_free"]-disk["minimum_free"],
                               reserve_met=disk["minimum_free"] >= load["limits"]["reserve_gib"] << 30))
    return projected, prefix(files), load


def manifest(folder, filename, pins):
    data = read(folder / filename)
    require(not folder.is_symlink(), "linked stage")
    pins[folder.name] = sha(data)
    entries = {}
    for line in data.decode("ascii").splitlines():
        match = re.fullmatch(r"([a-f0-9]{64})  (?:\./)?([a-z0-9_./-]+)", line)
        require(match and match[2] not in entries and all(re.fullmatch(r"[a-z0-9][a-z0-9_.-]*", p)
                for p in match[2].split("/")), "invalid manifest entry")
        entries[match[2]] = match[1]
    return entries


def retained(folder, entries, names):
    require(all(not (folder / name).parent.is_symlink() for name in names), "linked stage data")
    raw = {name: read(folder / name) for name in names}
    require(all(sha(data) == entries[name] for name, data in raw.items()), "changed source sidecar")
    return raw


def diagnostic(folder, original, pins, setup):
    entries = manifest(folder, "SHA256SUMS", pins)
    raw = retained(folder, entries, entries)
    entry = decode(raw["worker/entry.json"])
    require(entry["machine"] == original["machine"] and entry["inventory"] == original["store"]
            and entry["prior"] == replay.PRIOR and entry["started_ns"] >= original["finished_ns"]
            and entries["worker/count.rq"] == "7350a543bb85b748928d18344760faf114bff9031044df2420770bde53039737",
            "count identity")
    service = decode(raw["diagnostic.exit.json"])
    if setup:
        require(b"has no attribute 'grace'" in raw["diagnostic.err"] and not
                {"worker/http.json", "worker/count.body", "worker/cgroups.jsonl"}.intersection(raw),
                "missing setup failure")
        return dict(service, reason="missing_grace", responses=0)
    require(raw["diagnostic.out"].splitlines()[-1] == b"unchanged" and not raw["diagnostic.err"],
            "store inventory check")
    result = decode(raw["worker/result.json"])
    http = decode(raw["worker/http.json"])
    body = raw["worker/count.body"]
    binding = {"n": dict(type="literal", value=str(result["actual"]),
                         datatype="http://www.w3.org/2001/XMLSchema#integer")}
    require(len(body) == http["bytes"] and decode(body) == {"head": {"vars": ["n"]},
            "results": {"bindings": [binding]}}, "wrong count body")
    return dict(service=service, prior=entry["prior"], store=entry["inventory"], http=http,
                result=result, response_sha256=sha(body), post_match=True,
                resources=metrics(raw["worker/cgroups.jsonl"], "complete"))


def typed_counts(raw, native):
    result = {}
    for line in raw.decode().splitlines()[int(native):]:
        a, b = line.split("\t")
        iri, n = (a[1:-1], b) if native else (b, a)
        require(TYPES[iri] not in result, "duplicate datatype")
        result[TYPES[iri]] = int(n)
    return result


def surrogate(root, pins):
    stages = []
    omitted = {}
    for name in PROBE:
        folder = root/"results"/name
        entries = manifest(folder, "INDEX", pins)
        files = retained(folder, entries, set(entries)-EXCLUDED)
        require(files["rc"] == b"0\n", "surrogate stage failed")
        stages.append(files)
        omitted.update({k: v for k, v in entries.items() if k in EXCLUDED})
    require(set(omitted) == EXCLUDED and omitted["inputs.jsonl"] == replay.INPUT, "input commitments")
    pins["excluded"] = omitted
    for name in ("Cargo.lock", "Cargo.toml", "build-01/source.rs", "build-02/source.rs"):
        pins[name] = sha(read(root/"scratch"/"alias81"/name))
    src, engine, dump, diff, mapping, prep = stages
    pins["comparison"] = sha(diff["compare.py"])
    pins["preparation"] = sha(prep["project.py"])
    ok = b"dictionary.unified: OK\nMANIFEST: OK\nspo: OK\npos: OK\npso: OK\nosp: OK\n"
    require(all(s["before.log"] == s["after.log"] == ok for s in (src, mapping)), "source inventory")
    scan = src["scan.err"].decode().splitlines()
    distinct = integers(r"distinct (\d+) lang (\d+) string (\d+) typed (\d+) datatypes (\d+) [0-9.]+s",
                        scan[12])
    totals = integers(r"total (\d+) typed (\d+) keys (\d+) repeated (\d+) subset (\d+)", scan[-2])
    emitted, visits = integers(r"emitted (\d+) batch terms (\d+)", scan[-1])
    count, = integers(r"\?n\n(\d+)\n", engine["count.tsv"].decode())
    progress = re.findall(rb"(?m)^(\d+) triples loaded in ", engine["load.err"])
    require(engine["count.tsv"]+engine["types.tsv"] in engine["run.log"] and progress, "typed totals")
    sizes = dump["run.log"].decode().splitlines()[-3:]
    before, after, all_rows = [integers(r" *(\d+) +(\d+) "+re.escape(name), line)
                               for name, line in zip(("ours.nt", "their.nt", "total"), sizes, strict=True)]
    require([a+b for a, b in zip(before, after)] == all_rows and not diff["other.tsv"], "dump controls")
    log = diff["run.log"]
    report = decode(log[log.index(b"{"):])
    require(report.pop("sha256") == {"../"+PROBE[2]+"/"+n: omitted[n] for n in ("ours.nt", "their.nt")},
            "comparison input changed")
    mapped = integers(r"keys (\d+) terms (\d+)\n", mapping["scan.err"].decode())
    a, b, c, d, e, delta, mismatch = integers(
        r"selected ours\.nt (\d+) (\d+)\nselected their\.nt (\d+) (\d+)\n"
        r"keys (\d+) delta (\d+) values_or_multiplicity_mismatch (\d+)\n", prep["run.log"].decode())
    require(a == c == e and b-d == delta, "preparation counts")
    return dict(census=distinct, terms=typed_counts(src["types.tsv"], False), scan=totals, emitted=emitted,
                batch_term_visits=visits, count=count, last_progress=int(progress[-1]),
                native=typed_counts(engine["types.tsv"], True), dump_rows=[before[0], after[0]],
                dump_bytes=[before[1], after[1]], comparison=report, mapping=mapped,
                selection=[a, b, d], mismatches=mismatch)


def batch(record, entries, seq, start, size):
    meta = record["receipt"]
    require(record["seq"] == seq and record["start"] == start and record["keys"] == size
            and record["input_match"] == 0 and record["replay_match"] == size, "batch coverage")
    require(meta["http"] == 200 and meta["content_type"] == replay.MIME
            and 0 < meta["ns"] <= 90_000_000_000, "HTTP receipt")
    prefix = f"worker/requests/{seq:04}."
    require(entries[prefix+"rq"] == record["request_sha256"]
            and entries[prefix+"body"] == record["response_sha256"]
            and entries[prefix+"json"] == sha(encode(meta)), "request, response or metadata link")
    return dict(index=seq, keys=size, input=record["input"], rows=record["rows"],
                matched=record["replay_match"], raw_bytes=meta["bytes"])


def direct(root, pins):
    run = root/"lookup83-full01"
    audit = root/"lookup-audit84-02"
    entries = manifest(run, "SHA256SUMS", pins)
    audit_entries = manifest(audit, "SHA256SUMS", pins)
    data = retained(run, entries, ("count.py", "worker/result.json", "worker/index.jsonl", "diagnostic.exit.json"))
    extra = retained(audit, audit_entries, ("rc", "audit.py", "run.err", "report.json", "batches.jsonl"))
    pins.update(worker=entries["worker/index.jsonl"], collector=entries["count.py"],
                auditor=audit_entries["audit.py"], result=entries["worker/result.json"],
                report=audit_entries["report.json"])
    require(len(entries) == 897 and len(audit_entries) == 5 and extra["rc"] == b"0\n" and not extra["run.err"]
            and replay.PRIOR.encode() in data["count.py"] and replay.INPUT.encode() in data["count.py"]
            and replay.INPUT.encode() in extra["audit.py"] and pins["worker"].encode() in extra["audit.py"],
            "binding or audit failed")
    schedule = []
    start = 0
    for seq, (line, size) in enumerate(zip(data["worker/index.jsonl"].splitlines(), replay.PLAN, strict=True)):
        schedule.append(batch(decode(line), entries, seq, start, size))
        start += size
    require(b"".join(map(encode, schedule)) == extra["batches.jsonl"], "batch accounting differs")
    return dict(batches=schedule, audit=decode(extra["report.json"]), worker=decode(data["worker/result.json"]),
                service=decode(data["diagnostic.exit.json"]))


def collect(prep, first, retry, probe, lookup):
    pins = {key: {} for key in ("prep", "first", "retry", "surrogate", "direct")}
    source = cumulative(prep/"full-prep-01", source_files(), SOURCE, pins["prep"])
    anchor = decode(source["preflight/probe.out"])
    feed = decode(source["full-prep/ok.json"])["feed"]
    require(feed["exported"] == decode(source["full-prep/rust.json"]) == decode(source["full-prep/export.out"])
            and source["full-prep/encoded.out"].split()[0].decode() == feed["compressed_sha256"],
            "preparation totals")
    failed, prefix1, _ = attempt(first, FIRST, source, pins["first"])
    loaded, prefix2, original = attempt(retry, RETRY, source, pins["retry"])
    require(loaded["load_sha256"] == replay.PRIOR, "different original store receipt")
    counts = [diagnostic(retry/name, original, pins["retry"], setup) for name, setup in
              (("count81-01", True), ("count81-02", False))]
    return dict(schema=replay.FORMAT, graph=anchor["graph"], engine=anchor["version"],
                planned=take(anchor, "gate full"), binary=original["machine"]["binary_sha256"],
                roster=replay.ROSTER, prepared=feed, prefixes=[prefix(source), prefix1, prefix2],
                first=failed, retry=loaded, recounts=counts, commitments=pins,
                surrogate=surrogate(probe, pins["surrogate"]), direct=direct(lookup, pins["direct"]))


def pack(record):
    plain = encode(record)
    require(sha(plain) == replay.RECORD, "different observations or unapproved fields")
    report = replay.replay(record)
    out = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0) as stream:
        stream.write(plain)
    return {"receipts.json.gz": out.getvalue(), "report.json": encode(report, pretty=True)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("prep", "first", "retry", "probe", "lookup", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    products = pack(collect(args.prep, args.first, args.retry, args.probe, args.lookup))
    args.output.mkdir()
    for name, data in products.items():
        with (args.output/name).open("xb") as writer:
            writer.write(data)
        print(sha(data), name)


if __name__ == "__main__":
    main()
