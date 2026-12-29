"""Custodial extraction. Only the measured public synthetic panels can enter the projection."""

import re

from pack import BASE, INTAKE, INVENTORY, PATCH, PLAN, checked, digest, require, wire


def load_snapshot(path):
    readings = {}
    text = path.read_text()
    for label in ("fseventsd", "WindowServer"):
        value = re.search(rf"^\s*(\d+\.\d+) {label}$", text, re.MULTILINE)
        require(value is not None, "background sample")
        readings[label] = value[1]
    total = re.search(r"^27 busiest cumulative per-core percentages: ([0-9.]+)$", text, re.MULTILINE)
    require(total is not None, "total CPU sample")
    return readings | {"top27": total[1]}


def job_data(p, run, job, epoch, bodies):
    folder = run / job["name"]
    launch = p.read((folder / "launch.json").read_bytes())
    receipt = p.read((folder / "receipt.json").read_bytes())
    require(receipt["safe"] and receipt["admissible"] and not receipt["forced"], "worker status")
    result = {k: job[k] for k in ("api", "arm", "block", "name")}
    result.update(enter=launch["enter_ns"] - epoch, ready=receipt["ready_ns"] - epoch,
                  leave=receipt["leave_ns"] - epoch, rss=receipt["peak_rss_bytes"],
                  rc=receipt["rc"], calls=[])
    lines = (folder / "samples.jsonl").read_bytes().splitlines(keepends=True)
    log = (folder / "stderr").read_bytes()
    cursor = receipt.get("initial_stderr", 0)
    for (phase, name), line in zip(p.calls(job), lines, strict=True):
        sample = p.read(line)
        require((sample["phase"], sample["case"]) == (phase, name), "assignment changed")
        end = sample["stderr_end"]
        marker = log[cursor:end].strip()
        require(not marker or re.fullmatch(rb"DIAGONAL342 [a-zA-Z0-9_= -]+", marker), "stderr")
        cursor = end
        rec = sample["record"]
        allowed = {"status", job["api"] + "_ns", "id_rows", "failure_body", "http_status"}
        require(rec.keys() <= allowed, "unexpected record field")
        for kind, h in (("bodies", sample["body"]), ("errors", rec.get("failure_body"))):
            if h is not None:
                require(re.fullmatch("[a-f0-9]{64}", h), "response key")
                require(bodies[h] == checked(run / kind / h, h), "body projection")
        result["calls"].append(dict(phase=phase, case=name, start=sample["start_ns"] - epoch,
                                    wall=sample["end_ns"] - sample["start_ns"], trace=marker.decode(),
                                    record=rec, body=sample["body"]))
    return result


def custody(b, folder, key, bodies):
    """The old acquisition commitment covers all worker files, including each body and trace."""
    import study
    p = b.p
    work = folder / ("acquire" + key)
    pins = b.pins["windows"][key]
    bundle = study.registration(work, pins["seal"])
    receipt = p.read(checked(work / "acquisition.json", pins["receipt"]))
    require(receipt["captures"] == study.receipts(work), "raw acquisition commitments")
    require(bundle["pins"] == b.pins["plans"] and bundle["kit"] == p.manifest(), "registration pins")
    require({k: x["sha"] for k, x in bundle["binaries"].items()} == b.pins["binaries"], "release")
    origin = bundle["provenance"]
    histories = [h["sha"] for h in origin["histories"]]
    require(origin["base"] == BASE and origin["patch"] == PATCH
            and origin["source"]["checked"] == "source_files" and origin["source"]["sha"] == INVENTORY
            and histories == ([INTAKE] if key == "01" else [INTAKE, PLAN]), "source binding")
    report = p.read(checked(work.with_suffix(".report-3.12.json"), pins["report"]))
    context = {side: load_snapshot(folder / (side + "-run" + key)) for side in ("before", "after")}
    snapshots, sessions, cases = {}, {}, {}
    epoch = None
    for label in p.PROFILE:
        run = work / label / "run"
        original = p.read(checked(work / label / "plan/plan.json", bundle["pins"][label]))
        cases[label] = p.read(checked(work / label / "plan/cases.json", original["cases"]))
        snap = (run / "snapshot.json").read_bytes()
        require(snap == (run / "snapshot-after.json").read_bytes(), "snapshot drift")
        snapshots[label] = dict(sha=digest(snap), bytes=sum(v["bytes"] for v in p.read(snap).values()))
        if epoch is None:
            epoch = p.read((run / "001/launch.json").read_bytes())["enter_ns"]
        sessions[label] = [job_data(p, run, job, epoch, bodies) for job in original["schedule"]]
    data = dict(acquisition=receipt, report=report, sessions=sessions, context=context, snapshots=snapshots)
    require(b"/" not in wire(data), "path leakage")
    return cases, data
