"""Diagnostic rewrites of complete typed responses. No rewrite admits a timing sample."""

from collections import Counter, defaultdict
import json
import re

from protocol import FROZEN, PUBLISHED, XSD, canonical, registered
from yago_cases import LANG
from yago_oracle import Literal, signature


def decimal_signature(lexical, name="x"):
    return signature([name], [[Literal(lexical, XSD + "decimal")]])


def all_values():
    literals = [Literal(word, "", tag) for word, tag in LANG]
    return signature(["name", "v"], [(term, term) for term in literals])


def explain(body, label, expected, actual):
    if label == "literal-identity" and actual == all_values():
        return dict(kind="identity_for_all_values", terms=len(LANG))
    doc = json.loads(body)
    changes = Counter()
    for row in doc["results"]["bindings"]:
        for term in row.values():
            if "xml:lang" in term:
                tag = term["xml:lang"]
                if tag.lower() != tag:
                    changes["lowercase_language"] += 1
                    term["xml:lang"] = tag.lower()
            if term.get("datatype") == XSD + "decimal":
                text = term["value"]
                if re.fullmatch(r"[0-9]+(?:\.0+)?", text):
                    changes["restore_plus"] += 1
                    changes["trim_fraction"] += int("." in text)
                    term["value"] = "+" + text.split(".", 1)[0]
    if changes and canonical(json.dumps(doc), False) == expected:
        return dict(kind="spelling", edits=dict(changes))
    return dict(kind="unexplained")


def compare(data):
    output = {}
    for scale in FROZEN:
        _, specs, _ = registered(scale)
        explanations = {}
        variants = defaultdict(list)
        for row in data["events"]:
            if row.get("scale") != scale or row.get("status") != "mismatch":
                continue
            key, actual = row["label"], row["typed"]
            code = key, actual[1]
            if code not in explanations:
                raw = data["bodies"][row["wire_sha256"]]
                explanations[code] = explain(raw, key, specs[key]["typed"], actual)
            variants[code].append(f'{row["arm"]}/{row["phase"]}')
        for engine in ("arq", "ox"):
            path = PUBLISHED / scale / (engine + ".jsonl")
            for obj in map(json.loads, path.read_bytes().splitlines()[1:]):
                key = obj["label"]
                if obj["status"] != "ok" or obj["typed"] == specs[key]["typed"]:
                    continue
                code = key, obj["typed"][1]
                variants[code].append(engine)
                if code not in explanations:
                    explanations[code] = dict(kind="no_matching_http_body")
        result = []
        for (key, sha), peers in sorted(variants.items()):
            row = dict(label=key, typed_sha256=sha, origins=peers, explanation=explanations[key, sha])
            if (scale == "compact" and key == "id-014") or key == "population":
                name, digits = ("x", "14") if key == "id-014" else ("p", "11584008")
                if decimal_signature("+" + digits, name) == specs[key]["typed"]:
                    for lexical in (digits, digits + ".0"):
                        if decimal_signature(lexical, name)[1] == sha:
                            row["confirmed_decimal_lexical"] = lexical
            result.append(row)
        output[scale] = result
    return output
