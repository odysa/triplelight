"""Recover failed-request clocks and complete payload sizes under the frozen coverage receipt."""
from dataclasses import dataclass
import gzip

import corpus_io as io
import corpus_pack as cp
from corpus_order import SECOND, Sweep
from corpus_pack import digest, encoded, parse, require, same, uint, wd


@dataclass(frozen=True)
class Slot:
    status: str
    wall_ns: int
    meter_ns: int | None
    body_bytes: int | None
    read_bytes: int
    pgmajfault: int
    max_events: int
    after_restart: int
    triggers_restart: int


def binding(run):
    return dict(format="crj-request-phases-v1", tag=run["tag"], coverage_sha256=digest(encoded(run)),
                samples_sha256=run["evidence"]["inputs_sha256"]["samples.jsonl"])


def validate(data, sweep, pin):
    require(data.keys() == pin.keys() | {"incomplete_ns", "body_bytes"}
            and same({k: data[k] for k in pin}, pin), "wrong phase binding")
    for field in ("incomplete_ns", "body_bytes"):
        require(type(data[field]) is list and len(data[field]) == len(sweep.keys), "phase count")
    for i, key in enumerate(sweep.keys):
        status = sweep.states[key]
        wall, typed = sweep.clocks[key]
        failed = data["incomplete_ns"][i]
        size = data["body_bytes"][i]
        # The conventional HTTP reader aborts before reporting its inner clock
        # on a byte cap. A row cap is decided after receiving the entire body.
        missing = sweep.mode == "http" and status == "oversized_bytes"
        received = status in ("ok", "unsupported_bnode") or (sweep.mode == "http" and status == "oversized_rows")
        if status == "ok" or missing:
            require(failed is None, "unexpected failed-request clock")
        else:
            require(typed is None and uint(failed, 1) and failed <= wall, "invalid failed-request clock")
        if received:
            require(uint(size, 1) and size <= wd.LIMITS["max_bytes"], "invalid complete body size")
        else:
            require(size is None, "unexpected complete body size")


def pack(root, run):
    tag = run["tag"]
    require(same(run, cp.pack(root, tag)), "different source archive")
    sweep = Sweep(run)
    raw = (root / tag / "samples.jsonl").read_bytes()
    pin = binding(run)
    require(digest(raw) == pin["samples_sha256"], "samples changed")
    rows = list(map(parse, raw.splitlines()))
    require([(r["case"], r["status"]) for r in rows] == list(sweep.states.items()), "phase order drift")
    data = dict(**pin, incomplete_ns=[r.get(sweep.mode + "_ns") if r["status"] != "ok" else None for r in rows],
                body_bytes=[r.get("bytes") for r in rows])
    validate(data, sweep, pin)
    return data


def publish(folder, root, run):
    for name, prepare in (("io", io.pack), ("influence", pack)):
        target = folder / name
        target.mkdir(exist_ok=True)
        cp.publish(target, run["tag"], prepare(root, run))


class Job:
    def __init__(self, folder, runs, tag):
        run = runs[tag]
        (sweep, counters), summary = io.load(folder, runs, tag)
        raw = gzip.decompress((folder / "influence" / f"{tag}.json.gz").read_bytes())
        data = parse(raw)
        require(raw == encoded(data), "noncanonical phases")
        validate(data, sweep, binding(run))
        self.tag = tag
        self.restarts = len(sweep.following)
        self.job_ns = sweep.seconds * SECOND
        self.residual = sweep.residual
        # The receipt was timestamped before any launch or answer validation.
        preflight = (run["utc_seconds"]["receipt"] - run["utc_seconds"]["started"]) * SECOND
        observed = sweep.residual - preflight
        self.post_budget = [max(0, observed - SECOND), observed + SECOND]
        self.slots = {}
        reads = counters["requests"]
        for i, k in enumerate(sweep.keys):
            wall, typed = sweep.clocks[k]
            measured = typed if typed is not None else data["incomplete_ns"][i]
            self.slots[k] = Slot(sweep.states[k], wall, measured, data["body_bytes"][i], reads["read_bytes"][i],
                                 reads["pgmajfault"][i], reads["max_events"][i], int(k in sweep.following),
                                 int(k in sweep.aborts and i + 1 < len(sweep.keys)))
        require(sum(s.triggers_restart for s in self.slots.values()) == self.restarts, "restart triggers")
        self.audit = dict(phase_sha256=digest(raw), io_sha256=summary["sha256"], job_ns=self.job_ns,
                          wall_ns=self.job_ns - sweep.residual, residual_ns=sweep.residual,
                          preflight_ns=preflight, after_receipt_residual_range_ns=self.post_budget,
                          restarts=self.restarts, complete_bodies=sum(s.body_bytes is not None for s in self.slots.values()),
                          complete_body_bytes=sum(s.body_bytes or 0 for s in self.slots.values()))
