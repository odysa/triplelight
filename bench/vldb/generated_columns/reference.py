"""Independent RDF-set and SPARQL bag oracle for the two registered generators."""
from dataclasses import asdict, dataclass
import hashlib
import json
import re
import sqlite3
from contextlib import closing

TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
UB = "http://swat.cse.lehigh.edu/onto/univ-bench.owl#"
WS = "http://db.uwaterloo.ca/~galuc/wsdbm/"
SCHEMA = "http://schema.org/"
XSD_INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


@dataclass(frozen=True)
class Phase:
    name: str
    group: str
    link: str
    selector: str
    detail: str
    inbound: bool = False

    def query(self, label, weighted):
        triples = [f"?s <{self.group}> ?k", f"?s <{self.link}> ?t",
                   f"?t <{self.selector}> <{label}>"]
        if weighted:
            src, dst = ("?w", "?t") if self.inbound else ("?t", "?w")
            triples.append(f"{src} <{self.detail}> {dst}")
        return ("SELECT ?k (COUNT(*) AS ?n) WHERE { "
                + " . ".join(triples) + " . } GROUP BY ?k")


PHASES = {
    "lubm": (
        Phase("enrollment", UB + "memberOf", UB + "takesCourse", TYPE, UB + "takesCourse", True),
        Phase("advising", UB + "memberOf", UB + "advisor", TYPE, UB + "teacherOf"),
    ),
    "watdiv": (
        Phase("likes", SCHEMA + "nationality", WS + "likes", TYPE, WS + "hasGenre"),
        Phase("offers", SCHEMA + "eligibleRegion", "http://purl.org/goodrelations/includes",
              WS + "hasGenre", "http://ogp.me/ns#tag"),
    ),
}

# These specific generators use simple absolute ASCII IRIs for every selected
# edge. Fail on escapes and on any selected row outside this narrow grammar.
IRI = rb"<([A-Za-z][A-Za-z0-9+.-]*:[A-Za-z0-9_./:~#-]+)>"
TERM = re.compile(IRI)
OBJECT = re.compile(IRI + rb"[ \t]*\.[ \t\r\n]*")


def load(db, path, phases):
    wanted = sorted({p for f in phases for p in (f.group, f.link, f.selector, f.detail)})
    predicates = {iri: i for i, iri in enumerate(wanted)}
    tokens = {f"<{iri}>".encode(): i for iri, i in predicates.items()}
    ids, physical, digest = {}, [0] * len(wanted), hashlib.sha256()

    def rows(src):
        for line_no, line in enumerate(src, 1):
            digest.update(line)
            parts = line.split(None, 2)
            if not parts or parts[0].startswith(b"#"):
                continue
            if len(parts) != 3 or not TERM.fullmatch(parts[1]):
                raise ValueError(f"unsupported statement or predicate at line {line_no}")
            p = tokens.get(parts[1])
            if p is None:
                continue  # unrelated objects may be literals with spaces
            s, o = TERM.fullmatch(parts[0]), OBJECT.fullmatch(parts[2])
            if s is None or o is None:
                raise ValueError(f"expected plain IRI subject and object at line {line_no}")
            physical[p] += 1
            yield p, ids.setdefault(s[1], len(ids)), ids.setdefault(o[1], len(ids))

    db.execute("CREATE TABLE edge(p INTEGER,s INTEGER,o INTEGER,PRIMARY KEY(p,s,o)) WITHOUT ROWID")
    with path.open("rb", buffering=1 << 20) as src:
        db.executemany("INSERT OR IGNORE INTO edge VALUES(?,?,?)", rows(src))
    db.execute("CREATE INDEX reverse_edge ON edge(p,o,s)")
    stats = {}
    for iri, p in predicates.items():
        if not physical[p]:
            raise ValueError(f"missing required predicate <{iri}> in {path}")
        n, edges, multi, largest = db.execute("""
            SELECT COUNT(*), SUM(d), SUM(d > 1), MAX(d)
            FROM (SELECT COUNT(*) d FROM edge WHERE p=? GROUP BY s)""", (p,)).fetchone()
        objects, = db.execute("SELECT COUNT(DISTINCT o) FROM edge WHERE p=?", (p,)).fetchone()
        stats[iri] = dict(physical=physical[p], edges=edges, subjects=n, objects=objects,
                          multivalued_subjects=multi, max_degree=largest)
    # Dict insertion order equals the integer ID order. Drop the reverse
    # dictionary before running the SQL joins.
    return predicates, list(ids), stats, digest.hexdigest()


def rank_order(count, levels, selective_first):
    """Evenly spaced support ranks, alternating the two ends of that list."""
    n = min(levels, count)
    ranks = [i * (count - 1) // max(n - 1, 1) for i in range(n)]
    while ranks:
        yield ranks.pop(-1 if selective_first else 0)
        selective_first = not selective_first


def binding(iri, n):
    return dict(k=dict(type="uri", value=iri), n=dict(type="literal", value=str(n),
                                                       datatype=XSD_INTEGER))


def phase(db, spec, predicates, names, stats, levels, selective_first, canonical):
    group, link, selector, detail = [predicates[p] for p in
                                     (spec.group, spec.link, spec.selector, spec.detail)]
    # Materialize every match of the first two patterns. Dropping the subject
    # must preserve duplicates, even when rows have the same key and target.
    db.execute("DROP TABLE IF EXISTS pairs")
    db.execute("""
        CREATE TABLE pairs AS
        SELECT k.o AS k, v.o AS t, v.s AS s FROM edge AS k
        JOIN edge AS v ON v.s=k.s WHERE k.p=? AND v.p=?""", (group, link))
    db.execute("CREATE INDEX targets ON pairs(t,k)")
    n, joined = db.execute("SELECT COUNT(DISTINCT s),COUNT(*) FROM pairs").fetchone()
    db.execute("DROP TABLE IF EXISTS degrees")
    db.execute("CREATE TABLE degrees(t INTEGER PRIMARY KEY, degree INTEGER)")
    endpoint = "o" if spec.inbound else "s"
    db.execute(f"""INSERT INTO degrees SELECT {endpoint}, COUNT(*) FROM edge
                   WHERE p=? GROUP BY {endpoint}""", (detail,))
    supports = list(db.execute("""
        SELECT l.o, COUNT(*) FROM edge AS l JOIN pairs ON l.s=pairs.t
        WHERE l.p=? GROUP BY l.o""", (selector,)))
    if not supports:
        raise ValueError(f"no matching labels for {spec.name}")
    supports.sort(key=lambda x: (-x[1], names[x[0]]))
    summary = dict(**asdict(spec), paired_subjects=n, paired_rows=joined,
                   group_only=stats[spec.group]["subjects"] - n,
                   link_only=stats[spec.link]["subjects"] - n, labels=len(supports))
    first, second = [], []
    for rank in rank_order(len(supports), levels, selective_first):
        label_id, support = supports[rank]
        label = names[label_id].decode("ascii")
        # The extra pattern has a fresh witness variable. Its multiplicity
        # equals its RDF-set degree. Missing witnesses eliminate that binding.
        counts = list(db.execute("""
            SELECT a.k, COUNT(*), SUM(COALESCE(d.degree,0)) FROM pairs AS a
            JOIN edge AS l ON l.s=a.t LEFT JOIN degrees AS d ON d.t=a.t
            WHERE l.p=? AND l.o=? GROUP BY a.k""", (selector, label_id)))
        # Alternate the initial shape, then revisit each label with
        # the other shape. No repeated query texts.
        weighted_first = bool(len(first) % 2)
        for batch, weighted in ((first, weighted_first), (second, not weighted_first)):
            column = 2 if weighted else 1
            rows = [binding(names[r[0]].decode("ascii"), r[column]) for r in counts if r[column]]
            result = dict(head={"vars": ["k", "n"]}, results={"bindings": rows})
            batch.append(dict(phase=spec.name, label=label, rank=rank + 1,
                              weighted=weighted, support=support, selectivity=support / joined,
                              bindings=sum(r[column] for r in counts), query=spec.query(label, weighted),
                              expected=canonical(json.dumps(result), ordered=False)))
    return summary, [dict(q, step=i) for i, q in enumerate(first + second, 1)]


def oracle(dataset, path, scratch, canonical, levels=4, selective_first=False):
    phases = PHASES[dataset]
    with closing(sqlite3.connect(scratch)) as db:
        db.execute("PRAGMA temp_store=FILE")
        db.execute("PRAGMA cache_size=-65536")
        predicates, names, stats, digest = load(db, path, phases)
        summaries, queries = {}, []
        for spec in phases:
            info, steps = phase(db, spec, predicates, names, stats, levels, selective_first, canonical)
            summaries[spec.name] = info
            queries.extend(steps)
    return dict(input_sha256=digest, domains=stats, phases=summaries, queries=queries)
