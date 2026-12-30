"""All five frozen WDBench files, no response-dependent selection."""
from collections import Counter, defaultdict
from common import canonical, digest, lines, read, require
from controls import count, query
from shapes import MOTIFS, classify

REVISION = "6767ee2612ad0cde510c3e2791f4ad7acf7794ab"
FILES = {
    "single_bgps": (280, "9cc37e9fab345adde151f04c3596c26cd716c049f1141cfb232f6cdfee53aa24"),
    "multiple_bgps": (681, "eda026a5b75018ce0c425d555bf357ddc3af361311ca7d84d9c8fb5ca583d348"),
    "opts": (498, "e6f8d1a24df1af3893f3f7ce4a372c494f5d101133ce5398b59fbd79988f5c7a"),
    "paths": (660, "d2a1aa87a2b256d22b71765648b7136eaa7942a8aa737e0b933e5106d2a81cec"),
    "c2rpqs": (539, "a3fa446a74c3c05a901708f41616d6d7861ddab7f082ce6107caeba372a7c233"),
}


STATUSES = (
    "count_joint", "count_star", "count_edge", "blocked_constant", "blocked_mixed",
    "blocked_alias_or_topology", "unsupported_predicate_variable", "unsupported_optional",
    "unsupported_path_or_operator", "unsupported_construct", "unsupported_grammar",
    "unsupported_encoding", "unsupported_size",
)
TIERS = ("full_joint", "full_star", "full_edge", "reduced_joint_only", "other_plain", "unsupported")


def source(directory):
    require(directory.is_dir(), "expected frozen Queries directory")
    for family, (n, expected) in FILES.items():
        data = read(directory/(family+".txt"), expected)
        records = data.splitlines()
        require(len(records) == n, "unexpected file length")
        for row, raw in enumerate(records, 1):
            ident, comma, body = raw.partition(b",")
            require(comma and ident == str(row).encode(), "case identity")
            yield family, family+"/"+str(row), body


def hash_iri(p):
    return digest(p[1:-1].encode())


def summarize(records):
    counts, motifs, tiers = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    cases, centers, derived = [], [], []
    # One predeclared derivative per predicate with any oriented three-atom window.
    # Every predicate is retained independently of whether the window was strict.
    families = defaultdict(Counter)
    first = {}
    inventory = set()
    for suite, case, body in records:
        require(case not in inventory, "duplicate case")
        inventory.add(case)
        original = digest(b"SELECT * WHERE { "+body+b" }")
        kind, atoms, candidate, windows = classify(body)
        if candidate is None:
            details = (None, None, None, None, None)
        else:
            k, i, j = candidate
            control = count(body.decode()).encode()
            details = (k+1, i, j, hash_iri(atoms[k][1]), digest(control))
            derived.append((case, original, kind, i, j, digest(control)))
        case_hits = Counter()
        seen = set()
        for k, p, hits in windows:
            case_hits.update(hits)
            centers.append((case, k+1, hash_iri(p), *(hits[m] for m in MOTIFS)))
            if any(hits[m] for m in MOTIFS[2:]):
                families[p].update(hits)
                first.setdefault(p, (case, k+1))
                seen.add(p)
        for p in seen:
            families[p]["cases"] += 1
        cases.append((case, original, 0, kind, len(atoms) or None, *details,
                      *(case_hits[m] for m in MOTIFS)))
        if candidate:
            tier = kind.replace("count_", "full_")
        elif case_hits["fresh_same"] or case_hits["fresh_same_shared_leaf"]:
            tier = "reduced_joint_only"
        else:
            tier = "other_plain" if atoms else "unsupported"
        require(kind in STATUSES and tier in TIERS, "unclassified case")
        for key in (suite, "all"):
            counts[key][kind] += 1
            tiers[key][tier] += 1
            for m in MOTIFS:
                motifs[key][m] += int(case_hits[m] > 0)
    projections = []
    for p in sorted(families, key=hash_iri):
        family = families[p]
        projections.append((hash_iri(p), *first[p], family["cases"],
                            digest(query(p[1:-1], "q11").encode()), *(family[m] for m in MOTIFS[2:])))
    columns = "case original_sha256 original_answers eligible_count_scope atoms middle i j predicate_sha256 count_sha256"
    def filled(book, labels):
        return {suite: {label: c[label] for label in labels} for suite, c in book.items()}
    report = dict(queries=len(cases), original_answers=0, disjoint_statuses=filled(counts, STATUSES),
                  disjoint_scope=filled(tiers, TIERS),
                  overlapping_case_totals=dict(motifs), body_count_candidates=len(derived),
                  derived_new_q11_predicates=len(projections))
    return report, {
        "cases.tsv": lines(columns.split()+list(MOTIFS), cases),
        "centers.tsv": lines(["case", "middle", "predicate_sha256", *MOTIFS], centers),
        "count_candidates.tsv": lines("case original_sha256 scope i j count_sha256".split(), derived),
        "new_workloads.tsv": lines(["predicate_sha256", "first_case", "middle", "cases",
                                    "new_q11_sha256", *MOTIFS[2:]], projections),
    }


def census(folder):
    result, data = summarize(source(folder))
    require(result["queries"] == 2_658, "unexpected population")
    result.update(revision=REVISION, files=FILES,
                  artifacts={k: digest(v) for k, v in data.items()})
    data["summary.json"] = canonical(result)
    return data


def selection(folder, case, middle, mode):
    """Opt-in local reproduction of one exact count or one deliberately new q11 workload."""
    found = None
    for _, key, body in source(folder):
        if key != case:
            continue
        _, atoms, approved, windows = classify(body)
        if mode == "count":
            require(approved and approved[0]+1 == middle, "no full body candidate here")
            found = count(body.decode())
        else:
            require(mode == "new-q11" and 1 <= middle <= len(atoms), "invalid middle")
            _, p, hits = windows[middle-1]
            require(any(hits[m] for m in MOTIFS[2:]), "no directed triple here")
            found = query(p[1:-1], "q11")
    require(found is not None, "missing case")
    return found.encode()
