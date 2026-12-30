"""Verify archived stage identities and recover byte-exact tabular worker output."""
import csv
import gzip
import io
import json
from collections import namedtuple
from pathlib import Path

from extract import SEALS, need, sha

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT/"receipts"
PRIOR = "cbbc96f0c738fce7115903edcdd8f0e7a0945138ab2b373425c361ca75138930"
SOURCE = "a6d4e435493e17b10a67e2b990c34b7035d4d49099cfd8d62b653d9bb4ec6e01"
KIT = "c32d800588d8efc0fbaee35265b0c1a8a848898496ec5a35d63a0b97b17aa1b7"
BIN = "bb4593ff46cae72702c8e731a20d293ed1065dfa5c50f7d8d5fcfbde14198fd6"
PLAN = "6b7669d42c2f97346da8ce2ecd28d58607281172a9cfe72a0f91762b57e26702"
TRUTH = "92c1a7f688d23f292903eb5a7860261bde53dda05f4644a33a8033d4ead5ab58"
IMAGE = "61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50"
TOY = "1f1b26a9b93485f62b136cf5ec641795a83a52997b8e7e55a669a64c1c7abce4"
TOY_TRUTH = "22900bcf790426d3df37882bfefbc8a6f83c3e86624c80dd5db7609c7b186a47"
SELECTED = "6f8e8a4c585460cfcc7c1eef7cf96b57281ac37e35faf629a3ba8060c825cd04"
HEAVY = (1152921504966481043, 1152921504966481794)
ENV = dict(LANG="C", LC_ALL="C", PATH="/usr/bin:/bin", TZ="UTC")
CLOCKS = dict(time=("guard", "simple", "hybrid256", "hybrid2048"),
              stages=("joint", "stage256", "stage2048"))
CONTROLS = ("guard", "stream", "anchors", "joint")
NEW = ("stage256", "stage2048", "hybrid256", "hybrid2048", "simple")
OLD = ("scan", "guard", "subjects", "ends", "hist", "stream", "anchors", "joint")
IDENT = {arm: i for i, arm in enumerate(OLD+("ones", "mode", "combined")+NEW, 1)}
FAULTS = "axis ends extent footer frame hist_extent mode order packed short_inverse stride width".split()
HEAD = ("pass predicate n g answer b ns pass_ns receipt_heap catalog_words beta "
        "s_values s_span s_fetches e_values e_span e_fetches h_values h_span h_fetches "
        "cells fields inverse_words straddles neighbor_words equal uniform complete "
        "singleton_frame regular_frame tiles_bytes blocks_bytes lane_bytes mode_bytes "
        "long_objects scratch_bytes s_fast e_fast skipped_groups skipped_ones a_span "
        "a_fetches stage_width stage_bytes stage_items stage_batches stage_reads "
        "stage_writes stage_reuse variant").split()
Row = namedtuple("Row", ["iteration"]+HEAD[1:])
Frame = namedtuple("Frame", "predicate n g answer b")
Timing = namedtuple("Timing", "duration ns")


def binary(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode()


def tsv(records):
    return b''.join(('\t'.join(map(str, row))+'\n').encode('ascii') for row in records)


def manifest(file, digest):
    data = file.read_bytes()
    need(sha(data) == digest, "manifest "+file.name)
    return {k: h for h, k in (line.split("  ") for line in data.decode('ascii').splitlines())}


def uncompressed(file):
    with gzip.open(file, 'rb') as stream:
        raw = stream.read((16 << 20)+1)
    need(len(raw) <= 16 << 20 and raw.isascii() and raw.endswith(b"\n")
         and not any(c in raw for c in (b'"', b'\r', b'\t')), file.name)
    return raw.replace(b",", b"\t")


def jobs(stage):
    if stage == "mini":
        return ([[k, k, "trace", 1, None] for k in OLD+NEW]
                + [[f"repeat-{k}", k, "time", 2, None] for k in reversed(OLD+NEW)]
                + [[f"fault-{fault}", "scan", "trace", 1, fault] for fault in FAULTS])
    if stage == "freeze":
        return []
    if stage == "trace":
        return [[k, k, stage, 1, None] for k in CONTROLS+NEW]
    return [[f"leg{i}-{arm}", arm, "time", 2, None]
            for i, arms in enumerate([CLOCKS[stage], reversed(CLOCKS[stage])])
            for arm in arms]


def heavy(row):
    return row.b == 18 and row.n >= (1 << 26) and 4*row.g < row.n


class Stage:
    def __init__(self, stage):
        self.name = stage
        self.folder = ARCHIVE / stage
        self.pins = manifest(self.folder/"EVIDENCE.sha256", SEALS[stage])
        self.jobs = jobs(stage)
        self.resources = []
        self.verified = 0
        self.rejected = 0
        toy = stage == 'mini'
        before = {"mini": None, "freeze": "mini", "trace": "freeze"}.get(stage, "trace")
        reg = dict(stage=stage, schema="coarse-lanetrial-1", jobs=self.jobs, source=SOURCE,
                   kit=KIT, binary=BIN, cache="prehashed-uncontrolled", prior_trace=PRIOR,
                   image=TOY if toy else IMAGE, truth=TOY_TRUTH if toy else TRUTH,
                   plan=None if toy else PLAN, previous=SEALS.get(before), prior_stage=before)
        need(self.document("registration") == reg, "registration "+stage)
        self.host = self.document("host")
        self.report = self.document("report")
        need(self.report["stage"] == stage and self.report["registration"] == sha(binary(reg))
             and self.report["calls"] == len(self.jobs), "stage metadata")
        if not toy:
            need(tuple(self.report['heavy']) == HEAVY and self.pins["truth.tsv"] == TRUTH
                 and self.pins["plan.tsv"] == PLAN, "scope "+stage)
        if stage == 'trace':
            need(self.report['sentinels'] == dict(frames=28, labels=82815), "sentinel count")

    def bind(self, name, raw):
        need(sha(raw) == self.pins[name], self.name+" "+name)
        return raw

    def document(self, label):
        file = label+".json"
        raw = self.bind(file, (self.folder/file).read_bytes())
        obj = json.loads(raw)
        need(binary(obj) == raw, "canonical "+file)
        return obj

    def table(self, name):
        data = uncompressed(self.folder/(name+".csv.gz"))
        return self.bind(name+".tsv", data)

    def resource(self, job, after):
        label, _, kind, _, fault = job
        limit = 240 if kind == 'trace' else 420
        launch = dict(job=job, env=ENV, limit_s=limit)
        self.bind(label+".launch", binary(launch))
        r = self.report["resources"][label]
        self.bind(label+".rc", binary(r))
        need(r["status"] == int(bool(fault)) and r["timeout"] is False
             and r["start_ns"] >= after and 0 < r["elapsed_ns"] <= limit*10**9
             and r["end_ns"]-r["start_ns"] == r["elapsed_ns"]
             and r["rss_bytes"] > 0, label+" resource")
        self.resources.append((self.name, label, r['status'], r['elapsed_ns'], r['rss_bytes'],
                               r['minor_faults'], r['major_faults'], r['user_s'], r['system_s']))
        return r

    def workers(self):
        records = uncompressed(self.folder/"workers.csv.gz").splitlines(keepends=True)
        need(records[0] == tsv([["worker"]+HEAD]), "worker schema")
        head = tsv([HEAD])
        data = {job[0]: bytearray(head) for job in self.jobs if not job[-1]}
        for line in records[1:]:
            name, row = line.split(b"\t", 1)
            data[name.decode('ascii')].extend(row)
        failures = {}
        if self.name == 'mini':
            table = csv.reader(io.StringIO((self.folder/"refusals.csv").read_text()))
            need(next(table) == ["label", "exit", "stdout_bytes", "stderr"], "refusal schema")
            for label, status, n, msg in table:
                need(label not in failures and status == '1', label)
                failures[label] = (int(n), msg)
        last = 0
        for job in self.jobs:
            label, arm, kind, count, fault = job
            resource = self.resource(job, last)
            last = resource["end_ns"]
            if fault:
                length, msg = failures.pop(label)
                self.bind(label+".err", (msg+"\n").encode("ascii"))
                stub = b"" if fault == "extent" else head
                need(length == len(stub), "unexpected refusal output")
                self.bind(label+".tsv", stub)
                self.rejected += 1
                continue
            self.bind(label+".err", b"")
            raw = self.bind(label+".tsv", data.pop(label))
            lines = raw.splitlines()[1:]
            self.verified += len(lines)
            yield label, arm, kind, count, resource, lines
        need(not failures and not data and self.verified == self.report['verified']
             and self.rejected == self.report['rejected'], "verification counts")


def selection(stage):
    small = stage.name == 'mini'
    truth = [tuple(map(int, r.split())) for r in stage.table("truth").splitlines()[1:]]
    if small:
        need(len(truth) == 547 and truth[0][0] == (1 << 60)+1, "toy layout")
        selected = [Frame(*r, 0) for r in truth[1:]]
    else:
        plan = list(csv.DictReader(io.StringIO(stage.table("plan").decode('ascii')), delimiter="\t"))
        need(len(truth) == len(plan) == 8604 and sum(r[1] for r in truth) == 1253567798, "universe")
        selected = []
        for i, (counts, row) in enumerate(zip(truth, plan, strict=True)):
            need(int(row['i']) == i and counts[:3] == tuple(int(row[k]) for k in ('p','n','g')),
                 "layout vs oracle")
            if row['mode'] == 'I':
                selected.append(Frame(*counts, int(row['b'])))
        need([r.predicate for r in selected if heavy(r)] == list(HEAVY), "routing population")
        stage.bind('losses.tsv', b'')
    shape = len(selected), sum(r.n for r in selected), sum(r.answer for r in selected)
    need(shape == ((546, 65518, 25071478) if small else (4339, 937257820, 9728704402469)),
         "selection shape")
    mark = sha(tsv(r[:4] for r in selected))
    need(mark == stage.report['identity'] and (small or mark == SELECTED), "count digest")
    return selected


def decode(stage, frames):
    small = stage.name == 'mini'
    capacity = 547 if small else 8604
    catalog = 4+19*capacity+18*len(frames)
    traces, timings = {}, {}
    need(stage.report["predicates"] == len(frames) and stage.report["rows"] == sum(f.n for f in frames)
         and (small or stage.report["identity"] == SELECTED), "fixed population")
    for label, arm, kind, count, resource, lines in stage.workers():
        need(len(lines) == count*len(frames), label+" population")
        elapsed = 0
        for iteration in range(count):
            segment = lines[iteration*len(frames):(iteration+1)*len(frames)]
            rows = [Row._make(map(int, line.split(b'\t'))) for line in segment]
            duration = rows[0].pass_ns
            for index, (f, r) in enumerate(zip(frames, rows, strict=True)):
                if small and not f.b:
                    frames[index] = f = f._replace(b=r.b)
                need(r[:6] == (iteration, *f) and r.receipt_heap == 368*capacity
                     and r.catalog_words == catalog and r.variant == IDENT[arm], label+" answer")
                need(r.pass_ns == duration, label+" inconsistent pass")
            if kind == "trace":
                need(duration == 0 and all(r.ns == 0 for r in rows), "trace clocks")
                traces[arm] = rows
            else:
                ns = [r.ns for r in rows]
                need(0 < sum(ns) <= duration and all(not any(r[10:-1]) for r in rows),
                     "timed counters or clocks")
                elapsed += duration
                timings[label, iteration] = Timing(duration, ns)
        need(elapsed <= resource["elapsed_ns"], "worker duration")
    return traces, timings
