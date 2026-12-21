"""Freeze the spill shape census and separately labelled projection controls.

Only fingerprints, reason codes, aggregate counts and independent answers
are public. Neither the source text nor individual posting lengths are saved.
"""
import argparse
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
import json
import os
from pathlib import Path
import re
import subprocess

from bench.vldb.wdbench.prepare import Case, FILES, REVISION, cases, digest

ROOT = Path(__file__).resolve().parents[2] / "results"
STORE = "6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202"
TRIPLES = 1_253_567_798
REFERENCES = {
    "vldb-wave75/original.json": "b5ead0fdf9846d425542df1499404e9be9583204dee5423e32ffeabb4b12ecb9",
    "vldb-wave75/derived.json": "e98c84dc0dfa205dad4458d822d9e193e789a92fe3aace4593fce7dd00420aee",
    "vldb-packed-v5/reference.json": "6daad40d10b8158c5af6e0561ca240b7abf041d34ccbd083d4119aac9acbc1c0",
}
CAP = 100_000
MAX_BYTES = 32 << 20
CACHE_MIB = 1024
QUERY_SECONDS = 15
WALL_SECONDS = 30
REASONS = (
    "excluded_scope_safe", "possible_projection", "uncertain_expression",
    "uncertain_modifier", "uncertain_graph", "uncertain_dataset",
    "unsupported_form", "parse_error",
)
PAIR = re.compile(
    rb"SELECT \* WHERE \{\s*(?P<x>\?x[0-9]+)\s+(<[^<>\s]+>)\s+(<[^<>\s]+>)"
    rb"\s*\.\s*(?P=x)\s+(<[^<>\s]+>)\s+(<[^<>\s]+>)\s*\.?\s*\}"
)
ROLES = ("small", "empty", "balanced", "skew")
POLICIES = ("legacy", "stream", "packed", "observed")
MODES = ("ids", "owned")
QUOTAS = (1, 4, 8, 16, 32, 64)
VARIANTS = ("original", "right_large", "right_small")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def signature(value):
    return digest(encoded(value))


def environment():
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_"))}
    return dict(clean, RAYON_NUM_THREADS="1")


def references():
    archives = []
    for name, expected in REFERENCES.items():
        source = (ROOT / name).read_bytes()
        require(digest(source) == expected, "wrong independent reference")
        archives.append(json.loads(source))
    original, mapped, packed = archives
    require(packed["base_sha256"] == STORE, "foreign physical reference")
    return (original["modes"]["jena"]["outcomes"],
            mapped["modes"]["jena"]["outcomes"], packed["cases"])


def project_orders(case):
    var, p, o, q, v = PAIR.fullmatch(case.query).groups()
    def sub(predicate, obj):
        return b"{ SELECT * WHERE { " + b" ".join((var, predicate, obj)) + b" } }"
    a, b = sub(p, o), sub(q, v)
    return tuple(b"SELECT * WHERE { " + first + b" " + second + b" }"
                 for first, second in ((a, b), (b, a)))


CAMPAIGNS = {
    "ids": "e94e18de5e54574ff9538835a9b4904e7aa6aef91023b6009576c5caa356967c",
    "http": "9e058f60dd314a0711e5440d3b65c548cc6a64b4c94dff52963cd889cc90c881",
}


def pressure():
    """Public earlier full run only. Never transfer its timings to this worker."""
    _, jena, _ = references()
    matched = {key: v for key, v in jena.items() if isinstance(v, list)}
    cohorts, summaries = [], {}
    for mode, expected in CAMPAIGNS.items():
        data = (ROOT / f"vldb-wave75/sweep7-{mode}.json").read_bytes()
        require(digest(data) == expected, "wrong historical run")
        run = json.loads(data)
        require(run["base_sha256"] == STORE and run["graph"] == "derived-55-v1"
                and run["limits"] == dict(max_rows=CAP, max_bytes=MAX_BYTES, timeout_s=60, grace_s=2),
                "historical base or caps changed")
        outcomes = run["modes"][mode]["outcomes"]
        require(outcomes.keys() == jena.keys() and all(outcomes[k] == v for k, v in matched.items()),
                "reference coverage differs")
        cohort = {k for k, v in outcomes.items() if v == "memory_limit"}
        cohorts.append(cohort)
        summaries[mode] = dict(Counter("typed" if isinstance(v, list) else v for v in outcomes.values()))
    require(cohorts[0] == cohorts[1], "interfaces disagree on memory failures")
    cohort = cohorts[0]
    by_family = {name: dict(Counter(jena[k] for k in cohort if k.startswith(name+"/")))
                 for name in FILES}
    return dict(source="vldb-wave75", campaigns=CAMPAIGNS, arq_matched=len(matched), outcomes=summaries,
                shared_memory_limits=len(cohort), arq_on_memory_limits=dict(Counter(jena[k] for k in cohort)),
                arq_by_family=by_family)


@dataclass(frozen=True)
class Pair:
    case: Case
    answer: tuple
    lengths: tuple = field(repr=False)

    @property
    def stamp(self):
        return digest(self.case.query)

    @property
    def group(self):
        lo, hi = sorted(self.lengths)
        if hi > 500_000:
            return "large_input"
        if lo == 0:
            return "empty_input"
        if self.answer[0] == 0:
            return "empty_answer"
        return "small" if hi <= 8192 else "active"

    @property
    def ratio(self):
        return Fraction(max(self.lengths), min(self.lengths))

    def query(self, variant):
        if variant == "original":
            return self.case.query
        require(variant in VARIANTS, "unknown projection order")
        # A tie keeps source order for right_large and reverses for right_small.
        reverse = (self.lengths[0] > self.lengths[1]) == (variant == "right_large")
        return project_orders(self.case)[int(reverse)]


def eligible(population):
    original, mapped, packed = references()
    roster, excluded = {}, {}
    for case in population:
        if not PAIR.fullmatch(case.query):
            continue
        stamp = digest(case.query)
        require(stamp not in roster and stamp not in excluded, "duplicate pair")
        answer = original[case.key]
        require(answer == mapped[case.key], "reference graph disagreement")
        other = packed.get(case.key)
        if answer == "oversized_rows":
            require(other and other.get("at_least", 0) > CAP and "typed" not in other,
                    "independent row bound missing")
            excluded[stamp] = answer
            continue
        require(isinstance(answer, list) and other and answer == other["typed"]
                and 0 <= answer[0] <= CAP and re.fullmatch("[a-f0-9]{64}", answer[1]),
                "missing or inconsistent typed bag")
        roster[stamp] = case, tuple(answer)
    require((len(roster), len(excluded)) == (43, 9), "pair population changed")
    return roster, excluded


def choose(pairs):
    def group(name):
        return [row for row in pairs if row.group == name]
    chosen = {
        "small": min(group("small"), key=lambda row: (-min(row.lengths), row.stamp)),
        "empty": min(group("empty_answer"), key=lambda row: (-row.ratio, row.stamp)),
        "balanced": min(group("active"), key=lambda row: (row.ratio, row.stamp)),
        "skew": min(group("active"), key=lambda row: (-row.ratio, row.stamp)),
    }
    require(len({row.stamp for row in chosen.values()}) == len(ROLES), "duplicate role")
    return chosen



def preflight(chosen):
    """Independent shape and byte thresholds. Earlier denials or a
    failed run writer can violate the forecast and must stay visible."""
    labels = []
    for role, variant, _, quota, _, force in matrix():
        lo, hi = sorted(chosen[role].lengths)
        require(lo*hi > 64, "join below size guard")
        right = hi if variant == "right_large" else lo
        cap = quota << 20
        if variant == "original":
            label = "excluded"
        elif cap < 32*hi:
            label = "refused_without_write"
        elif force == "force" or cap < 128*right:
            label = "wrote"
        else:
            label = "no_write"
        labels.append(label)
    return dict(counts=dict(Counter(labels)), signature=signature(labels))


def selection(population, lengths):
    roster, excluded = eligible(population)
    require(lengths.keys() == roster.keys(), "incomplete cardinality capture")
    pairs = []
    for stamp, (case, answer) in roster.items():
        values = lengths[stamp]
        require(isinstance(values, list) and len(values) == 2 and
                all(type(n) is int and answer[0] <= n <= TRIPLES for n in values),
                "malformed physical cardinality")
        pairs.append(Pair(case, answer, tuple(values)))
    reasons = excluded | {row.stamp: row.group for row in pairs}
    chosen = choose(pairs)
    selected = {name: dict(original=row.stamp, answer=list(row.answer),
                           variants={v: digest(row.query(v)) for v in VARIANTS})
                for name, row in chosen.items()}
    manifest = dict(denominators=dict(Counter(reasons.values())), labels=reasons,
                    selected=selected, cardinalities_sha256=signature(lengths), preflight=preflight(chosen))
    return chosen, manifest


def matrix():
    labels = []
    for role in ROLES:
        for mode in MODES:
            for variant in VARIANTS:
                policies = ("legacy", "observed") if variant == "original" else POLICIES
                for policy in policies:
                    for quota in QUOTAS:
                        labels.append((role, variant, mode, quota, policy, "auto"))
                    if variant != "original":
                        labels.append((role, variant, mode, 64, policy, "force"))
    require(len(set(labels)) == len(labels) == 544, "invalid grid")
    return sorted(labels, key=lambda row: signature(["spill-probe-v1", *row]))


def protocol():
    return dict(format="spill-probe-v1", source=REVISION, base_sha256=STORE,
                references=REFERENCES, historical=pressure(), triples=TRIPLES, cache_mib=CACHE_MIB, rows=CAP,
                max_bytes=MAX_BYTES, timeout_s=QUERY_SECONDS, supervisor_s=WALL_SECONDS,
                attempts=len(matrix()), schedule_sha256=signature(matrix()))


def inspect(binary, population, store=None):
    lines = [row.query for row in population]
    require(all(b"\n" not in line and b"\r" not in line for line in lines), "multiline query")
    command = [binary, "--shape"]
    if store is not None:
        require(digest((store / "MANIFEST").read_bytes()) == STORE, "unknown store")
        command = [binary, "--counts", store, str(CACHE_MIB)]
    process = subprocess.run(command, env=environment(), input=b"\n".join(lines)+b"\n",
                             stdout=subprocess.PIPE, check=True, timeout=120)
    values = process.stdout.decode("ascii").splitlines()
    if store is not None:
        require(digest((store / "MANIFEST").read_bytes()) == STORE, "changed store")
        require(values.pop(0) == f"ready {TRIPLES}", "wrong cardinality")
    require(len(values) == len(lines), "incomplete shape response")
    return values


def census(binary, population, chosen):
    labels = inspect(binary, population)
    require(set(labels) <= set(REASONS), "unknown structural classification")
    families = {}
    for category, (size, _) in FILES.items():
        members = sorted((digest(case.query), status) for case, status in zip(population, labels, strict=True)
                         if case.category == category)
        require(len(members) == size, "unexpected family size")
        families[category] = dict(queries=size, counts=dict(Counter(s for _, s in members)),
                                  classification_sha256=signature(members))
    controls = [Case(row.case.category, row.case.number, row.query(v))
                for row in chosen.values() for v in VARIANTS]
    statuses = inspect(binary, controls)
    require(statuses == ["excluded_scope_safe", "possible_projection", "possible_projection"] * len(chosen),
            "projection control no longer exercises the intended scope")
    return dict(queries=len(labels), families=families, counts={k: labels.count(k) for k in REASONS})


def generate(binary, source, lengths):
    population = cases(source, "full")
    chosen, manifest = selection(population, lengths)
    return dict(protocol(), census=census(binary, population, chosen), pairs=manifest)


def read_lengths(binary, source, store, lengths):
    if store:
        roster, _ = eligible(cases(source, "full"))
        labels = sorted(roster)
        lines = inspect(binary, [roster[k][0] for k in labels], store)
        return {key: list(map(int, line.split())) for key, line in zip(labels, lines, strict=True)}
    return json.loads(lengths.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("source", type=Path)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--lengths", type=Path, help="private cardinality file")
    inputs.add_argument("--store", type=Path, help="recompute cardinalities on a read-only base")
    args = parser.parse_args()
    lengths = read_lengths(args.binary, args.source, args.store, args.lengths)
    print(json.dumps(generate(args.binary, args.source, lengths), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
