"""Typed SPARQL result equality for the pinned SP²Bench projection shapes."""
from collections import defaultdict
from hashlib import sha256
import json

from prepare import CHECK, require


XSD = "http://www.w3.org/2001/XMLSchema#"


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate_key")
    return obj


def cell(value):
    kind, text = value["type"], value["value"]
    require(isinstance(text, str), "invalid_text")
    if kind in ("uri", "bnode"):
        require(set(value) == {"type", "value"} and text, "invalid_term")
        return (kind, text) if kind == "uri" else (kind,)
    require(kind == "literal" and set(value) <= {"type", "value", "xml:lang", "datatype"}, "invalid_literal")
    if "xml:lang" in value:
        tag = value["xml:lang"]
        require("datatype" not in value and isinstance(tag, str) and tag, "invalid_lang")
        return ("lang", text, tag.lower())
    datatype = value.get("datatype", XSD + "string")
    require(isinstance(datatype, str) and datatype, "invalid_datatype")
    return ("literal", text, datatype)


def bag(names, rows):
    # Each binding contains zero or one distinct blank nodes on this workload.
    # A bijection exists iff the ground bags and the multiset of per-node
    # incidence bags coincide. The identifier itself is local to each response.
    ground, anonymous = [], defaultdict(list)
    for row in rows:
        require(isinstance(row, dict) and row.keys() <= set(names), "undeclared_variable")
        pattern = tuple(cell(row[n]) if n in row else () for n in names)
        blanks = {term["value"] for term in row.values() if term["type"] == "bnode"}
        require(len(blanks) <= 1, "unverified_multi_blank")
        if blanks:
            anonymous[blanks.pop()].append(pattern)
        else:
            ground.append(pattern)
    payload = names, sorted(ground), sorted(sorted(group) for group in anonymous.values())
    return dict(rows=len(rows), variables=names, blank_nodes=len(anonymous),
                sha256=sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest())


def key(row, name, datatype):
    term = cell(row[name])
    require(term[0] == "literal" and term[2] == XSD + datatype, "unsupported_order_key")
    return int(term[1]) if datatype == "integer" else term[1]


def signature(q, body):
    data = json.loads(body, object_pairs_hook=unique)
    head = data["head"]
    if q.startswith("q12"):
        require(isinstance(head, dict) and "results" not in data and type(data["boolean"]) is bool, "expected_ask")
        return dict(boolean=data["boolean"])
    names = sorted(head["vars"])
    rows = data["results"]["bindings"]
    require("boolean" not in data and isinstance(rows, list) and isinstance(head["vars"], list)
            and all(isinstance(n, str) and n for n in names) and len(set(names)) == len(names), "bad_select")
    answer = bag(names, rows)
    if q in ("q2", "q11", CHECK):
        if q != "q2":
            require(names == ["ee"], "unexpected_projection")
        order = ("yr", "integer") if q == "q2" else ("ee", "string")
        keys = [key(row, *order) for row in rows]
        answer["ordered"] = keys == sorted(keys)
        answer["tie_excess"] = len(keys) - len(set(keys))
        if q == CHECK:
            # The only projected variable is the sort key. Equal boundary
            # keys are indistinguishable, so cutting a tie is unambiguous.
            answer["boundary_ties"] = [i < len(keys) and keys[i - 1] == keys[i] for i in (50, 60)]
            answer["page"] = bag(names, rows[50:60])
    return answer


def checked(q, record, body):
    if record["status"] != "ok":
        return record
    try:
        answer = signature(q, body)
        for field in ("id_rows", "owned_rows"):
            if field in record and "rows" in answer:
                require(answer["rows"] == record[field], "length_mismatch")
        return dict(record, bytes=len(body), body_sha256=sha256(body).hexdigest(), answer=answer)
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        return dict(record, status="invalid_answer", reason=type(error).__name__,
                    bytes=len(body), body_sha256=sha256(body).hexdigest())
