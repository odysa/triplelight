"""Score incomplete counts and observer membership separately from completed typed answers."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from .. import rescore_full
from .capture import ID_COUNTS, MAIN, OBSERVER, ORDER, OUT, RESULTS, canonical, load, published, validate
from audit_pack import LIMITS, parse, require, same, uint
import counts
from prepare import digest

JENA_COUNTS = "fbb698a6b6eaa30792e25b517d708a6743b99af1b128a0693acad65a9fe047e9"


def anchors():
    ordinary, identity = rescore_full.references(RESULTS / "wdbench-hdt-tail/answers.json")
    sizes = {key: (source, row[0]) for key, (source, row) in ordinary.items()}
    sizes[rescore_full.BLANK] = ("blank_526", identity["blank_526"]["rows"])
    wave = RESULTS / "vldb-wave75"
    raw, numbers = (wave / "derived.json").read_bytes(), (wave / "derived-counts.json").read_bytes()
    require(digest(numbers) == JENA_COUNTS and digest(raw) == identity["jena_sha256"], "different Jena study")
    body = parse(numbers)
    require(same(counts.build(raw, body), body), "invalid Jena sizes")
    calls = parse(raw)["modes"]["jena"]["outcomes"]
    rows = body["modes"]["jena"]["series"]["row_counts"]
    lower = set()
    require(tuple(calls) == ORDER, "wrong Jena order")
    for (key, outcome), value in zip(calls.items(), rows, strict=True):
        if outcome == "oversized_rows":
            require(value is None, "truncated Jena reference")
            lower.add(key)
        if outcome == "unsupported_bnode":
            require(key not in sizes and uint(value, 1), "overlapping blank-node count")
            sizes[key] = ("jena_blank", value)
    return ordinary, sizes, lower, dict(identity, jena_counts_sha256=JENA_COUNTS)


def tally(values):
    return dict(queries=len(values), rows=sum(values))


def coverage(rows, expected, lower):
    """Non-typed observations only. Preserve status, disagreements, and absent references."""
    observed, checked, missing = defaultdict(list), defaultdict(list), []
    conflicts, lower_matches, lower_conflicts = {}, [], {}
    for key, status, n in rows:
        observed[status].append(n)
        if key in lower:
            if n > LIMITS["max_rows"]:
                lower_matches.append(key)
            else:
                lower_conflicts[key] = n
        if key not in expected:
            missing.append(n)
        else:
            source, want = expected[key]
            if want == n:
                checked[source].append(n)
            else:
                conflicts[key] = dict(source=source, expected=want, observed=n)
    require(len(rows) == sum(map(len, checked.values())) + len(conflicts) + len(missing), "size partition")
    return dict(observed={s: tally(v) for s, v in observed.items()},
                independent={s: tally(v) for s, v in checked.items()},
                conflicts=conflicts, no_size_reference=tally(missing),
                jena_row_threshold=dict(consistent=len(lower_matches), conflicts=lower_conflicts))


def assess(rows, census, ordinary, sizes, lower):
    status_by_hook = defaultdict(Counter)
    accepted, no_typed = [], []
    differences, unverified, worker, bodies = {}, {}, [], []
    for key, entry, label in zip(ORDER, rows, census, strict=True):
        status, n, fingerprint, length = entry
        status_by_hook[label][status] += 1
        if status == "ok":
            answer = [n, fingerprint]
            if key not in ordinary:
                unverified[key] = answer
            elif not same(answer, ordinary[key][1]):
                differences[key] = answer
            else:
                accepted.append(n)
        else:
            no_typed.append(key)
            if n is not None:
                worker.append((key, status, n))
            if length is not None:
                bodies.append((key, status, length))
    require(len(accepted) + len(unverified) + len(differences) + len(no_typed) == len(ORDER), "typed partition")
    return dict(attempts=len(ORDER), incomplete=len(no_typed), matched=tally(accepted),
                typed_mismatches=differences, typed_unscored=unverified, observer_strata=status_by_hook,
                ids_count_only=coverage(worker, sizes, lower), http_array_only=coverage(bodies, sizes, lower))


def cross(identifiers, http):
    """An interface agreement is diagnostic. The two interfaces can share a bug."""
    yes, no, missing = [], {}, []
    outcomes = defaultdict(Counter)
    for key, a, b in zip(ORDER, identifiers, http, strict=True):
        outcomes[b[0]][a[0]] += 1
        if b[3] is not None:
            if a[1] is None:
                missing.append(key)
            elif b[3] == a[1]:
                yes.append(b[3])
            else:
                no[key] = [b[3], a[1]]
    return dict(http_by_ids=outcomes, array_agreement=tally(yes), array_disagreement=no, no_id_count=missing)


def cohort(packet):
    rows = packet["profiles"][packet["jobs"][MAIN]["profile"]]
    return {key: entry for key, entry in zip(ORDER, rows, strict=True) if entry[0] in ID_COUNTS}


def score(packet, extra=None):
    validate(packet)
    ordinary, sizes, lower, identity = anchors()
    profiles = packet["profiles"]
    jobs = packet["jobs"]
    census = packet["observer"]["queries"]
    duplicates, disputes = Counter(), {}
    for key, (source, n) in (extra or {}).items():
        require(key in ORDER and uint(n), "invalid extra anchor")
        if key not in sizes:
            sizes[key] = (source, n)
        elif sizes[key][1] == n:
            duplicates[sizes[key][0]] += 1
        else:
            disputes[key] = dict(previous=sizes[key], added=(source, n))
    results = {}
    for name, job in jobs.items():
        rows = profiles[job["profile"]]
        result = assess(rows, census, ordinary, sizes, lower)
        if job["mode"] == "http":
            pair = name.replace("-http-", "-ids-")
            if pair in jobs:
                require(jobs[pair]["revision"] == job["revision"] and jobs[pair]["policy"] == job["policy"],
                        "different comparison revision")
                result["cross_interface"] = cross(profiles[jobs[pair]["profile"]], rows)
            else:
                result["missing_ids_job"] = pair
        results[name] = result
    base = cohort(packet)
    return dict(format="wd-cardinality-scores-v1", observation_sha256=digest(canonical(packet)),
                reference_identity=identity, available=Counter(src for src, _ in sizes.values()),
                anchor_agreements=duplicates, anchor_disagreements=disputes, observer_job=OBSERVER,
                classes=Counter(census), main_counts_by_family=Counter(key.split("/")[0] for key in base),
                main_count_cases_sha256=digest(canonical(list(base))), jobs=results)


def errors(report):
    if report["anchor_disagreements"]:
        return True
    for row in report["jobs"].values():
        if row["typed_mismatches"] or row.get("cross_interface", {}).get("array_disagreement"):
            return True
        for name in ("ids_count_only", "http_array_only"):
            if row[name]["conflicts"] or row[name]["jena_row_threshold"]["conflicts"]:
                return True
    return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, default=OUT / "observations.json.gz")
    parser.add_argument("--public", type=Path, default=RESULTS / "crj-corpus")
    args = parser.parse_args()
    observations = load(args.capture)
    published(observations, args.public)
    result = score(observations)
    print(json.dumps(result, sort_keys=True, indent=2))
    raise SystemExit(int(errors(result)))
