"""Frozen WDBench selectors, budgets and independent answers for the three result interfaces."""
from dataclasses import dataclass
from pathlib import Path
import re

import owned_lexical as lex
from audit_pack import DERIVED, STORE, SUPPORT, encoded, ordered, parse, require, same, sha, uint, validate
from prepare import FILES, REVISION, digest
from run import TRIPLES, graph

RESULTS = Path(__file__).resolve().parents[2] / "results"
JENA = {
    "gate": ("vldb-wave68/gate/derived.json", "29c83a661e6392bf954a6182e5ab5f68fc20330dd94954dfd424f873f73288c5"),
    "full": ("vldb-wave75/derived.json", "e98c84dc0dfa205dad4458d822d9e193e789a92fe3aace4593fce7dd00420aee"),
}
HDT = ("crj-reference/independent-v1.json", "crj-support/independent.json", "crj-closed/independent.json",
       "crj-bridge/independent.json", "crj-reference/disjoint-171.json")
CHECKED = "b8ed9f5dc288638e25713609962b21265cc6b31f0b50ce505b90e9ca4c2fd94c"
COHORT = "6c06118a727e3bbf3315df7f97400326e5e07b1377c955e38bc8c8b5d6769e8b"
CGROUP = {"memory.max": 12_288 << 20, "memory.swap.max": 0, "memory.oom.group": 1}
BINARY = {"owned": "wdbench-owned", "ids": "wdbench-ids", "http": "triplelight"}
ARMS = {"base": dict(crj=None, support=None, closed=None),
        "integrated": dict(crj="auto", support="bits", closed="components")}
CACHE = {f"cold{n}": f"c2rpqs/{n}" for n in (124, 125, 129, 234)}
# Seven diagnostic queries in their original full-corpus order. Four
# bound-selection training cases have HDT evidence, three controls have Jena.
BOUND = ("paths/510", "c2rpqs/126", "c2rpqs/272", "paths/213", "c2rpqs/124", "c2rpqs/127", "c2rpqs/123")
BOUND_HASH = "b14581920da215d1eb9ecb0b01b958fe2a72d60bc73551804e2d6bfb3545f5ca"
SUITES = ("cohort", "gate", "full", "bound7", *CACHE)
MIRROR = ("base", "integrated", "integrated", "base", "integrated", "base", "base", "integrated")


def fingerprint(value, cap):
    return (isinstance(value, list) and len(value) == 2 and uint(value[0])
            and value[0] <= cap and bool(sha(value[1])))


def anchor_inputs():
    """Reconstruct both VM inputs from the published independent HDT receipts."""
    checked = dict(answers={}, query_sha256={})
    for name in HDT:
        record = parse((RESULTS / name).read_bytes())
        require(record["graph_variant"] == DERIVED and record["source_commit"] == REVISION
                and all(record[k] == SUPPORT[k] for k in ("hdt_sha256", "mapping_sha256", "expected_triples"))
                and record["query_sha256"].keys() == record["answers"].keys()
                and all(fingerprint(x, 1_000_000) for x in record["answers"].values()), "HDT identity")
        for k in checked:
            require(checked[k].keys().isdisjoint(record[k]), "overlapping HDT references")
            checked[k].update(record[k])
        if name == HDT[0]:
            core = sorted(record["answers"], key=lambda key: digest(key.encode()))
        if name == HDT[-2]:
            cohort = core + sorted(checked["answers"].keys() - set(core))
    require(digest(encoded(checked)) == CHECKED and digest(encoded(cohort)) == COHORT, "changed HDT controls")
    return checked, cohort


def reference(suite):
    """Only exact typed Jena bags from the derived graph qualify as independent answers."""
    if suite not in JENA:
        return {}
    name, expected = JENA[suite]
    raw = (RESULTS / name).read_bytes()
    require(digest(raw) == expected, "changed Jena ledger")
    record = parse(raw)
    validate(record)
    require(record["suite"] == suite and record["graph"] == DERIVED, "different Jena cohort or graph")
    return {k: v for k, v in record["modes"]["jena"]["outcomes"].items() if isinstance(v, list)}


@dataclass(frozen=True)
class Design:
    suite: str
    mode: str
    policy: str
    lexical: bool = False

    def __post_init__(self):
        suites = (*SUITES, lex.SUITE) if self.lexical else SUITES
        require(self.mode in BINARY and self.suite in suites, "unknown interface or suite")
        require(self.policy in (ARMS if self.suite in JENA else ("mirror",)), "wrong policy schedule")

    def schedule(self):
        if self.suite == lex.SUITE:
            return list(MIRROR[:4])
        return list(MIRROR) if self.policy == "mirror" else [self.policy]

    def keys(self):
        if self.suite in JENA:
            return [c.key for c in ordered(self.suite)]
        if self.suite in CACHE:
            return [CACHE[self.suite]]
        if self.suite == "bound7":
            return list(BOUND)
        if self.suite == lex.SUITE:
            return list(lex.KEYS)
        return anchor_inputs()[1]

    def limits(self):
        expanded = self.suite == "cohort"
        return dict(cache_mb=6144, memory_mb=1024, expected_triples=TRIPLES, startup_timeout=300,
                    timeout=180 if expanded else 60, grace=2, max_rows=1_000_000 if expanded else 100_000,
                    max_bytes=(512 if expanded else 32) << 20)

    def questions(self, hashes):
        """Require both the complete query order and each digest before any worker starts."""
        require(self.keys() == list(hashes), "different assignment or order")
        if self.suite in JENA:
            manifest = dict(source_commit=REVISION, source_sha256={k: v for k, (_, v) in FILES.items()},
                            suite=self.suite, query_sha256=hashes)
            require(digest(encoded(manifest)) == SUPPORT[self.suite + "_manifest_sha256"], "request identity")
        if self.suite == "bound7":
            require(digest(encoded(hashes)) == BOUND_HASH, "bound request identity")
        if self.suite == lex.SUITE:
            require(digest(encoded(hashes)) == lex.HASHES, "lexical request identity")
        checked, _ = anchor_inputs()
        jena = reference(self.jena_source())
        extra = lex.supplement(RESULTS, jena | checked["answers"]) if self.has_supplement() else {}
        answers = {}
        for key, value in hashes.items():
            evidence = {}
            if key in checked["answers"]:
                require(checked["query_sha256"][key] == value, "changed HDT request")
                evidence["hdt"] = checked["answers"][key]
            if key in jena:
                evidence["jena"] = jena[key]
            if key in extra:
                evidence["hdt_tail"] = extra[key]
            if self.suite == lex.SUITE:
                require(evidence, "missing warm answer")
            expected = next(iter(evidence.values()), None)
            require(all(same(v, expected) for v in evidence.values()), "disagreeing independent bags")
            answers[key] = (list(evidence), expected)
        return answers

    def jena_source(self):
        return "full" if self.suite in ("bound7", lex.SUITE) else self.suite

    def has_supplement(self):
        return self.lexical and self.suite in ("full", lex.SUITE)

    def contract(self, hashes):
        controls = {a: ARMS[a] for a in dict.fromkeys(self.schedule())}
        source = self.jena_source()
        snapshot = graph(False)
        require(snapshot == dict(dataset=SUPPORT["dataset"], graph_variant=DERIVED,
                                 source_hdt_sha256=SUPPORT["hdt_sha256"], mapping_sha256=SUPPORT["mapping_sha256"]),
                "changed graph variant")
        extra = dict(supplement_sha256=lex.SUPPLEMENT) if self.has_supplement() else {}
        if self.suite == lex.SUITE:
            extra["selection_sha256"] = lex.SOURCE
        repeats = 2 if self.suite in CACHE or self.suite == lex.SUITE else 1
        return dict(format="wdbench-results-v1", suite=self.suite, mode=self.mode, policy=self.policy,
                    schedule=self.schedule(), repeats=repeats, settings=controls, **extra,
                    query_sha256=hashes, graph=snapshot, store=STORE, source_commit=REVISION,
                    worker=BINARY[self.mode], threads=4, stats=False, limits=self.limits(), cgroup_v2=CGROUP,
                    hdt_sha256=CHECKED, cohort_sha256=COHORT,
                    jena_sha256=JENA[source][1] if source in JENA else None)


def revision(value):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{40}", value), "invalid revision")
    return value
