"""Deterministic, synthetic stress cases used for development runs."""
import os
import time
from pathlib import Path

def gen_bsbm(path: str, *, scale: int = 1):
    """Scale entity counts together while preserving offers and reviews per product."""
    if type(scale) is not int or scale < 1:
        raise ValueError("scale must be a positive integer")
    if os.path.exists(path):
        return
    print(f"Generating synthetic BSBM-BI (scale {scale}) -> {path} ...", flush=True)
    t0 = time.perf_counter()
    n_types = 80
    n_producers = 1_000 * scale
    n_reviewers = 10_000 * scale
    n_features = 40
    n_products = 80_000 * scale
    n_reviews = 20 * n_products
    n_offers = 10 * n_products
    countries = ["US", "GB", "DE", "FR", "JP", "CA", "AU", "NL", "SE", "CH"]

    with open(path, "w", buffering=1 << 20) as f:
        rdf_type = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
        bsbm = "http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01/vocabulary/"
        rev = "http://purl.org/stuff/rev#"
        dc = "http://purl.org/dc/elements/1.1/"
        xsd = "http://www.w3.org/2001/XMLSchema#"

        for pt in range(n_types):
            f.write(f"<http://bsbm.org/ProductType{pt}> {rdf_type} <{bsbm}ProductType> .\n")
        for pr in range(n_producers):
            c = countries[pr % len(countries)]
            f.write(f"<http://bsbm.org/Producer{pr}> <{bsbm}country> <http://downlode.org/rdf/iso-3166/countries#{c}> .\n")
        for rv in range(n_reviewers):
            c = countries[rv % len(countries)]
            f.write(f"<http://bsbm.org/Reviewer{rv}> <{bsbm}country> <http://downlode.org/rdf/iso-3166/countries#{c}> .\n")
        for p in range(n_products):
            pt = (p // 1000) % n_types
            pr = (p * 7 + 1) % n_producers
            s = f"<http://bsbm.org/Product{p}>"
            f.write(f"{s} {rdf_type} <http://bsbm.org/ProductType{pt}> .\n")
            f.write(f"{s} <{bsbm}producer> <http://bsbm.org/Producer{pr}> .\n")
            # 3 features per product (for BI Q4)
            f1 = p % n_features
            f2 = (p * 7 + 3) % n_features
            f3 = (p * 13 + 11) % n_features
            f.write(f"{s} <{bsbm}productFeature> <http://bsbm.org/Feature{f1}> .\n")
            if f2 != f1:
                f.write(f"{s} <{bsbm}productFeature> <http://bsbm.org/Feature{f2}> .\n")
            if f3 != f1 and f3 != f2:
                f.write(f"{s} <{bsbm}productFeature> <http://bsbm.org/Feature{f3}> .\n")
        for r in range(n_reviews):
            p = r % n_products
            rv = (r * 13 + (r // n_products)) % n_reviewers
            month = ((r + (r // n_products) * 5) % 12) + 1
            day = ((r // 12) % 28) + 1
            s = f"<http://bsbm.org/Review{r}>"
            f.write(f"{s} <{bsbm}reviewFor> <http://bsbm.org/Product{p}> .\n")
            f.write(f"{s} <{rev}reviewer> <http://bsbm.org/Reviewer{rv}> .\n")
            f.write(f'{s} <{dc}date> "2026-{month:02d}-{day:02d}T00:00:00"^^<{xsd}dateTime> .\n')
            f.write(f'{s} <{bsbm}rating1> "{(r % 10) + 1}"^^<{xsd}integer> .\n')
        for o in range(n_offers):
            p = o % n_products
            price = 50 + ((o * 31) % 950)
            s = f"<http://bsbm.org/Offer{o}>"
            f.write(f"{s} <{bsbm}product> <http://bsbm.org/Product{p}> .\n")
            f.write(f'{s} <{bsbm}price> "{price}.00"^^<{bsbm}USD> .\n')
            f.write(f'{s} <{bsbm}deliveryDays> "{(o % 14) + 1}"^^<{xsd}integer> .\n')
    print(f"BSBM-BI generated in {time.perf_counter() - t0:.2f}s ({os.path.getsize(path)/1e6:.1f} MB)", flush=True)


def gen_lubm(path: str):
    if os.path.exists(path):
        return
    print(f"Generating LUBM (~10M triples) -> {path} ...", flush=True)
    t0 = time.perf_counter()
    rdf_type = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
    ub = "http://swat.cse.lehigh.edu/onto/univ-bench.owl#"
    xsd = "http://www.w3.org/2001/XMLSchema#"
    n_students = 1_200_000  # ~9.7M triples total
    n_profs = 24_000
    n_courses = 48_000

    with open(path, "w", buffering=1 << 20) as f:
        for pr in range(n_profs):
            u = pr % 100
            d = pr % 20
            ps = f"<http://www.Department{d}.University{u}.edu/Faculty{pr}>"
            f.write(f"{ps} {rdf_type} <{ub}Faculty> .\n")
            c1 = (pr * 2) % n_courses
            c2 = (pr * 2 + 1) % n_courses
            f.write(f"{ps} <{ub}teacherOf> <http://www.Department{d}.University{u}.edu/Course{c1}> .\n")
            f.write(f"{ps} <{ub}teacherOf> <http://www.Department{d}.University{u}.edu/Course{c2}> .\n")
        for c in range(n_courses):
            u = (c // 2) % 100
            d = (c // 2) % 20
            cs = f"<http://www.Department{d}.University{u}.edu/Course{c}>"
            f.write(f"{cs} {rdf_type} <{ub}Course> .\n")
        for i in range(n_students):
            pr = i % n_profs
            u = pr % 100
            d = pr % 20
            s = f"<http://www.Department{d}.University{u}.edu/Student{i}>"
            dept = f"<http://www.Department{d}.University{u}.edu>"
            adv = f"<http://www.Department{d}.University{u}.edu/Faculty{pr}>"
            c1 = (pr * 2 + (i % 2)) % n_courses
            c2 = (pr * 2 + 3) % n_courses
            f.write(f"{s} {rdf_type} <{ub}UndergraduateStudent> .\n")
            f.write(f"{s} <{ub}memberOf> {dept} .\n")
            f.write(f"{s} <{ub}advisor> {adv} .\n")
            f.write(f"{s} <{ub}takesCourse> <http://www.Department{d}.University{u}.edu/Course{c1}> .\n")
            f.write(f"{s} <{ub}takesCourse> <http://www.Department{d}.University{u}.edu/Course{c2}> .\n")
            f.write(f'{s} <{ub}name> "Student{i}" .\n')
            f.write(f'{s} <{ub}emailAddress> "Student{i}@Department{d}.University{u}.edu" .\n')
            f.write(f'{s} <{ub}score> "{(i * 37) % 1000}"^^<{xsd}integer> .\n')
    print(f"LUBM generated in {time.perf_counter() - t0:.2f}s ({os.path.getsize(path)/1e6:.1f} MB)", flush=True)


def gen_watdiv(path: str):
    if os.path.exists(path):
        return
    print(f"Generating WatDiv (~5M triples) -> {path} ...", flush=True)
    t0 = time.perf_counter()
    wsdbm = "http://db.uwaterloo.ca/~galuc/wsdbm/"
    sorg = "http://schema.org/"
    n_users = 500_000
    with open(path, "w", buffering=1 << 20) as f:
        for i in range(n_users):
            u = f"<http://db.uwaterloo.ca/~galuc/wsdbm/User{i}>"
            f.write(f"{u} <{wsdbm}likes> <http://db.uwaterloo.ca/~galuc/wsdbm/Product{i % 50000}> .\n")
            if i % 3 == 0:
                f.write(f"{u} <{wsdbm}likes> <http://db.uwaterloo.ca/~galuc/wsdbm/Product{(i + 1) % 50000}> .\n")
            f.write(f"{u} <{wsdbm}subscribes> <http://db.uwaterloo.ca/~galuc/wsdbm/Website{i % 2000}> .\n")
            f.write(f"{u} <{wsdbm}friendOf> <http://db.uwaterloo.ca/~galuc/wsdbm/User{(i * 7 + 1) % n_users}> .\n")
            if i % 4 == 0:
                f.write(f"{u} <{wsdbm}friendOf> <http://db.uwaterloo.ca/~galuc/wsdbm/User{(i * 13 + 3) % n_users}> .\n")
            f.write(f"{u} <{wsdbm}gender> <http://db.uwaterloo.ca/~galuc/wsdbm/Gender{i % 2}> .\n")
            f.write(f"{u} <{sorg}location> <http://db.uwaterloo.ca/~galuc/wsdbm/City{i % 500}> .\n")
            f.write(f"{u} <{sorg}nationality> <http://db.uwaterloo.ca/~galuc/wsdbm/Country{i % 50}> .\n")
            f.write(f'{u} <{sorg}email> "user{i}@example.org" .\n')
            f.write(f'{u} <{wsdbm}userId> "{i}" .\n')
    print(f"WatDiv generated in {time.perf_counter() - t0:.2f}s ({os.path.getsize(path)/1e6:.1f} MB)", flush=True)


# ---------------------------------------------------------------------------
# 2. Synthetic query shapes, distinct from the evaluation suites
# ---------------------------------------------------------------------------

SUITES = {
    "bsbm": (
        gen_bsbm,
        [
            ("bi_q1_factorized_tree", """
                PREFIX bsbm: <http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01/vocabulary/>
                PREFIX rev: <http://purl.org/stuff/rev#>
                SELECT ?productType (COUNT(?review) AS ?reviewCount) WHERE {
                    ?productType a bsbm:ProductType .
                    ?product a ?productType .
                    ?product bsbm:producer ?producer .
                    ?producer bsbm:country <http://downlode.org/rdf/iso-3166/countries#US> .
                    ?review bsbm:reviewFor ?product .
                    ?review rev:reviewer ?reviewer .
                    ?reviewer bsbm:country <http://downlode.org/rdf/iso-3166/countries#US> .
                } GROUP BY ?productType ORDER BY DESC(?reviewCount) ?productType LIMIT 10
            """),
            ("bi_q3_shared_ranges", """
                PREFIX bsbm: <http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01/vocabulary/>
                PREFIX dc: <http://purl.org/dc/elements/1.1/>
                PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
                SELECT ?product (xsd:float(?monthCount)/?monthBeforeCount AS ?ratio) WHERE {
                    { SELECT ?product (COUNT(?review) AS ?monthCount) WHERE {
                        ?review bsbm:reviewFor ?product .
                        ?review dc:date ?date .
                        FILTER(?date >= "2026-04-01T00:00:00"^^xsd:dateTime && ?date < "2026-06-01T00:00:00"^^xsd:dateTime)
                    } GROUP BY ?product }
                    { SELECT ?product (COUNT(?review) AS ?monthBeforeCount) WHERE {
                        ?review bsbm:reviewFor ?product .
                        ?review dc:date ?date .
                        FILTER(?date >= "2026-02-01T00:00:00"^^xsd:dateTime && ?date < "2026-04-01T00:00:00"^^xsd:dateTime)
                    } GROUP BY ?product HAVING (COUNT(?review) > 0) }
                } ORDER BY DESC(xsd:float(?monthCount)/?monthBeforeCount) ?product LIMIT 10
            """),
            ("bi_q4_expr_not_exists", """
                PREFIX bsbm: <http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01/vocabulary/>
                PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
                SELECT ?feature (AVG(xsd:float(xsd:string(?price))) AS ?avgPrice) WHERE {
                    { SELECT DISTINCT ?feature WHERE {
                        ?p a <http://bsbm.org/ProductType0> .
                        ?p bsbm:productFeature ?feature .
                    } }
                    ?product a <http://bsbm.org/ProductType0> .
                    ?offer bsbm:product ?product .
                    ?offer bsbm:price ?price .
                    FILTER NOT EXISTS { ?product bsbm:productFeature ?feature }
                } GROUP BY ?feature ORDER BY DESC(?avgPrice) ?feature LIMIT 10
            """),
        ],
    ),
    "lubm": (
        gen_lubm,
        [
            ("lubm_q9_triangle_wcoj", """
                PREFIX ub: <http://swat.cse.lehigh.edu/onto/univ-bench.owl#>
                SELECT ?x ?y ?z WHERE {
                    ?x a ub:UndergraduateStudent .
                    ?y a ub:Faculty .
                    ?z a ub:Course .
                    ?x ub:advisor ?y .
                    ?y ub:teacherOf ?z .
                    ?x ub:takesCourse ?z .
                }
            """),
            ("lubm_q14_large_scan", """
                PREFIX ub: <http://swat.cse.lehigh.edu/onto/univ-bench.owl#>
                SELECT ?x WHERE {
                    ?x a ub:UndergraduateStudent .
                }
            """),
            ("lubm_agg_dept_score", """
                PREFIX ub: <http://swat.cse.lehigh.edu/onto/univ-bench.owl#>
                SELECT ?dept (COUNT(?s) AS ?n) (AVG(?score) AS ?avg) WHERE {
                    ?s ub:memberOf ?dept .
                    ?s ub:score ?score .
                } GROUP BY ?dept ORDER BY DESC(?n) ?dept LIMIT 10
            """),
        ],
    ),
    "watdiv": (
        gen_watdiv,
        [
            ("watdiv_c3_star_center", """
                PREFIX wsdbm: <http://db.uwaterloo.ca/~galuc/wsdbm/>
                PREFIX sorg: <http://schema.org/>
                SELECT ?v0 WHERE {
                    ?v0 wsdbm:likes ?v1 .
                    ?v0 wsdbm:subscribes ?v2 .
                    ?v0 wsdbm:friendOf ?v3 .
                    ?v0 wsdbm:gender ?v4 .
                    ?v0 sorg:location ?v5 .
                    ?v0 sorg:nationality ?v6 .
                }
            """),
        ],
    ),
}




def variants():
    # Previously unseen constants exercise reuse across requests without caching answers.
    tree, ranges, anti = [q for _, q in SUITES["bsbm"][1]]
    return [
        ("tree_CA", tree.replace("#US", "#CA")),
        ("range_overlap", ranges.replace("2026-02-", "2026-03-")
                                .replace("2026-04-01T00:00:00", "2026-05-01T00:00:00", 1)
                                .replace("2026-04-", "2026-07-")),
        ("anti_type31", anti.replace("ProductType0", "ProductType31")),
    ]


def rankings():
    """Stress ties, offsets and the high-cardinality fallback on the same groups."""
    name, q = SUITES["bsbm"][1][1]
    return [
        (name, q),
        variants()[1],
        ("reversed", q.replace("DESC(", "ASC(").replace("LIMIT 10", "OFFSET 50 LIMIT 20")),
        ("single", q.replace(" ?product LIMIT 10", " LIMIT 11")),
        ("product_first", q.split("ORDER BY")[0] + "ORDER BY ?product LIMIT 10"),
    ]


def grouped_order():
    """Deterministic ordering over arithmetic, ties, expression errors and HAVING."""
    cases = rankings()
    q = cases[0][1]
    ratio = "xsd:float(?monthCount)/?monthBeforeCount"
    return cases + [
        ("sum", q.replace(ratio, "(?monthCount + ?monthBeforeCount)")),
        ("decimal", q.replace(ratio, "(?monthCount / ?monthBeforeCount)")),
        ("error", q.replace(ratio, "(?monthCount / (?monthCount - ?monthCount))")),
        ("product", q.replace(ratio, "(?monthBeforeCount * ?monthCount)")),
        ("decimal_offset", q.replace(ratio, "(12.8 - ?monthCount)")),
        ("having", q.replace(" > 0)", " > 2)")),
    ]


def grouped_slices():
    """Compare group-key ordering, a named score and count-only filters."""
    cases = grouped_order()
    q = cases[0][1]
    inner = q.split("ORDER BY")[0]
    alias = "ORDER BY DESC(?ratio) ?product LIMIT 10"
    return cases + [
        ("named_score", inner + alias),
        ("key_offset", inner + "ORDER BY ?product OFFSET 33 LIMIT 27"),
        ("key_desc", inner + "ORDER BY DESC(?product) LIMIT 10"),
        ("key_error", inner.replace("?monthBeforeCount AS", "(?monthBeforeCount - ?monthBeforeCount) AS")
                      + "ORDER BY ?product LIMIT 10"),
        ("count_window", inner.replace(" > 0)", " > 1 && COUNT(?review) < 6)") + alias),
        ("count_error", inner.replace(" > 0)", " / 0 > 1)") + alias),
        ("key_having_control", inner.replace(" > 0)", " > 2 && BOUND(?product))") + alias),
    ]


def grouped_filters():
    """Read the group key on one or both sides, including EBV errors."""
    prefix = rankings()[0][1].split("ORDER BY")[0]
    prefix = prefix.replace("GROUP BY ?product }", "GROUP BY ?product HAVING (COUNT(?review) > 0) }", 1)
    cut = " > 0)"
    one = ' > 0 && STRENDS(STR(?product), "1"))'
    other = ' > 0 && !STRENDS(STR(?product), "1"))'
    fail = ' > 0 && IF(STRENDS(STR(?product), "1"), 1 / 0, true))'
    assert prefix.count(cut) == 2
    alias = "ORDER BY DESC(?ratio) ?product LIMIT 10"
    return [
        ("both_suffix", prefix.replace(cut, one) + alias),
        ("one_suffix", prefix.replace(cut, one, 1) + alias),
        ("complement", prefix.replace(cut, other, 1) + alias),
        ("empty", prefix.replace(cut, one, 1).replace(cut, other) + alias),
        ("error", prefix.replace(cut, fail) + alias),
        ("descending", prefix.replace(cut, one) + "ORDER BY DESC(?product) LIMIT 10"),
        ("secondary", prefix.replace(cut, other) + "ORDER BY DESC(?ratio) DESC(?product) OFFSET 8 LIMIT 20"),
        ("bound", prefix.replace(cut, " > 2 && BOUND(?product))") + alias),
    ]


if __name__ == "__main__":
    import sys

    root = Path(sys.argv[1])
    root.mkdir(parents=True, exist_ok=True)
    for name, (generate, _) in SUITES.items():
        generate(root / (name + ".nt"))
