"""Recheck historical BGP, skew, integration and multi-input measurements."""
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import gzip
import json
from pathlib import Path
import re
from statistics import median
import sys
from uuid import UUID

from catalog import catalog, packed_multi
from report import (BOTH, CONTROLS, MODES, SMALL, check_stores, controls,
                    measurements, require, summarize)

# Dispatch counters only describe the separate instrumented HTTP pass.
_saved = sys.path.copy()
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wdbench"))
try:
    from packed_dispatch import events
finally:
    sys.path[:] = _saved


BUILDS = {"bgp": ("crj5", "mix7"), "probes": ("crj5", "mix8"), "skew": ("crj6", "mix12"),
          "confirm": ("crj6", "mix12"), "multi": ("crj6", "mix15")}
PROJECT = ("off", "adaptive-decoded", "adaptive-stream", "adaptive-full")
PROBES = ("03-strided", "13-sparse", "14-skew", "15-tiny", "20-scattered",
          "21-clustered", "22-half", "23-reverse", "24-misses")


@dataclass(frozen=True)
class Panel:
    label: str
    names: tuple
    arms: tuple = BOTH
    store: str = "v5"
    source: str = "plain"
    seed: str | None = None
    filter_mode: str | None = None
    multi: str | None = None
    isolated: bool = False
    prologue: tuple = ()
    candidate: str = "candidate"
    modes: tuple = MODES
    turns: int = 2


def panels(case, texts):
    seeds = tuple(k for k in texts if k.startswith("seed-"))
    if case == "bgp":
        yield Panel("v5-seed", seeds, ("main", "off", "plain", *PROJECT[1:]), seed="packed")
        yield Panel("both-seed", seeds, ("off", "plain", *BOTH[1:]), store="both",
                    source="all", seed="adaptive")
    elif case == "confirm":
        core = tuple(k for k in texts if k not in seeds)
        yield Panel("core", core, CONTROLS)
        layout = tuple(f"{name}-{kind}" for name in ("dense", "sparse", "adaptive") for kind in ("stream", "full"))
        yield Panel("layout", core, ("off", *layout))
        yield Panel("seed", seeds, ("main", "off", "plain", *BOTH[1:]), seed="packed")
        yield Panel("isolated", SMALL, ("main", *BOTH), isolated=True)
        for src in ("plain", "osp", "gap", "all"):
            yield Panel("both-" + src, (*SMALL[:2], "05-three", *SMALL[2:]), store="both", source=src)
    elif case == "multi":
        multi = tuple(k for k in texts if k[:2].isdigit() and int(k[:2]) >= 25)
        yield Panel("legacy", multi, ("main", *PROJECT), multi="off", candidate="legacy")
        for policy in ("off", "window", "feedback", "adaptive"):
            yield Panel("multi-" + policy, multi, ("main", *PROJECT), multi=policy)
        for policy in ("off", "feedback", "adaptive"):
            yield Panel("prime-" + policy, multi, ("main", "off", *CONTROLS[3:]), multi=policy,
                        prologue=packed_multi.PRIME)
        yield Panel("first", (multi[0], multi[1], multi[6], multi[7], multi[-1]),
                    ("main", *BOTH), isolated=True, multi="adaptive")
    else:
        for policy in ("sweep", "fence", "target", "adaptive"):
            yield Panel("probes-" + policy, PROBES, PROJECT, filter_mode=policy)
        if case == "skew":
            yield Panel("fresh", (*PROBES[4:7], PROBES[8]), isolated=True, filter_mode="adaptive")
        else:
            for policy in ("fence", "adaptive"):
                yield Panel("first-" + policy, (PROBES[1], PROBES[2], *PROBES[4:]), isolated=True,
                            filter_mode=policy, modes=("ids",), turns=4)


@lru_cache(maxsize=2)
def fixture(needles):
    n = 262144 if needles else 131072
    source, total, texts, answers = catalog(n, needles)
    return source, texts, answers, dict(items=n, triples=total, **({"needles": True} if needles else {}))


def effects(arms, names):
    baseline = arms["off"]
    data = {}
    for arm, records in arms.items():
        sample = {q: records[q] for q in names}
        report = summarize(sample)
        if arm != "off":
            ratios = {q: round(median(median(test) / median(control)
                                      for test, control in zip(records[q], baseline[q], strict=True)), 6)
                      for q in names}
            report.update(median_paired_time_ratio=ratios, slower=sum(r > 1 for r in ratios.values()))
        data[arm] = report
    return data


def panel(ledger, spec, texts, answers, size):
    r = controls(ledger, spec.label, spec.store, spec.arms, spec.source, spec.isolated, spec.candidate)
    require((r.get("bgp_seed"), r.get("filter_mode"), r.get("multi")) ==
            (spec.seed, spec.filter_mode, spec.multi), "unexpected switches")
    roster = spec.prologue + spec.names
    expected = {q: answers[q] for q in roster}
    reference = dict(size, answers=expected)
    if spec.prologue:
        reference["prologue"] = list(spec.prologue)
    require(reference == r["reference"] and tuple(r["query_sha256"]) == roster
            and r["query_sha256"] == {q: sha256(texts[q].encode()).hexdigest() for q in roster},
            "changed queries, priming sequence or reference answers")
    samples, first = measurements(r, roster, spec.arms, expected, spec.modes, spec.turns)
    result = dict(attempts=len(r["attempts"]), query_visits=len(r["attempts"]) * len(roster),
                  suite_max_rss_kib=ledger["usage"][spec.label]["max_rss_kib"],
                  warm={mode: effects(arms, spec.names) for mode, arms in samples.items()})
    if spec.prologue:
        result["prologue"] = {mode: effects(arms, spec.prologue) for mode, arms in samples.items()}
    if spec.isolated:
        result["first"] = {mode: effects(arms, spec.names) for mode, arms in first.items()}
    result["diagnostics"] = {arm: events("\n".join(line for q in spec.names for line in traces[q]).encode())
                             for arm, traces in r["diagnostics"].items()}
    return result


def check(ledger, case):
    main, candidate = BUILDS[case]
    labels = dict(main=main, candidate=candidate, case=case, threads="4")
    roles = {"main", "candidate"}
    if case == "multi":
        labels["legacy"] = "mix12"
        roles.add("legacy")
    require(ledger["format"] == "packed-campaign-v1" and ledger["build"] == labels
            and str(UUID(ledger["boot"])) == ledger["boot"], "wrong campaign")
    binaries = ledger["binaries"]
    require(set(binaries) == roles and all(set(row) == {"triplelight", "examples/embedded_bench"}
            and all(re.fullmatch("[0-9a-f]{64}", digest) for digest in row.values())
            for row in binaries.values()), "bad binary identity")
    for exe in binaries["main"]:
        require(len({row[exe] for row in binaries.values()}) == len(roles), "identical binaries")
    source, texts, answers, size = fixture(case in ("probes", "skew", "multi"))
    require(ledger["source"] == source, "graph changed")
    design = list(panels(case, texts))
    stores = check_stores(ledger, {s.store for s in design}, size["triples"])
    require(set(ledger["panels"]) == {s.label for s in design}, "incomplete panels")
    steps = {"prepare"}
    for name in stores:
        steps.update((name+"-ingest", name+"-verify"))
        if name != "v5":
            steps.add(name+"-check")
    for spec in design:
        steps.add(spec.label)
        if case in ("confirm", "skew", "multi"):
            steps.add(spec.label+"-report")
            if "main" in spec.arms:
                steps.add(spec.label+"-main")
    require(set(ledger["usage"]) == steps and all(t["exit"] == 0 for t in ledger["usage"].values())
            and sorted(ledger["status"]) == sorted([step, "ok"] for step in steps), "failed or missing step")
    return dict(stores=stores, panels={s.label: panel(ledger, s, texts, answers, size) for s in design})


def report(root):
    output, snapshots, binaries = {}, {}, {}
    environment = set()
    for case in BUILDS:
        raw = (root / (case + ".json.gz")).read_bytes()
        ledger = json.loads(gzip.decompress(raw))
        result = check(ledger, case)
        environment.add((ledger["boot"], ledger["kernel"]))
        for role, pair in ledger["binaries"].items():
            require(binaries.setdefault(ledger["build"][role], pair) == pair, "binary changed")
        for name, entry in ledger["stores"].items():
            key = ledger["source"], name
            require(snapshots.setdefault(key, entry) == entry, "snapshot changed")
        output[case] = dict(sha256=sha256(raw).hexdigest(), **result)
    require(len(environment) == 1, "boot or kernel changed")
    return output


if __name__ == "__main__":
    print(json.dumps(report(Path(sys.argv[1])), indent=2, sort_keys=True))
