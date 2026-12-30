"""Extract anonymous syntax features from the fixed WDBench sources, without outcomes."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import re

FILES = {
    "c2rpqs": "a3fa446a74c3c05a901708f41616d6d7861ddab7f082ce6107caeba372a7c233",
    "multiple_bgps": "eda026a5b75018ce0c425d555bf357ddc3af361311ca7d84d9c8fb5ca583d348",
    "opts": "e6f8d1a24df1af3893f3f7ce4a372c494f5d101133ce5398b59fbd79988f5c7a",
    "paths": "d2a1aa87a2b256d22b71765648b7136eaa7942a8aa737e0b933e5106d2a81cec",
    "single_bgps": "9cc37e9fab345adde151f04c3596c26cd716c049f1141cfb232f6cdfee53aa24",
}
HEADER = "position\twildcard\tvisible\tconnector\tanchored\tnegated\tmentions\n"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


@dataclass(frozen=True)
class Features:
    wildcard: bool
    visible: bool
    connector: bool
    anchored: bool
    negated: bool
    mentions: tuple[int, ...]

    @property
    def label(self):
        if self.wildcard:
            return "variable_predicate"
        if self.visible or self.connector:
            return "open_nullable"
        return "other_nullable" if self.anchored else "other"


def marks(expr, left, right):
    """Classify each literal star or postfix question mark by its local endpoints."""
    require(expr, "empty operand")
    depth = 0
    split = None
    for i, ch in enumerate(expr):
        depth += (ch == "(") - (ch == ")")
        require(depth >= 0, "bad nesting")
        if depth == 0 and ch in "/|":
            # Split alternation first, then sequence. The connector is implicit.
            if ch == "|" or split is None:
                split = i
    require(depth == 0, "unbalanced path")
    if split is not None:
        seq = expr[split] == "/"
        return marks(expr[:split], left, "C" if seq else right) | marks(
            expr[split + 1 :], "C" if seq else left, right
        )
    if expr.startswith("^"):
        return marks(expr[1:], right, left)
    if expr[-1] in "*?+":
        nested = marks(expr[:-1], left, right)
        if expr[-1] != "+":
            kind = (
                "anchored"
                if "F" in (left, right)
                else "connector"
                if "C" in (left, right)
                else "visible"
            )
            nested.add(kind)
        return nested
    if expr.startswith("(") and expr.endswith(")"):
        return marks(expr[1:-1], left, right)
    require(expr in ("P", "!P"), "unsupported corpus atom")
    return set()


def features(body):
    shape = re.sub(r"<http://www.wikidata.org/prop/direct/(P[0-9]+)>", r"\1", body)
    shape = re.sub(r"<http://www.wikidata.org/entity/QQ?[0-9]+>", "F", shape)
    shape = re.sub(r"\?x[0-9]+", "V", shape)
    tokens = [t for t in shape.split() if t not in ("OPTIONAL", "{", "}", ".")]
    require(tokens and len(tokens) % 3 == 0, "triple grouping")
    seen = set()
    names = Counter()
    wildcard = False
    for a, expr, b in zip(tokens[::3], tokens[1::3], tokens[2::3], strict=True):
        require(all(re.fullmatch(r"V|F|P[0-9]+", v) for v in (a, b)), "unexpected endpoint")
        if expr == "V":
            wildcard = True
        else:
            names.update(re.findall(r"P[0-9]+", expr))
            seen.update(
                marks(
                    re.sub(r"P[0-9]+", "P", expr),
                    "V" if a == "V" else "F",
                    "V" if b == "V" else "F",
                )
            )
    return Features(
        wildcard,
        "visible" in seen,
        "connector" in seen,
        "anchored" in seen,
        "!" in shape,
        tuple(sorted(names.values(), reverse=True)),
    )


def extract(folder, roster):
    cases = {}
    for family, pin in FILES.items():
        src = folder / (family + ".txt")
        require(src.is_file() and src.stat().st_size <= 200000, "missing or oversized source")
        raw = src.read_bytes()
        require(sha256(raw).hexdigest() == pin, "source digest " + family)
        for number, line in enumerate(raw.splitlines(), 1):
            key, _, body = line.partition(b",")
            require(key == str(number).encode(), "case numbering")
            request = b"SELECT * WHERE { " + body + b" }"
            cases[f"{family}/{number}"] = (sha256(request).hexdigest(), features(body.decode()))
    require(set(cases) == {r["case"] for r in roster} and len(cases) == len(roster), "case roster")
    output = []
    for row in roster:
        digest, shape = cases[row["case"]]
        require(digest == row["query_sha256"], "request identity")
        output.append(shape)
    return output


def encode(shapes):
    lines = [HEADER]
    for i, q in enumerate(shapes, 1):
        flags = [q.wildcard, q.visible, q.connector, q.anchored, q.negated]
        counts = ",".join(map(str, q.mentions)) or "-"
        lines.append("\t".join([str(i), *map(str, map(int, flags)), counts]) + "\n")
    return "".join(lines).encode("ascii")


def decode(raw, n):
    output = []
    for line in raw.decode("ascii").splitlines()[1:]:
        _, *flags, counts = line.split("\t")
        require(len(flags) == 5 and set(flags) <= {"0", "1"}, "feature flags")
        mentions = () if counts == "-" else tuple(map(int, counts.split(",")))
        require(
            all(c > 0 for c in mentions) and tuple(sorted(mentions, reverse=True)) == mentions,
            "multiplicity order",
        )
        q = Features(*(x == "1" for x in flags), mentions)
        require(
            mentions or (q.wildcard and not any([q.visible, q.connector, q.anchored, q.negated])),
            "no predicate",
        )
        output.append(q)
    require(len(output) == n and encode(output) == raw, "feature roster")
    return output


def panel(roster, shapes):
    """Two lowest request hashes in each family and first-match stratum."""
    cells = defaultdict(list)
    for row, q in zip(roster, shapes, strict=True):
        cells[row["case"].split("/")[0], q.label].append((row["query_sha256"], row["case"]))
    require(len(cells) == 13 and all(len(rows) >= 2 for rows in cells.values()), "family strata")
    lines = ["rank\tfamily\tstratum\tcase\tquery_sha256\n"]
    for ix in (0, 1):
        for family, label in sorted(cells):
            digest, key = sorted(cells[family, label])[ix]
            lines.append(f"{ix + 1}\t{family}\t{label}\t{key}\t{digest}\n")
    return "".join(lines).encode("ascii")
