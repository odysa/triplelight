"""Direct bag evaluation of the fixed synthetic packet. No engine dependencies."""

from collections import Counter, defaultdict
import re

from packet import LABELS, NS, triples

# A relation maps (start,end) to an integer count. Keep finite occurrences
# separate from reachability, which contributes one per reachable pair.
LINKS = defaultdict(Counter)
for s, p, o in triples():
    LINKS[p][s, o] = 1
for s, text, lang in LABELS:
    LINKS["label"][s, (text, lang)] = 1
NODES = {x for rel in LINKS.values() for pair in rel for x in pair}


def compose(left, right):
    result = Counter()
    for (a, b), n in left.items():
        for (c, d), m in right.items():
            if b == c:
                result[a, d] += n * m
    return result


def closure(rel, domain, zero):
    graph = defaultdict(set)
    for a, b in rel:
        graph[a].add(b)
    result = Counter()
    for start in domain:
        # A positive cycle can return to its start. Seed + with one hop.
        seen = {start} if zero else set()
        todo = list(graph[start])
        while todo:
            end = todo.pop()
            if end not in seen:
                seen.add(end)
                todo.extend(graph[end])
        for end in seen:
            result[start, end] = 1
    return result


def path(expr, domain):
    """Tiny parser for the packet's link, inverse, repetition, sequence and union syntax."""
    tokens = re.findall(r":[A-Za-z]+|[()^*+/|]", expr)
    if "".join(tokens) != expr:
        raise ValueError(expr)
    pos = 0

    def take(symbol):
        nonlocal pos
        if pos < len(tokens) and tokens[pos] == symbol:
            pos += 1
            return True
        return False

    def step():
        nonlocal pos
        inverse = take("^")
        if take("("):
            rel = alternate()
            if not take(")"):
                raise ValueError(expr)
        else:
            if pos == len(tokens) or not tokens[pos].startswith(":"):
                raise ValueError(expr)
            rel = LINKS.get(tokens[pos][1:], Counter())
            pos += 1
        if take("*"):
            rel = closure(rel, domain, True)
        elif take("+"):
            rel = closure(rel, domain, False)
        if inverse:
            rel = Counter({(b, a): n for (a, b), n in rel.items()})
        return rel

    def sequence():
        rel = step()
        while take("/"):
            rel = compose(rel, step())
        return rel

    def alternate():
        rel = sequence()
        while take("|"):
            rel = rel + sequence()
        return rel

    result = alternate()
    if pos != len(tokens):
        raise ValueError(expr)
    return result


def join(rows, pattern, optional=False):
    subject, expr, obj = pattern.split()
    endpoints = (subject, obj)
    domain = NODES | {v[1:] for v in endpoints if v.startswith(":")}
    rel = path(expr, domain)
    out = []
    for row in rows:
        start = len(out)
        for pair, n in rel.items():
            bound = row.copy()
            for key, value in zip(endpoints, pair):
                known = key[1:] if key.startswith(":") else bound.setdefault(key[1:], value)
                if value != known:
                    break
            else:
                out.extend([bound] * n)
        if optional and len(out) == start:
            out.append(row)
    return out


def term(value):
    if isinstance(value, tuple):
        text, lang = value
        return {"type": "literal", "value": text, "xml:lang": lang}
    if isinstance(value, int):
        return {
            "type": "literal",
            "value": str(value),
            "datatype": "http://www.w3.org/2001/XMLSchema#integer",
        }
    return {"type": "uri", "value": NS + value}


def expected(case):
    """This accepts only the forms emitted by packet.cases, never arbitrary SPARQL."""
    select, body = case["query"].split(" WHERE { ")
    body, tail = body.rsplit(" }", 1)
    mandatory, _, optional = body.partition(" OPTIONAL { ")
    rows = [{}]
    for pattern in mandatory.rstrip(" .").split(" . "):
        rows = join(rows, pattern)
    if optional:
        rows = join(rows, optional.removesuffix(" }"), optional=True)
    if "COUNT(*)" in select:
        rows = [{"n": len(rows)}]
    if tail:
        keys, _, window = tail.removeprefix(" ORDER BY ").partition(" LIMIT ")
        for key in reversed(keys.split()):
            name = key.split("?")[1].rstrip(")")
            rows.sort(key=lambda row: row[name], reverse=key.startswith("DESC"))
        if window:
            limit, offset = map(int, window.split(" OFFSET "))
            rows = rows[offset : offset + limit]
    cols = case["cols"]
    projected = [tuple(r.get(c) for c in cols) for r in rows]
    if "SELECT DISTINCT" in select:
        projected = dict.fromkeys(projected)
    return {
        "head": {"vars": cols},
        "results": {
            "bindings": [{c: term(x) for c, x in zip(cols, row) if x is not None} for row in projected]
        },
    }
