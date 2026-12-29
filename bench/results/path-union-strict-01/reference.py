"""Small offline oracle for the four pinned profiles. No engine or sibling imports."""

from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
import lzma
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
REFERENCE = "c9f2b2aa1125cb6cd651cd2d2258302956819696287a36c1952530113d4d186a"
NAMESPACES = {"fan": "u", "nested": "ab"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def wire(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def parse(raw):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "duplicate key")
        return obj

    def invalid(_):
        raise ValueError("invalid number")

    return json.loads(raw.decode(), object_pairs_hook=unique, parse_constant=invalid)


def archive(path, expected, limit=4 << 20):
    decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=16 << 20)
    data = decoder.decompress(path.read_bytes(), limit + 1)
    require(len(data) <= limit and decoder.eof and not decoder.unused_data, "invalid archive framing")
    require(digest(data) == expected, "changed archive")
    obj = parse(data)
    require(wire(obj) == data, "noncanonical archive")
    return obj


def normalize(profile, value, mapped):
    if profile in NAMESPACES:
        start, sep = ("https://example.org/arm/", "/") if mapped else ("urn:", ":")
        for letter in NAMESPACES[profile]:
            prefix = start + letter + sep
            if value.startswith(prefix):
                rest = value[len(prefix):]
                require(re.fullmatch("[A-Za-z0-9:]+", rest), "invalid local name")
                return "<urn:" + letter + ":" + rest + ">"
        raise ValueError("unexpected namespace")
    require(profile in ("ordinary", "stress") and
            re.fullmatch(r"https://example[.]org/union/[A-Za-z0-9_-]+", value), "IRI alphabet")
    return "<" + value + ">"


def terms(profile, raw, *, mapped=False):
    """Return normalized N-Triples style terms in the actual result order."""
    require(type(raw) is bytes and 0 < len(raw) <= 32 << 20, "expected SRJ bytes")
    doc = parse(raw)
    require(type(doc) is dict and set(doc) == {"head", "results"} and doc["head"] == {"vars": ["x"]},
            "expected unary projection")
    table = doc["results"]
    require(type(table) is dict and set(table) == {"bindings"}, "result envelope")
    rows = table["bindings"]
    require(type(rows) is list and len(rows) <= 100_000, "binding count")
    result = []
    for row in rows:
        require(type(row) is dict and set(row) == {"x"}, "unbound or extra column")
        term = row["x"]
        require(type(term) is dict and set(term) == {"type", "value"}, "RDF term")
        value = term["value"]
        require(type(value) is str and value, "term text")
        if term["type"] == "uri":
            result.append(normalize(profile, value, mapped))
        else:
            require(term["type"] == "bnode" and profile == "ordinary"
                    and all(ch.isprintable() and not ch.isspace() for ch in value), "term kind or blank")
            result.append("_:" + value)
    return result


def bag(values):
    """A unary bag determines each blank node up to permutation of equally frequent labels."""
    counts = Counter(values)
    named = sorted((k, n) for k, n in counts.items() if k.startswith("<"))
    blanks = sorted(n for k, n in counts.items() if k.startswith("_:"))
    require(len(named) + len(blanks) == len(counts), "non-RDF term")
    return named, blanks


def sequence(values):
    labels = {}
    return [labels.setdefault(t, f"_:b{len(labels)}") if t.startswith("_:") else t for t in values]


def verdict(entry, actual):
    expected = entry["expected"]
    same_order = sequence(actual) == sequence(expected)
    same_bag = bag(actual) == bag(expected)
    mode = entry["mode"]
    if mode == "slice":
        # OFFSET 1 LIMIT 2, no ORDER BY. Five distinct named values in the unsliced answer.
        domain = entry["domain"]
        require(len(domain) == len(set(domain)) == 5 and not bag(domain)[1], "slice domain")
        legal = len(actual) == 2 and Counter(actual) <= Counter(domain)
    elif mode == "ordered":
        legal = same_order
    else:
        require(mode == "bag", "unknown SPARQL policy")
        legal = same_bag
    observed = entry.get("jena")
    return dict(rows=len(actual), blank=bag(actual)[1], semantic=legal,
                registered=same_bag and (not entry["strict_order"] or same_order),
                jena_status=entry.get("jena_status"),
                same_jena_bag=None if observed is None else bag(actual) == bag(observed),
                same_jena_order=None if observed is None else sequence(actual) == sequence(observed))


@lru_cache(maxsize=1)
def _book():
    return archive(HERE / "references.json.xz", REFERENCE)


def compare(profile, case, raw, *, mapped=False, id_rows=None):
    """Compare one original or translated raw SPARQL Results JSON body. Mismatch can return False."""
    actual = terms(profile, raw, mapped=mapped)
    if id_rows is not None:
        require(type(id_rows) is int and len(actual) == id_rows, "embedded row count")
    entry = _book()[profile][case]
    trace = "model_only" if entry["jena"] is None else (
        "translated" if profile in NAMESPACES and not mapped else "direct")
    return dict(evidence=trace, mode=entry["mode"], **verdict(entry, actual))
