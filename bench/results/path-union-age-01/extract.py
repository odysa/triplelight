"""Re-extract the portable readings from a retained acquisition. Use only on the sealed original."""

import argparse
import lzma
from pathlib import Path
import re
from contextlib import redirect_stdout
from io import BytesIO, TextIOWrapper
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture as c
from capture import require, digest


def job_data(p, run, job, epoch, bodies):
    folder = run / job["name"]
    launch = p.read((folder / "launch.json").read_bytes())
    receipt = p.read((folder / "receipt.json").read_bytes())
    require(receipt["safe"] and receipt["admissible"] and not receipt["forced"], "worker status")
    start = launch["enter_ns"]
    data = {k: job[k] for k in ("api", "arm", "block", "name")}
    data.update(enter=start - epoch, ready=receipt["ready_ns"] - epoch, leave=receipt["leave_ns"] - epoch,
                rss=receipt["peak_rss_bytes"], rc=receipt["rc"], calls=[])
    lines = (folder / "samples.jsonl").read_bytes().splitlines(keepends=True)
    log = (folder / "stderr").read_bytes()
    cursor = receipt.get("initial_stderr", 0)
    for (phase, name), line in zip(p.calls(job), lines, strict=True):
        sample = p.read(line)
        require((sample["phase"], sample["case"]) == (phase, name), "registration order")
        end = sample["stderr_end"]
        marker = log[cursor:end].strip()
        require(not marker or re.fullmatch(rb"DIAGONAL342 [a-zA-Z0-9_= ]+", marker), "unexpected stderr")
        cursor = end
        rec = sample["record"]
        allowed = {"status", job["api"] + "_ns", "id_rows", "failure_body", "http_status"}
        require(rec.keys() <= allowed, "unlisted response field")
        for kind, h in (("bodies", sample["body"]), ("errors", rec.get("failure_body"))):
            if h is not None and h not in bodies:
                require(re.fullmatch(r"[a-f0-9]{64}", h), "response key")
                bodies[h] = c.pinned(run / kind / h, h).decode()
        data["calls"].append(dict(phase=phase, case=name, start=sample["start_ns"] - epoch,
                                  wall=sample["end_ns"] - sample["start_ns"], trace=marker.decode(),
                                  record=rec, body=sample["body"]))
    return data


def context(observations):
    # Operator snapshots immediately before and after the crossover.
    # Export no user, process IDs, host identity, timestamps or boot digests.
    def one(path):
        text = path.read_text()
        since = re.search(r"up (\d+) days?,\s+(\d+):(\d+)", text)
        require(since, "missing uptime sample")
        days, hours, minutes = map(int, since.groups())
        readings = {}
        for label in ("fseventsd", "WindowServer"):
            reading = re.search(rf"^\s*(\d+\.\d+) {label}$", text, re.MULTILINE)
            require(reading, "missing activity sample")
            readings[label] = reading[1]
        total = re.search(r"^27 busiest cumulative per-core percentages: ([0-9.]+)$", text, re.MULTILINE)
        require(total, "missing aggregate sample")
        readings["top27"] = total[1]
        return (days * 24 + hours) * 60 + minutes, readings

    before, start = one(observations[0])
    after, stop = one(observations[1])
    require(0 <= after - before <= 2, "uptime changed unexpectedly")
    return dict(before=start, after=stop, uptime_delta_minutes=after - before)


def redact(p, work, observations):
    # Recheck the full acquisition using the original offline report function.
    import study
    pins = c.PINS[p.TRIAL]
    wire = p.wire
    registration = study.registration(work, pins["seal"])
    args = SimpleNamespace(work=work, seal=pins["seal"], receipt=pins["receipt"])
    with TextIOWrapper(BytesIO(), encoding="ascii") as stream:
        with redirect_stdout(stream):
            require(study.replay(args, registration) == 0, "invalid acquisition")
        raw = stream.buffer.getvalue()
    require(digest(raw) == pins["report"], "expected exact report from the original environment")
    summary = p.read(raw)
    receipt = p.read(c.pinned(work / "acquisition.json", pins["receipt"]))
    prov = registration["provenance"]
    history = {k: prov[k] for k in ("base", "incremental", "cumulative")}
    history["sources"] = {arm: {k: row[k] for k in ("sha", "checked")}
                          for arm, row in prov["sources"].items()}
    history["histories"] = [{k: x[k] for k in ("bytes", "sha", "g_source_sha256") if k in x}
                            for x in prov["histories"]]
    bins = {b: {api: pair[api]["sha"] for api in p.APIS} for b, pair in registration["binaries"].items()}
    meta = dict(version=registration["version"], report=pins["report"], receipt=pins["receipt"],
                seal=pins["seal"], kit=pins["kit"], binaries=bins, provenance=history, profiles={},
                context=context(observations))
    bodies, samples = {}, {}
    epoch = None
    for profile in p.PROFILE:
        root = work / profile
        run = root / "run"
        plan = p.read(c.pinned(root / "plan" / "plan.json", registration["pins"][profile]))
        public_plan = plan | {"binaries": c.portable_bins(p, bins)}
        snap = p.read((run / "snapshot.json").read_bytes())
        require(set(snap) == {"MANIFEST", "dictionary.unified", "osp", "pos", "pso", "spo"},
                "unexpected snapshot layout")
        meta["profiles"][profile] = dict(plan=registration["pins"][profile],
                                        portable=digest(wire(public_plan)), snapshot=digest(wire(snap)),
                                        stored_bytes=sum(entry["bytes"] for entry in snap.values()),
                                        graph=plan["graph"], cases=plan["cases"], triples=plan["triples"])
        if epoch is None:
            epoch = p.read((run / "001" / "launch.json").read_bytes())["enter_ns"]
        samples[profile] = [job_data(p, run, job, epoch, bodies) for job in plan["schedule"]]
    data = dict(acquisition=receipt, report=summary, bodies=bodies, sessions=samples)
    raw = wire(data)
    for item in (raw, wire(meta)):
        require(b"/" not in item.replace(b"https://example.org/union/", b""), "unexpected path")
    meta["readings"] = digest(raw)
    return meta, data


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--work", required=True, type=Path)
    cli.add_argument("candidate", choices=c.PINS)
    cli.add_argument("--trial", type=Path, default=c.TRIAL)
    cli.add_argument("--before", type=Path, required=True, help="operator sample before capture")
    cli.add_argument("--after", type=Path, required=True, help="operator sample after capture")
    cli.add_argument("--out", type=Path, help="create a fresh directory instead of checking released records")
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        p = c.load(args.trial, args.candidate, Path(tmp) / "driver")
        meta, data = redact(p, args.work.resolve(), (args.before, args.after))
        wire = p.wire
    if args.out:
        args.out.mkdir(mode=0o700)
        (args.out / "record.json").write_bytes(wire(meta))
        (args.out / "readings.json.xz").write_bytes(lzma.compress(wire(data), preset=6))
    else:
        prior, raw = c.read(p)
        require(wire(prior) == wire(meta) and wire(raw) == wire(data), "capture extraction drift")
    print("Verified the sealed registration, complete acquisition and exact report before extraction.")


if __name__ == "__main__":
    main()
