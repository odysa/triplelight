"""Closed-form seed expansion on one center with two three-value leaves and five witnesses."""
from dataclasses import dataclass
from decimal import Decimal

XSD = "http://www.w3.org/2001/XMLSchema#"
MAX = (1 << 63) - 1
VALUES = {"i": ("+1", "-1", str(MAX)), "d": ("-1.0E18", "1.0E18", "5.0E0")}
KINDS = {"i": "integer", "d": "double"}
WITNESSES = tuple(f"w{n}" for n in range(5))
LIMIT = 7


def literal(value, kind="integer"):
    return dict(type="literal", datatype=XSD + kind, value=str(value))


def iri(name):
    return dict(type="uri", value="urn:" + name)


def typed(value, family):
    return f'"{value}"^^<{XSD}{KINDS[family]}>'


def graph():
    facts = [f"<urn:s> <urn:{k}> {typed(v, k)} ." for k, seq in VALUES.items() for v in seq]
    facts.extend(f"<urn:s> <urn:w> <urn:{w}> ." for w in WITNESSES)
    return ("\n".join(facts) + "\n").encode()


@dataclass(frozen=True)
class Probe:
    kind: str
    query: bytes
    columns: list
    rows: list


@dataclass(frozen=True)
class Expansion:
    tag: int | None = None
    target: bool = False
    first_only: bool = False


def scenarios(target):
    free = Expansion()
    yield "one", "VALUES ?k { <urn:s> }", [free]
    yield "twice", "VALUES ?k { <urn:s> <urn:s> }", [free] * 2
    yield "wildcards", "VALUES ?k { UNDEF UNDEF UNDEF }", [free] * 3
    yield "partial", "VALUES ?k { UNDEF <urn:s> }", [free] * 2
    # One subject, one existing non-subject, one literal, one absent IRI.
    yield "misses", "VALUES ?k { <urn:w0> 1 <urn:s> <urn:absent> }", [free]
    yield "tags", "VALUES ?z { 1 2 1 }", [Expansion(z) for z in (1, 2, 1)]
    yield "tagged", "VALUES (?k ?z) { (<urn:s> 2) (<urn:s> 1) }", [Expansion(2), Expansion(1)]
    yield "widths", "VALUES ?w { UNDEF <urn:w0> UNDEF }", [free, Expansion(first_only=True), free]
    # Integer 1 does not term-match lexical +1. The object in the hit case does.
    yield "absent", "VALUES ?v { 1 UNDEF }", [free]
    yield "hit", f"VALUES ?v {{ {target} UNDEF }}", [Expansion(target=True), free]
    yield "middle", f"VALUES ?v {{ UNDEF {target} UNDEF }}", [free, Expansion(target=True), free]
    yield "alias", "VALUES ?z { 2 1 2 }", [Expansion(z) for z in (2, 1, 2)]
    yield "irregular", "VALUES ?z { 1 2 }", [Expansion(1), Expansion(2)]
    yield "short", "VALUES ?z { 2 1 }", [Expansion(2), Expansion(1)]


def expand(family, name, seeds, target):
    rows = []
    for seed in seeds:
        for value in ([target] if seed.target else VALUES[family]):
            for witness in (WITNESSES[:1] if seed.first_only else WITNESSES):
                if name == "irregular" and witness == ("w0" if value == target else "w1"):
                    continue
                if name == "short" and value == target and witness == "w1":
                    continue
                row = dict(k=iri("s"), v=literal(value, KINDS[family]), w=iri(witness))
                if seed.tag is not None:
                    row["z"] = literal(seed.tag)
                if name == "alias":
                    row.update(x=row["v"], y=row["v"])
                rows.append(row)
    return rows


def probes():
    out = {}

    def add(name, kind, projection, body, columns, rows):
        if name in out:
            raise ValueError("duplicate probe")
        query = f"SELECT {projection} WHERE {{ {body} }}\n".encode()
        out[name] = Probe(kind, query, columns.split(), rows)

    for f, selected in (("i", "+1"), ("d", "5.0E0")):
        target = typed(selected, f)
        join = f"?k <urn:{f}> ?v . ?k <urn:w> ?w"
        for name, inputs, seeds in scenarios(target):
            key = f"{f}-{name}-"
            body = inputs + " " + join
            if name == "irregular":
                body += f" FILTER(IF(sameTerm(?v,{target}), ?w != <urn:w0>, ?w != <urn:w1>))"
            if name == "short":
                body += f" FILTER(!sameTerm(?v,{target}) || ?w != <urn:w1>)"
            if name == "alias":
                body += " BIND(?v AS ?x) BIND(?x AS ?y)"
            rows = expand(f, name, seeds, selected)
            fields = " ".join(rows[0])
            add(key + "bag", "bag", " ".join("?" + c for c in rows[0]), body, fields, rows)
            highlighted = [row for row in rows if row["v"]["value"] == selected]
            pairs = sum(row["w"] == iri("w0") for row in highlighted)
            selector = f"sameTerm(?v,{target})"
            check = (f"(COUNT(*) AS ?n) (SUM(IF({selector},1,0)) AS ?hits) "
                     f"(SUM(IF({selector} && ?w=<urn:w0>,1,0)) AS ?pairs)")
            n = literal(len(rows))
            add(key + "pairs", "pairs", check, body, "n hits pairs",
                [dict(n=n, hits=literal(len(highlighted)), pairs=literal(pairs))])

            arg = "?y" if name == "alias" else "?v"
            fold = f"(SUM({arg}) AS ?s) (SUM(DISTINCT {arg}) AS ?d) (COUNT(?w) AS ?n)"
            if name in {"widths", "hit", "middle", "irregular", "short"}:
                # Ineligible or ambiguous runs retain the baseline encounter contract.
                add(key + "fold", "baseline", fold, body, "s d n", [dict(n=n)])
            else:
                # Integer sum overflows, so ?s stays unbound. The DISTINCT sum fits.
                expected = dict(d=literal(MAX), n=n) if f == "i" else dict(
                    s=literal(25, "double"), d=literal(5, "double"), n=n)
                add(key + "fold", "encounter", fold, body, "s d n", [expected])
            if name == "alias":
                projection = "(SUM(?x) AS ?s) (SUM(DISTINCT ?y) AS ?d) (COUNT(?w) AS ?n)"
                add(key + "mixed", "baseline", projection, body, "s d n", [dict(n=n)])
            if name == "twice":
                for order in (True, False):
                    clause = " ORDER BY DESC(?v) STR(?w)" if order else ""
                    inner = f"{{ SELECT ?k ?v ?w WHERE {{ {body} }}{clause} LIMIT {LIMIT} }}"
                    kind = "ordered" if order else "unordered"
                    # Ties in the ordered slice are identical projected rows.
                    allowed = sorted(rows, key=lambda r: (-Decimal(r["v"]["value"]), r["w"]["value"]))
                    add(key + kind, kind, "?k ?v ?w", inner, fields, allowed[:LIMIT] if order else rows)
    return out
