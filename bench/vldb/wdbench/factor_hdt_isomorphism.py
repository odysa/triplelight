"""Independent blank-node renaming on bounded, complete RDF result bags."""

from collections import Counter
from dataclasses import dataclass
from itertools import permutations
import json
from math import factorial

from factor_hdt_oracle import BYTE_LIMIT, ROW_LIMIT
from factor_scope import require
from run import ISOLATED_BNODES, check_body, unique_object

MAX_LABELS = 8
MAX_BINDINGS = 2_000_000


@dataclass(frozen=True)
class Bag:
    ground: Counter
    affected: tuple
    labels: tuple
    cells: int

    def statistics(self):
        return dict(rows=self.ground.total() + len(self.affected), labels=len(self.labels),
                    affected=len(self.affected), blank_cells=self.cells)


def term(value):
    """Only blank identities become strings. All named term fields stay in the key."""
    require(isinstance(value, dict) and isinstance(value.get("value"), str))
    kind = value.get("type")
    extra = value.keys() - {"type", "value"}
    if kind == "bnode":
        require(not extra and value["value"])
        return value["value"]
    require((kind == "uri" and not extra)
            or (kind == "literal" and extra in (set(), {"xml:lang"}, {"datatype"})))
    require(all(isinstance(value[k], str) and value[k] for k in extra))
    return tuple(sorted(value.items()))


def load(body, columns, count):
    require(0 < len(body) <= BYTE_LIMIT and type(count) is int and 0 <= count <= ROW_LIMIT)
    result = json.loads(body, object_pairs_hook=unique_object)
    names, rows = result["head"]["vars"], result["results"]["bindings"]
    require(isinstance(names, list) and sorted(names) == sorted(columns))
    require(isinstance(rows, list) and len(rows) == count)
    ground, active, labels = Counter(), [], set()
    cells = 0
    for mapping in rows:
        require(isinstance(mapping, dict) and mapping.keys() <= set(columns))
        row = tuple((k, term(v)) for k, v in sorted(mapping.items()))
        blanks = [v for _, v in row if isinstance(v, str)]
        if blanks:
            active.append(row)
            labels.update(blanks)
            cells += len(blanks)
        else:
            ground[row] += 1
    return Bag(ground, tuple(active), tuple(sorted(labels)), cells)


def rename(rows, assignment):
    return Counter(tuple((name, assignment[key] if isinstance(key, str) else key)
                         for name, key in row) for row in rows)


def permutation(left, right):
    """Test one consistent assignment across all rows, keeping every occurrence."""
    if left.statistics() != right.statistics() or left.ground != right.ground:
        return "different"
    k = len(left.labels)
    if k > MAX_LABELS or factorial(k) * sum(map(len, left.affected)) > MAX_BINDINGS:
        return "limit"
    target = Counter(right.affected)
    for order in permutations(right.labels):
        if rename(left.affected, dict(zip(left.labels, order, strict=True))) == target:
            return "equal"
    return "different"


def compare(reference, answer, columns, expected, count):
    """Require two independent equality decisions before reporting a new match."""
    a = load(reference, columns, expected)
    b = load(answer, columns, count)
    exact = permutation(a, b)
    before = check_body(reference, set(columns), ROW_LIMIT, expected, ISOLATED_BNODES)
    after = check_body(answer, set(columns), ROW_LIMIT, count, ISOLATED_BNODES)
    if before["status"] != "ok" or after["status"] != "ok":
        status = "normalization_unsupported"
    elif exact == "limit":
        status = "permutation_limit"
    elif (exact == "equal") != (before["typed"] == after["typed"]):
        status = "checker_disagreement"
    else:
        status = "match" if exact == "equal" else "mismatch"
    return dict(status=status, permutation=exact, expected=before.get("typed"), observed=after.get("typed"),
                source=a.statistics(), native=b.statistics())
