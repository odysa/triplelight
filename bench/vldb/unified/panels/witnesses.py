"""Select positive logical operations using only the sorted graph."""

from contextlib import closing
from fractions import Fraction
from itertools import combinations, islice
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory


# Signed SQLite keys preserve the ordering of all opaque u64 values.
BIAS = 1 << 63
ROLES = (("forward", 0, "s", "p", "o"),
         ("reverse", 5, "o", "p", "s"),
         ("predicates", 1, "s", "o", "p"))


def ranks(n, limit):
    """Equally spaced zero-based ranks, including both endpoints when possible."""
    if n <= limit:
        return set(range(n))
    return {k * (n - 1) // (limit - 1) for k in range(limit)}


def sample(ordered, n, limit):
    chosen = ranks(n, limit)
    return [row for i, row in enumerate(ordered) if i in chosen]


def load(db, triples):
    db.executescript("""
        PRAGMA journal_mode = OFF;
        PRAGMA synchronous = OFF;
        PRAGMA cache_size = -32768;
        PRAGMA temp_store = FILE;
        CREATE TABLE edge(s INTEGER, p INTEGER, o INTEGER,
                          PRIMARY KEY(s,p,o)) WITHOUT ROWID;
    """)
    db.executemany("INSERT INTO edge VALUES(?,?,?)",
                   ((s - BIAS, p - BIAS, o - BIAS) for s, p, o in triples))
    db.executescript("""
        CREATE INDEX ops ON edge(o,p,s);
        CREATE INDEX sop ON edge(s,o,p);
        CREATE INDEX pso ON edge(p,s,o);
    """)
    return db.execute("SELECT COUNT(*) FROM edge").fetchone()[0]


def shared(db, x, y, z):
    """Take at most eight distinct posting keys for each of 64 shared witnesses."""
    # The column names are from the fixed ROLES table.
    groups = f"SELECT {z}, COUNT(*) AS degree FROM edge GROUP BY {z} HAVING degree>1"
    n = db.execute(f"SELECT COUNT(*) FROM ({groups})").fetchone()[0]
    witnesses = sample(db.execute(groups + f" ORDER BY degree,{z}"), n, 64)
    candidates = set()
    for value, degree in witnesses:
        rows = db.execute(f"SELECT {x},{y} FROM edge WHERE {z}=? ORDER BY {x},{y}", (value,))
        candidates.update(combinations(sample(rows, degree, 8), 2))
    return n, len(witnesses), sorted(candidates)


def pair_profiles(db, pairs, x, y, z):
    """Count intersection witnesses by probing the larger list for each smaller-list key."""
    keys = {k for pair in pairs for k in pair}
    lengths = {k: db.execute(f"SELECT COUNT(*) FROM edge WHERE {x}=? AND {y}=?", k).fetchone()[0]
               for k in keys}
    query = f"""SELECT COUNT(*) FROM edge a CROSS JOIN edge b
                WHERE a.{x}=? AND a.{y}=? AND b.{x}=? AND b.{y}=? AND b.{z}=a.{z}"""
    for pair in pairs:
        a, b = sorted(pair, key=lengths.get)
        count = db.execute(query, (*a, *b)).fetchone()[0]
        if not count:
            raise ValueError("lost shared witness")
        yield (count, lengths[a], lengths[b], *pair)


def choose_pairs(profiles):
    # Prefer high overlap and high skew within each shorter-list band.
    ordered = sorted(profiles)
    choices = []
    for lo, hi in ((1, 2), (2, 8), (8, 64), (64, 1 << 64)):
        eligible = [p for p in ordered if lo <= p[1] < hi]
        if eligible:
            choices.append(max(eligible, key=lambda p: (p[0], -p[2])))
            choices.append(max(eligible, key=lambda p: (Fraction(p[2], p[1]), p[0])))
    # Keep a pair touching the largest posting encountered and one with the largest minimum.
    if ordered:
        choices.extend([max(ordered, key=lambda p: p[2]), max(ordered, key=lambda p: p[1])])
    choices.extend(sample(ordered, len(ordered), 12))
    return list(dict.fromkeys(choices))[:12]


def intersections(db, role, order, x, y, z):
    total, sampled, pairs = shared(db, x, y, z)
    chosen = choose_pairs(pair_profiles(db, pairs, x, y, z))
    requests = []
    for count, lo, hi, left, right in chosen:
        keys = [[order, a + BIAS, b + BIAS] for a, b in (left, right)]
        requests.append((role, keys, dict(shorter=lo, longer=hi, matches=count)))
    return requests, dict(witnesses=total, sampled=sampled, candidates=len(pairs), chosen=len(chosen))


def triangles(db):
    """Enumerate subject and predicate triples, retaining *all* (x,y) witnesses."""
    db.execute("""
        CREATE TABLE shapes AS
        SELECT a.s AS s, a.p AS p, b.p AS q, c.p AS r, COUNT(*) AS hits,
               COUNT(DISTINCT c.o) AS endpoints,
               SUM(a.s<>a.o AND a.s<>c.o AND a.o<>c.o) AS proper
        FROM edge a CROSS JOIN edge c ON a.s=c.s
                    CROSS JOIN edge b INDEXED BY sop ON b.s=a.o AND b.o=c.o
        WHERE EXISTS (SELECT 1 FROM edge step WHERE step.s=a.o)
        GROUP BY a.s,a.p,b.p,c.p
    """)
    total, proper, repeated = db.execute("""
        SELECT COUNT(*), COUNT(*) FILTER (WHERE proper>0),
               COUNT(*) FILTER (WHERE proper>0 AND hits>endpoints)
        FROM shapes
    """).fetchone()
    candidates = db.execute("SELECT * FROM shapes WHERE proper>0 ORDER BY hits,s,p,q,r")
    chosen = sample(candidates, proper, 17)
    if repeated and not any(row[4] > row[5] for row in chosen):
        # Preserve both endpoint quantiles and replace the penultimate slot.
        chosen[-2] = db.execute("""
            SELECT * FROM shapes WHERE proper>0 AND hits>endpoints
            ORDER BY hits DESC,s DESC,p DESC,q DESC,r DESC LIMIT 1
        """).fetchone()
    requests = [("triangle", [s + BIAS, [p + BIAS, q + BIAS, r + BIAS]],
                 dict(matches=n, endpoints=m, proper=k)) for s, p, q, r, n, m, k in chosen]
    return requests, dict(positive=total, proper=proper, repeated=repeated, chosen=len(chosen))


def select(rows, scratch=None, limit=None):
    """Freeze a query list without consulting any implementation under test."""
    requests = []
    with TemporaryDirectory(dir=scratch) as directory:
        with closing(sqlite3.connect(Path(directory) / "work.db")) as db:
            count = load(db, islice(rows, limit))
            if not count:
                raise ValueError("empty discovery input")
            study = dict(discovery_rows=count, limit=limit)
            for role in ROLES:
                cases, study[role[0]] = intersections(db, *role)
                requests.extend(cases)
            cases, study["triangle"] = triangles(db)
            requests.extend(cases)
    return requests, study
