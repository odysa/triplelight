"""Freeze the unmodified anchored SELECTs and independent control bags before graph access."""

import inspect
import re

from . import blank_reference as primary
from . import blank_sensitivity as alternate
from . import hdt_pairs as pairs
from docs.vldb import rescore
from docs.vldb.anchors.terms import term
from docs.vldb.cardinality import java, volume_io
from audit_pack import LIMITS, fingerprint, parse, require, same
from factor_scope import MANIFEST, pinned
from prepare import digest
import run


PRIMARY = "cabad7778161610ba18885bb12dba182bc5dfe5bdb5ae069ef55a42fa0fde77f"
TAIL = ("c2rpqs/239", "c2rpqs/254", "c2rpqs/280", "c2rpqs/171", "c2rpqs/168", "c2rpqs/427")
BLANK = "c2rpqs/507"
POSITIVE = "c2rpqs/317"
REFLEXIVE = "c2rpqs/316"
# A prior, separately collected control only. Its aggregate transcript pins stay public.
PAIR = dict(registration=pairs.REGISTRATION,
            samples="646c3d5b21f650051f967acf3b6db0b13eb20130432add4761833d917abae171",
            runtime="4f9b6f3ca2309c07df175fb3c605d51930b788194b245e3b514ca9782434d4d0")
SOURCES = [*primary.scope.SOURCES,
           *(volume_io.SOURCES / (name + ".java") for name in ("PathBlock", "VolumeGraph", "VolumeMeter")),
           java.SOURCES.parent / "witness/HdtWitness.java"]


def checked(path, sha256):
    raw = path.read_bytes()
    require(digest(raw) == sha256, "changed WDBench input")
    return parse(raw)


def shape(case):
    """Each object variable is fresh and projected. The path shares just the root."""
    match = alternate.FORM.fullmatch(case.query)
    require(case.category == "c2rpqs" and match and match["bgp"].startswith(b"?x1 "), "unregistered fragment")
    atoms = match["bgp"].removesuffix(b" . ").split(b" . ")
    fields = [a.split(b" ") for a in atoms]
    columns = [o for _, _, o in fields if o.startswith(b"?")]
    require(columns == [f"?x{i + 2}".encode() for i in range(len(columns))], "non-fresh object variable")
    fixed = sum(s != b"?x1" for s, _, _ in fields)
    path = re.sub(alternate.IRI, b"I", match["path"])
    kind = {b"?x1 (I/(I)*) I .": "star", b"?x1 (I/(I)+) I .": "positive",
            b"?x1 ((I)*/(I)*) I .": "double"}.get(path)
    require(kind and len(case.variables) == len(columns) + 1, "unexpected path or projection")
    return f"{kind}/{len(case.variables)}/{len(fields)}/{fixed}"


def controls(panel, pool):
    tail = checked(java.RESULTS / "wdbench-hdt-tail/answers.json", rescore.ANSWERS)
    prior = checked(pairs.PLAN, pairs.REGISTRATION)
    require(prior["graph"] == panel["graph"] and prior["query_sha256"][BLANK] == digest(pool[BLANK].query)
            and prior["targets"][BLANK]["stratum"] == "blank", "different blank control")
    result = {k: dict(source="jena", typed=v) for k, v in panel["controls"].items()}
    result.update({k: dict(source="hdt_tail", typed=tail[k]) for k in TAIL})
    result[BLANK] = dict(source="hdt_pairs", blank_nodes=4,
                         typed=[2089, "289be54c811869354773cec08b4ea2228d54f3439e6974602915b49d263f3f23"])
    require(len(result) == 10 and all(fingerprint(v["typed"]) for v in result.values()), "missing controls")
    return result


def check_pair(source, directory):
    """Optional offline audit of the original sealed positive blank control."""
    report, docs = pairs.verify(source, directory)
    require(same(report["provenance"], PAIR) and report["targets"][BLANK] == "isolated",
            "different pair capture")
    raw = (directory / "samples.jsonl").read_bytes()
    require(digest(raw) == PAIR["samples"], "changed pair records")
    example, = [row for row in map(parse, raw.splitlines()) if row["case"] == BLANK]
    expected = register(source)[0]["controls"][BLANK]
    require(same(docs["isolated"]["answers"][BLANK], expected["typed"])
            and example["blank_nodes"] == expected["blank_nodes"], "wrong positive control")


def register(source):
    base, _ = primary.registered(source)
    panel = checked(alternate.ROOT / "registration.json", alternate.REGISTRATION)
    old = checked(primary.PLAN.parent / "primary.json", PRIMARY)
    require(old["registration_sha256"] == panel["primary_registration"] == primary.REGISTRATION
            and same(base["graph"], panel["graph"]) and same(panel["limits"], LIMITS), "different primary graph")
    targets = {k: v for k, v in base["targets"].items() if v["witness"] == "hdt_path_count"}
    require(same(targets, panel["targets"]) and len(targets) == 14
            and sum(v["rows"] for v in targets.values()) == 328_318, "changed path cohort")
    prior = {k: old["cases"][k] for k in targets}
    require(set(prior.values()) == {"timeout", "client_timeout"}, "target already answered")

    pool = {c.key: c for c in pinned(source)}
    checks = controls(panel, pool)
    order = [*checks, *targets]
    queries = {k: digest(pool[k].query) for k in order}
    require(len(queries) == len(order) and all(queries[k] == h for k, h in panel["original_sha256"].items()),
            "substituted SELECT or repeated case")
    syntax = {k: shape(pool[k]) for k in order}
    require(pool[POSITIVE].query.replace(b")+", b")*", 1) == pool[REFLEXIVE].query
            and targets[POSITIVE]["rows"] == targets[REFLEXIVE]["rows"] == 21, "lost equal-length inclusion")
    plan = dict(format="wdbench-original-hdt-witness-v1", graph=base["graph"], manifest_sha256=MANIFEST,
                primary_registration=primary.REGISTRATION, primary_outcomes=PRIMARY,
                cohort_registration=alternate.REGISTRATION, tail_answers=rescore.ANSWERS,
                pair_control=PAIR, dependency_sha256=java.PIN, blank_node_check=run.ISOLATED_BNODES,
                source_sha256={str(p.relative_to(java.BENCH)): digest(p.read_bytes()) for p in SOURCES},
                term_decoder_sha256=digest(inspect.getsource(term).encode()),
                limits=dict(**LIMITS, heap_mib=4096, processors=2, **{k: volume_io.LIMITS[k] for k in (
                    "searches", "visits", "discoveries", "live")}),
                controls=checks, targets=targets, prior=prior, order=order, syntax=syntax, query_sha256=queries)
    return plan, [pool[k] for k in order]
