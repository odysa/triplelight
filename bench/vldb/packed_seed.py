"""Multi-column joins on the packed_tail arithmetic graph, with independent typed bag oracles."""

import hashlib
from itertools import islice
import json


def suite(n, ns, node):
    queries, expected = {}, {}

    def pairs(ids, hidden, first):
        # IDs have fixed-width decimal names, and "first" sorts before "second".
        # Streaming in this order also produces the unordered canonical digest.
        for i in ids:
            leaves = ["first", "second"] if i % 4 == 0 else ["first"]
            for y in (leaves[:1] if first else leaves):
                for _ in range(len(leaves) if hidden else 1):
                    yield [{"type": "uri", "value": node(i)}, {"type": "uri", "value": ns + y}]

    def add(name, restrictions, ids, *, hidden=False, sliced=False, filtered=False):
        conditions = [":origin :reverse ?x" if p == "reverse" else f"?x :{p} :yes"
                      for p in restrictions.split()]
        conditions.append("?x :leaf ?y")
        if hidden:
            conditions.append("?x :leaf ?z")
        body = " . ".join(conditions)
        if filtered:
            body += " FILTER (!sameTerm(?y, :second))"
        query = f"PREFIX : <{ns}>\nSELECT ?x ?y WHERE {{ {body} }}"
        rows = pairs(ids, hidden, filtered)
        if sliced:
            query += " ORDER BY ?x ?y LIMIT 37 OFFSET 11"
            rows = islice(rows, 11, 48)
        queries[name] = query + "\n"
        digest = hashlib.sha256(json.dumps(["x", "y"]).encode())
        length = 0
        for row in rows:
            digest.update(b"\n" + json.dumps(row, sort_keys=True, separators=(",", ":")).encode())
            length += 1
        expected[name] = [length, digest.hexdigest()]

    add("seed-dense", "even third", range(0, n, 6))
    add("seed-sparse", "sparse rarer", range(0, n, 47 * 53))
    add("seed-mixed", "sparse even", range(0, n, 47 * 2))
    add("seed-reverse", "reverse third", range(0, n, 15))
    add("seed-repeated", "sparse sparse", range(0, n, 47))
    add("seed-disjoint", "odd even", ())
    add("seed-hidden", "sparse rarer", range(0, n, 47 * 53), hidden=True)
    add("seed-slice", "even third", range(0, n, 6), sliced=True)
    add("seed-tiny", "tiny even", range(0, min(n, 37), 2))
    add("seed-filter", "sparse rarer", range(0, n, 47 * 53), filtered=True)
    return list(queries.items()), expected
