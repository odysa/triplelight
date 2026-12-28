"""Fixed RDF graph and synthetic SPARQL path cases."""

NS = "http://example.org/network/"
# Each space-separated line is one subject, one predicate and one or more
# objects. Every parent edge additionally creates its reverse child edge.
DATA = """
TicketA subject Both
TicketB subject Both Direct
TicketC subject Direct
TicketD subject TailOnly
TicketE subject Multi
TicketF subject Goal
TicketG subject Trap
TicketH subject Cycle
TicketI subject Jump
TicketJ subject Back
TicketK subject Two
TicketL subject Out
TicketB status Open Pending
TicketD status Open
TicketG status Pending
Direct move Goal
Both move TailOnly
TailOnly connect Goal
Multi move TailOnly Direct Mid
Mid connect Goal Direct
Two move Inter
Inter connect Turning
Turning move Mid
Jump jump Mid
BackVia move Back
BackVia connect Goal
Trap move Pit
Pit connect Trap
Cycle move Around
Around connect Cycle
Goal move Out
WorkA author Alice Bob
WorkB author Alice
WorkC author Bob Carol
WorkD author Diane
WorkE author Eric
Alice kind Author Artist Root WorkA
Bob kind Author Artist
Carol kind Root
Diane kind Closed
Eric kind ReachA
Alice rareKind Artist
Author parent Scholar Artist
Scholar parent Root
Artist parent Root
WorkA parent Root
ReachA parent ReachB
ReachB parent ReachA Root
Closed parent Dead
Dead parent Closed
Artist broader Root
Alice region City
Bob region Zone
Diane region Closed
City region Zone
TeamA member Alice Bob
TeamB member Carol Diane
TeamC member Alice
TeamE member Bob
TeamA lead Alice
TeamC lead Bob
TeamA project Amber Blue
TeamB project Blue
TeamC project Coral
TeamE project Blue Amber
TeamA rank Bronze Silver
TeamB rank Silver
TeamC rank Gold
TeamE rank Gold Bronze
TeamA office State Alpha Beta
TeamB office Gamma
TeamC office State
TeamD office State
TeamE office Alpha
Alpha part State District
Beta part State
District part State
Gamma part Gamma
State part State
State hub TeamA TeamE
TeamA affiliation Campus
TeamB affiliation Campus
TeamE affiliation TeamA
"""


def triples():
    for line in DATA.strip().splitlines():
        s, p, *objects = line.split()
        for o in objects:
            yield s, p, o
            if p == "parent":
                yield o, "child", s


# Object pairs give a lexical form and a language tag. Other objects are local IRIs.
LABELS = [
    ("Alice", "Alma", "en"),
    ("Alice", "Alicia", "es"),
    ("Diane", "Dana", "en"),
    ("TeamC", "Main", "en"),
]


def graph():
    def iri(n):
        return "<" + NS + n + ">"

    lines = [" ".join(map(iri, row)) + " ." for row in triples()]
    for s, value, lang in LABELS:
        lines.append(f'{iri(s)} {iri("label")} "{value}"@{lang} .')
    if len(lines) != len(set(lines)):
        raise ValueError("duplicate RDF statement")
    return "\n".join(lines) + "\n"


def cases():
    qs = {}

    def add(name, cols, body, order="", distinct=False):
        if name in qs:
            raise ValueError(f"duplicate case {name}")
        head = " ".join("?" + c for c in cols.split()) if cols else "(COUNT(*) AS ?n)"
        query = (
            f"PREFIX : <{NS}> SELECT " + ("DISTINCT " if distinct else "") + head + " WHERE { " + body + " }"
        )
        if order:
            query += " ORDER BY " + order
        qs[name] = dict(
            query=query, cols=cols.split() or ["n"], ordered=bool(order), target=name.split(".")[0]
        )

    # Repeated guarded blocks. A connect-only prefix cannot satisfy a move.
    c = "?ticket :subject ?seed . "
    route = "?seed (:move/:connect*)+ :Goal ."
    add("chain.bag", "seed", c + route)
    add("chain.sequence", "ticket seed", c + route, "STR(?seed) STR(?ticket)")
    add("chain.slice", "ticket seed", c + route, "DESC(STR(?seed)) STR(?ticket) LIMIT 4 OFFSET 1")
    add("chain.star", "ticket seed", c + "?seed (:move/:connect*)* :Goal .")
    add("chain.cycle", "seed", c + "?seed (:move/:connect*)+ :Cycle .")
    add("chain.reverse", "ticket seed", c + ":Goal ((^:connect)*/^:move)+ ?seed .")
    add("chain.reverse-tail", "seed", c + "?seed (:move/(^:connect)*)+ :Goal .")
    add("chain.alternatives", "seed", c + "?seed ((:move|:jump|^:move)/(:connect|:connect)*)+ :Goal .")
    add("chain.repeated-head", "seed", c + "?seed ((:move|:move)/:connect*)+ :Goal .")
    add("chain.missing-head", "seed", c + "?seed (:absent/:connect*)* :Goal .")
    add("chain.missing-tail", "seed", c + "?seed (:move/:absent*)+ :Goal .")
    add("chain.missing-target", "seed", c + "?seed (:move/:connect*)+ :Absent .")
    add("chain.optional", "ticket seed flag", c + route + " OPTIONAL { ?ticket :status ?flag }")
    add("chain.join", "ticket seed flag", c + "?ticket :status ?flag . " + route)
    add("chain.count", "", c + route)
    add("control.chain-tail-plus", "seed", c + "?seed (:move/:connect+)+ :Goal .")
    add("control.chain-leading-tail", "seed", c + "?seed (:connect*/:move)+ :Goal .")
    add("control.chain-both-free", "seed goal", c + "?seed (:move/:connect*)+ ?goal .")
    # Multiple works can share a person. Keep each join witness.
    g = "?work :author ?person . ?person :kind ?kind . "
    anc = "?kind :parent+ :Root ."
    add("group.bag", "work", g + anc)
    add("group.sequence", "work person kind", g + anc, "STR(?work) STR(?person) STR(?kind)")
    add(
        "group.slice",
        "work person kind",
        g + anc,
        "STR(?person) DESC(STR(?work)) STR(?kind) LIMIT 5 OFFSET 2",
    )
    add("group.reordered", "work person kind", "?person :kind ?kind . ?work :author ?person . " + anc)
    add("group.inverse", "work kind", g + ":Root ^(:parent+) ?kind .")
    add("group.subject", "work kind", g + ":Root :child+ ?kind .")
    add("group.star", "work kind", g + "?kind :parent* :Root .")
    add("group.cycle", "work kind", g + "?kind :parent+ :ReachA .")
    add("group.dead", "work kind", g + "?kind :parent+ :Dead .")
    add("group.alternative", "work kind", g + "?kind (:parent|:broader)+ :Root .")
    add("group.missing", "work kind", g + "?kind :absent* :Root .")
    add("group.optional", "work person label", g + anc + " OPTIONAL { ?person :label ?label }")
    add("group.distinct", "work", g + anc, distinct=True)
    add("group.count", "", g + anc)
    add(
        "control.group-cycle",
        "work person",
        "?work :author ?person . ?person :kind ?work . ?work :parent+ :Root .",
    )
    add("control.group-middle", "work kind", g + "?person :region* :Zone .")
    add("control.group-other-first", "work kind", g.replace(":kind", ":rareKind") + anc)
    add("control.group-two-paths", "work kind", g + anc + " ?person :region* :Zone .")
    # Witnesses of finite alternatives multiply each independent spoke tuple.
    m = "?team :member ?person . "
    power = "?team (:office|:office/:part) :State ."
    p = m + "?team :project ?project . "
    t = p + "?team :rank ?rank . "
    add("power.bag", "team", m + power)
    add("power.pairs", "team person", m + power, "STR(?team) STR(?person)")
    add("power.count", "", m + power)
    add("power.distinct", "team person", m + power, distinct=True)
    add("power.overlap", "team person", m + "?team (:office|:office/:part|:office/:part/:part) :State .")
    add("power.repeated", "team person", m + "?team (:office|:office) :State .")
    add("power.nested", "team", m + "?team (:office|:office/(:part|:part)) :State .")
    add("power.inverse", "team person", m + ":State (^:office|^:part/^:office) ?team .")
    add("power.mixed", "team person", m + "?team (:office|^:hub) :State .")
    add("power.missing", "team", m + "?team (:absent|:office/:part) :State .")
    add("power.disjoint", "team person", m + "?team (:office|:lead) :State .")
    add("power.spokes", "team project person", p + power)
    add(
        "power.three",
        "team person project rank",
        t + power,
        "STR(?rank) STR(?project) STR(?team) STR(?person) LIMIT 9 OFFSET 5",
    )
    add("power.same-predicate", "team person peer", m + "?team :member ?peer . " + power)
    add("power.shared-path-edge", "team site", "?team :office ?site . " + power)
    add("power.leaf", "team person", m + "?person :region* :Zone . " + power)
    add("power.center", "team project", p + "?team :affiliation+ :Campus . " + power)
    add("power.optional", "team person label", m + power + " OPTIONAL { ?team :label ?label }")
    add("control.power-leaf-alias", "team person", m + "?team :lead ?person . " + power)
    add("control.power-nonfinite", "team", m + "?team (:office|:office/:part*) :State .")
    add("control.power-wide", "team", m + "?team (" + "|".join([":office"] * 17) + ") :State .")
    return qs
