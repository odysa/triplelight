"""Assignment validation against SEG bag truth, old guard work and tiny oracles."""
import csv
import gzip
import hashlib
import io
from pathlib import Path

import fixture as f
from fixture import need
import model as m
from model import ceildiv

HOME = Path(__file__).resolve().parent
IMAGE = "61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50"
PLAN = "6b7669d42c2f97346da8ce2ecd28d58607281172a9cfe72a0f91762b57e26702"
TRUTH = "92c1a7f688d23f292903eb5a7860261bde53dda05f4644a33a8033d4ead5ab58"
COUNT = "6f8e8a4c585460cfcc7c1eef7cf96b57281ac37e35faf629a3ba8060c825cd04"
PRIOR = "cbbc96f0c738fce7115903edcdd8f0e7a0945138ab2b373425c361ca75138930"
MINI = "1f1b26a9b93485f62b136cf5ec641795a83a52997b8e7e55a669a64c1c7abce4"
MINITRUTH = "22900bcf790426d3df37882bfefbc8a6f83c3e86624c80dd5db7609c7b186a47"
OLD = (
    "pass predicate n g answer b ns pass_ns receipt_heap catalog_words beta "
    "s_values s_span s_fetches e_values e_span e_fetches h_values h_span h_fetches "
    "cells fields inverse_words straddles neighbor_words equal uniform complete "
    "singleton_frame regular_frame tiles_bytes blocks_bytes lane_bytes mode_bytes "
    "long_objects scratch_bytes"
).split()
EXTRA = "s_fast e_fast skipped_groups skipped_ones a_span a_fetches variant".split()
PREVIOUS = OLD+EXTRA
HEADER = PREVIOUS[:-1]+m.STAGE+["variant"]
COSTS = HEADER[10:-1]
FIXED = [k for k in OLD[10:] if k not in "s_fetches e_fetches h_values h_span h_fetches".split()]
MANEUVERS = "skipped_groups skipped_ones a_span a_fetches".split()
BASE_SIZE = 320
NEW_SIZE = 368


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_rows(raw, names):
    need(raw.startswith(("\t".join(names)+"\n").encode()) and raw.endswith(b"\n"), "TSV header")
    for line in raw.split(b"\n")[1:-1]:
        parts = line.split(b"\t")
        need(len(parts) == len(names), "TSV columns")
        need(all(0 < len(w) <= 39 and w.isdigit() and (w[0] != 48 or w == b"0")
                 for w in parts), "TSV decimal")
        row = tuple(map(int, parts))
        need(max(row) < 1 << 128, "integer overflow")
        yield row


def roster(plan):
    need(sha(plan) == PLAN, "plan")
    ledger = list(csv.DictReader(io.StringIO(plan.decode("ascii")), delimiter="\t"))
    schedule = [(int(r["p"]), int(r["n"]), int(r["g"]), int(r["b"]), r["mode"])
                for r in ledger]
    need(len(schedule) == 8604 and sum(r[1] for r in schedule) == 1253567798, "scope")
    return schedule, {int(r["p"]): int(r["R"]) for r in ledger}


def select(plan, truth, small=False):
    need(sha(truth) == (MINITRUTH if small else TRUTH), "answers digest")
    chosen = []
    for (p, n, g, b, kind), answer in zip(plan, read_rows(truth, ("predicate", "n", "g", "answer")),
                                          strict=True):
        need(answer[:3] == (p, n, g) and n <= answer[-1] <= n*n, "wrong oracle frame")
        if kind == "I":
            chosen.append((p, n, g, answer[-1], b))
    totals = (len(chosen), sum(r[1] for r in chosen), sum(r[3] for r in chosen))
    need(totals == ((546, 65518, 25071478) if small else
                    (4339, 937257820, 9728704402469)), "selected population")
    raw = "".join("\t".join(map(str, r[:4]))+"\n" for r in chosen).encode()
    if not small:
        need(sha(raw) == COUNT, "selected truth digest")
    return chosen, sha(raw)


def prior_rows(chosen, arm):
    need(arm in m.BASE, "prior policy")
    ledger = (HOME/"prior.sha256").read_bytes()
    need(sha(ledger) == PRIOR, "prior evidence seal")
    pins = {k: h for h, k in (r.split() for r in ledger.decode("ascii").splitlines())}
    raw = gzip.decompress((HOME/("prior."+arm+".tsv.gz")).read_bytes())
    need(sha(raw) == pins[arm+".tsv"], "prior control")
    result = {}
    for exp, row in zip(chosen, read_rows(raw, PREVIOUS), strict=True):
        need(row[:10] == (0, *exp, 0, 0, 8604*BASE_SIZE, 241582)
             and row[-1] == m.IDS[arm], "prior identity")
        result[exp[0]] = dict(zip(PREVIOUS, row, strict=True))
    return result


def model_geo(raw, chosen, strides):
    result = {}
    for (p, n, g, _, _), geo in zip(chosen, read_rows(raw, m.GEOMETRY), strict=True):
        key, jump, s, sf, e, ef = geo
        need(p == key and strides[p] == jump, "stride")
        need(sf <= n and ef <= g and s <= 2*n and e <= 2*g, "axis descriptor bounds")
        result[p] = geo
    return result


def cost_equal(p, arm, row, model, columns):
    for k in columns:
        if row[k] != model[k]:
            raise ValueError(f"{arm} p={p} {k}={row[k]} expected {model[k]}")


def trace(arm, row, old, geometry):
    p, n, g, b = (row[k] for k in ("predicate", "n", "g", "b"))
    q = ceildiv(n, 1 << b)
    _, stride, s, sf, e, ef = geometry
    bypass = old["e_values"] == 0
    if bypass:
        e = ef = 0
    need(s == old["s_span"] and e == old["e_span"], "changed original axis spans")
    cost_equal(p, arm, row, old, FIXED)
    for key, span, quick, packed in (("s", s, sf, arm in m.PACK_S),
                                     ("e", e, ef, arm in m.PACK_E)):
        need(row[key+"_fetches"] == (span if packed else old[key+"_fetches"])
             and row[key+"_fast"] == quick*int(packed), "axis reads or packed values")
    fresh = row["h_fetches"]
    need(row["h_span"] <= fresh <= old["h_fetches"], "histogram logical fetches")
    k = row["skipped_ones"]
    groups = row["skipped_groups"]
    span, fetched = row["a_span"], row["a_fetches"]
    need(row["h_values"] + k == old["h_values"], "changed decoded records")
    if not k:
        need(groups == span == fetched == 0 and row["h_span"] == old["h_span"], "phantom skip")
        if arm not in m.PACK_H:
            need(fresh == old["h_fetches"], "wrong scalar work")
        return
    need(q > 1 and arm in m.SKIP and 0 < groups <= min(k, ceildiv(g, stride))
         and k <= min(groups*stride, row["equal"]), "skipped group coverage")
    sample = q*(b+1)
    jumps = fetched//(1+ceildiv(sample, 64))
    all_anchors = (g-1)//stride
    need(span <= min(fetched, all_anchors+ceildiv(all_anchors*sample, 64)), "anchor extent")
    need(fetched-span <= max(0, jumps-1) and ceildiv(fetched, 2+ceildiv(sample, 64)) <= groups, "jump overlap")
    if fetched == 0:
        need(groups == ceildiv(g, stride)-(g-k)//stride, "trailing skip")
    else:
        need(jumps >= 1 and span >= 1+ceildiv(sample, 64), "unpaid sample")
    omitted = old["h_span"]-row["h_span"]
    bits = k*((q-1).bit_length()+1)
    need(max(0, bits//64-2*(jumps+1)) <= omitted <= ceildiv(bits, 64), "omitted H span")


class Assignment:
    def __init__(self, plan, truth, geo=None, graph=None):
        self.small = graph is not None
        if self.small:
            ledger = plan
            strides = {p: m.STRIDES.get(p-(1 << 60), 64) for p, *_ in plan}
            self.shifts = {p+(1 << 60): shift for p, _, _, shift, _ in f.cases()}
        else:
            ledger, strides = roster(plan)
        self.graph = graph
        self.selected, self.key = select(ledger, truth, self.small)
        self.heap = len(ledger)*NEW_SIZE
        self.catalog = 4+19*len(ledger)+18*len(self.selected)
        if geo is not None:
            self.geometry = model_geo(geo, self.selected, strides)
            if not self.small:
                self.prior = {name: prior_rows(self.selected, name) for name in m.BASE}
                self.previous = self.prior["guard"]

    def parse(self, raw, arm, mode, count):
        lines = read_rows(raw, HEADER)
        need(arm in m.VARIANTS, "unregistered policy")
        variant = m.IDS[arm]
        passes = []
        for iteration in range(count):
            tables = []
            for expected in self.selected:
                p, n, g, total, b = expected
                rec = next(lines, None)
                need(rec is not None and rec[:6] == (iteration, *expected), f"{arm} {p} answer/order")
                need(rec[-1] == variant, f"{arm} policy mismatch")
                row = dict(zip(HEADER, rec, strict=True))
                need((row["receipt_heap"], row["catalog_words"]) == (self.heap, self.catalog),
                     "receipt or catalog accounting")
                if mode == "time":
                    need(not any(rec[10:-1]) and row["pass_ns"] > 0, "timed counters")
                else:
                    need(row["pass_ns"] == row["ns"] == 0, "trace clocks")
                    geo = self.geometry[p]
                    if self.small:
                        check = m.expected(p, self.graph[p], b, self.shifts[p], arm)
                        cost_equal(p, arm, row, check, COSTS)
                        need(row["s_span"] == geo[2] and row["e_span"] == geo[4]*int(row["e_values"] > 0),
                             "fixture span")
                    else:
                        backend, width = m.route(arm, n, g, b)
                        work = self.prior[backend][p]
                        expected_work = m.staged(work, n, b, width)
                        cost_equal(p, arm, row, expected_work, COSTS)
                        trace(backend, work, self.previous[p], geo)
                tables.append(row)
            need(len({r["pass_ns"] for r in tables}) == 1, "unstable pass")
            elapsed = sum(r["ns"] for r in tables)
            need(elapsed <= tables[0]["pass_ns"] and (elapsed > 0 or mode == "trace"), "kernel time")
            passes.append(tables)
        need(next(lines, None) is None, "extra row")
        return passes


def paired(tables, factors=None):
    for a, s, k, j in zip(*(tables[arm] for arm in m.BASE), strict=True):
        p = a["predicate"]
        cost_equal(p, "joint", j, k, MANEUVERS+["h_values", "h_span"])
        cost_equal(p, "joint", j, s, ["s_fast", "e_fast", "s_fetches", "e_fetches"])
        need(j["h_fetches"] <= min(k["h_fetches"], s["h_fetches"]), "H deletion monotonicity")
        if not k["skipped_ones"]:
            need(s["h_fetches"] == j["h_fetches"], "H unchanged")
    if factors:
        factor_check(tables["stream"],factors)


def factor_check(stream, factors):
    for s, subjects, ends, hist in zip(stream, *(factors[p] for p in m.FACTORS),
                                      strict=True):
        p = s["predicate"]
        cost_equal(p, "subjects", subjects, s, ["s_fast", "s_fetches"])
        cost_equal(p, "ends", ends, s, ["e_fast", "e_fetches"])
        cost_equal(p, "hist", hist, s, ["h_fetches"])
