"""Recover original TSV commitments and check registered input identities."""

import csv
import gzip
import hashlib
import io
import json
from itertools import islice
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SEALS = HERE / "seals"
ROOTS = {
    "prior": "a79b23d9388d1e6e76fbf2e2a9dd5804cdce5164fb42da6900ecfc980e06ae87",
    "mini": "479bac882b6a709939e6ce09f3c619d32e5d474f0195244764c522eb1bc33fe7",
    "freeze": "094dc9b664cdfbe3bf042dff7403da91f040be237ee2e66a5e7af9682fb941cb",
    "trace": "cbbc96f0c738fce7115903edcdd8f0e7a0945138ab2b373425c361ca75138930",
    "time": "c3bc78f27ba6279ce5b1dbaf9b8edc8da0a20f785e37fab32331e1d02b4fe0c8",
}
IDENTITY = "6f8e8a4c585460cfcc7c1eef7cf96b57281ac37e35faf629a3ba8060c825cd04"
IMAGE = "61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50"
ARMS = ("scan", "guard", "subjects", "ends", "hist", "stream", "anchors", "joint")
BASE = ("guard", "stream", "anchors", "joint")
CLOCKS = ("leg0-guard", "leg0-joint", "leg1-joint", "leg1-guard")
HEADER = (
    "pass predicate n g answer b ns pass_ns receipt_heap catalog_words beta "
    "s_values s_span s_fetches e_values e_span e_fetches h_values h_span h_fetches "
    "cells fields inverse_words straddles neighbor_words equal uniform complete "
    "singleton_frame regular_frame tiles_bytes blocks_bytes lane_bytes mode_bytes "
    "long_objects scratch_bytes s_fast e_fast skipped_groups skipped_ones a_span a_fetches variant"
).split()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def compact(obj):
    return (json.dumps(obj, separators=(",", ":"), sort_keys=True) + "\n").encode()


def data(name):
    return gzip.decompress((DATA / (name + ".csv.gz")).read_bytes())


def csv_bytes(header, rows):
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(header.split())
    writer.writerows(rows)
    return stream.getvalue().encode("ascii")


class Stage:
    def __init__(self, name):
        self.name = name
        raw = (SEALS / (name + ".sha256")).read_bytes()
        require(digest(raw) == ROOTS[name], name + " inventory")
        self.pins = {r[66:]: r[:64] for r in raw.decode("ascii").splitlines()}
        self.verify("host.json", (SEALS / "host.json").read_bytes())
        self.reg = self.load("registration.json")
        self.report = self.load("report.json")
        old = name == "prior"
        require(
            self.report["inputs" if old else "registration"] == self.pins["registration.json"],
            name + " report registration",
        )
        if not old:
            predecessor = {"mini": None, "freeze": "mini", "trace": "freeze", "time": "trace"}[name]
            require(
                self.reg["previous"] == ROOTS.get(predecessor)
                and self.reg["prior_stage"] == predecessor,
                "stage chain",
            )
            require(self.reg["stage"] == self.report["stage"] == name, "stage name")
            self.validate_jobs()
        if name != "mini":
            require(
                self.reg["image"] == IMAGE
                and self.report.get("identity", self.report.get("counts_sha256")) == IDENTITY,
                name + " input",
            )
            require(
                self.report["rows"] == 937257820 and self.report["predicates"] == 4339,
                name + " coverage",
            )

    def verify(self, filename, raw):
        require(digest(raw) == self.pins[filename], self.name + " " + filename)
        return raw

    def load(self, filename):
        raw = (SEALS / (self.name + "-" + filename)).read_bytes()
        return json.loads(self.verify(filename, raw))

    def validate_jobs(self):
        jobs = self.reg["jobs"]
        report = self.report
        require(report["calls"] == len(jobs) == len(report["resources"]), "worker coverage")
        require(report["rejected"] == sum(job[-1] is not None for job in jobs), "rejections")
        passes = sum(job[3] for job in jobs if job[-1] is None)
        require(report["verified"] == passes * report["predicates"], "verified rows")
        prior = 0
        for job in jobs:
            name, _, phase, _, fault = job
            meta = report["resources"][name]
            self.verify(name + ".rc", compact(meta))
            require(
                meta["start_ns"] >= prior
                and meta["elapsed_ns"] > 0
                and meta["end_ns"] - meta["start_ns"] == meta["elapsed_ns"],
                "clock",
            )
            require(meta["status"] == int(bool(fault)) and meta["timeout"] is False, "status")
            prior = meta["end_ns"]
            if fault is None:
                self.verify(name + ".err", b"")
            limit = 240 if phase == "trace" else 420
            env = dict(LANG="C", LC_ALL="C", PATH="/usr/bin:/bin", TZ="UTC")
            self.verify(name + ".launch", compact(dict(job=job, env=env, limit_s=limit)))

    def table(self, tag, raw=None):
        if raw is None:
            raw = data(self.name + "-" + tag)
        self.verify(tag + ".tsv", raw.replace(b",", b"\t"))
        return raw

    def records(self, tag, selected, arm, count, raw=None):
        """Verify full commitments before parsing. The old worker has no variant field."""
        old = self.name == "prior"
        mini = self.name == "mini"
        body = self.table(tag, raw)
        head, rest = body.split(b"\n", 1)
        names = HEADER[:-7] if old else HEADER
        require(head == ",".join(names).encode(), "worker schema")
        total = 539 if mini else 8604
        heap = total * (272 if old else 320)
        catalog = 4 + 19 * total + 18 * len(selected)
        variant = ARMS.index(arm) + 1
        reader = iter(rest.splitlines())
        duration = 0
        frames = []
        for iteration in range(count):
            rows = []
            for expected in selected:
                row = tuple(map(int, next(reader).split(b",")))
                require(
                    len(row) == len(names)
                    and row[:6] == (iteration, *expected)
                    and row[8:10] == (heap, catalog),
                    tag + " identity",
                )
                require(old or row[-1] == variant, tag + " variant")
                if count == 2:
                    require(not any(row[10:-1]) and row[7] > 0, tag + " timed counters")
                else:
                    require(row[6] == row[7] == 0, tag + " trace timer")
                rows.append(row)
            clocks = {r[7] for r in rows}
            require(len(clocks) == 1 and sum(r[6] for r in rows) <= rows[0][7], "pass nesting")
            duration += rows[0][7]
            frames.append(rows)
        require(next(reader, None) is None, "extra records")
        require(duration <= self.report["resources"][tag]["elapsed_ns"], "process nesting")
        return frames


def population(stage):
    mini = stage.name == "mini"
    source = "fixture-" if mini else ""
    raw = stage.table("truth", data(source + "truth"))
    require(stage.reg["truth"] == stage.pins["truth.tsv"], "truth pin")
    truth = [tuple(map(int, r.split(b","))) for r in raw.splitlines()[1:]]
    require(all(n <= a <= n * n and 1 <= g <= n for _, n, g, a in truth), "count range")
    require(all(a[0] < b[0] for a, b in zip(truth, truth[1:])), "predicate order")
    if mini:
        # The fixture starts with one excluded F frame. Block widths come
        # from the first (scan) trace and must match across every policy.
        first = csv.DictReader(io.StringIO(data("fixture").decode("ascii")))
        widths = [int(r["b"]) for r in islice(first, 538)]
        require(len(truth) == 539, "mini truth")
        selected = [(*row, width) for row, width in zip(truth[1:], widths, strict=True)]
    else:
        plan = stage.table("plan", data("plan"))
        require(
            stage.reg.get("plan", stage.reg.get("roster")) == stage.pins["plan.tsv"], "plan pin"
        )
        require(len(truth) == 8604 and sum(r[1] for r in truth) == 1253567798, "graph")
        schedule = csv.DictReader(io.StringIO(plan.decode("ascii")))
        selected = []
        for r, row in zip(schedule, truth, strict=True):
            require((int(r["p"]), int(r["n"]), int(r["g"])) == row[:3], "plan mismatch")
            if r["mode"] == "I":
                selected.append((*row, int(r["b"])))
    totals = len(selected), sum(r[1] for r in selected), sum(r[3] for r in selected)
    require(
        totals == ((538, 40144, 23019458) if mini else (4339, 937257820, 9728704402469)), "selected"
    )
    key = b"".join(("%d\t%d\t%d\t%d\n" % r[:4]).encode() for r in selected)
    require(digest(key) == stage.report.get("identity", IDENTITY), "answers")
    return selected
