"""A sufficient lower bound for mandatory variable endpoints and nullable property paths."""

from dataclasses import dataclass
from math import prod

from . import columns
from audit_pack import require
from sensitivity import Pattern


@dataclass(frozen=True)
class Identity:
    edges: tuple

    def signature(self):
        return " ".join(f"{left},{right},{weight}" for left, right, weight in self.edges) or "-"

    def components(self):
        groups = []
        for left, right, _ in self.edges:
            merged = {left, right}
            for group in groups.copy():
                if not group.isdisjoint(merged):
                    merged.update(group)
                    groups.remove(group)
            groups.append(merged)
        return tuple(tuple(sorted(group)) for group in groups)

    def weight(self):
        return prod(w for _, _, w in self.edges) if self.edges else 0

    def lower(self, domain):
        require(type(domain) is int and domain >= 0, "invalid node count")
        return self.weight() * domain ** len(self.components())


class Paths:
    """Parse the frozen lexical subset independently of the ARQ tree visitor."""

    def __init__(self, query):
        columns.classify(query)
        body = query.removeprefix(b"SELECT * WHERE ").decode("ascii")
        self.tokens = iter(t for t in Pattern.token.findall(body) if not t.isspace())
        self.current = next(self.tokens, None)

    def take(self, token):
        if self.current != token:
            return False
        self.current = next(self.tokens, None)
        return True

    def term(self):
        value = self.current
        require(value and value.startswith(("<", "?x")), "expected a term")
        self.take(value)
        return value

    def atom(self):
        self.take("^")
        if self.take("("):
            weight = self.path()
            require(self.take(")"), "missing close")
        else:
            self.take("!")
            require(self.term().startswith("<"), "expected a fixed path predicate")
            weight = 0
        if self.take("*") or self.take("?"):
            return 1
        if self.take("+"):
            return int(bool(weight))
        return weight

    def chain(self):
        value = self.atom()
        while self.take("/"):
            value *= self.atom()
        return value

    def path(self):
        value = self.chain()
        while self.take("|"):
            value += self.chain()
        return value

    def group(self):
        require(self.take("{"), "missing group")
        edges = []
        admitted = True
        while self.current != "}":
            if self.take("OPTIONAL"):
                self.group()
                while self.take("OPTIONAL"):
                    self.group()
                require(self.current == "}", "only trailing optional groups")
                break
            left = self.term()
            if self.current and self.current.startswith("?x"):
                self.term()
                weight = 0
            else:
                weight = self.path()
            right = self.term()
            if weight and left.startswith("?x") and right.startswith("?x"):
                edges.append((left[1:], right[1:], weight))
            else:
                admitted = False
            require(self.current in ("}", "OPTIONAL") or self.take("."), "unexpected delimiter")
        self.take("}")
        return Identity(tuple(edges) if admitted else ())


def parse(query):
    reader = Paths(query)
    rule = reader.group()
    require(reader.current is None, "trailing tokens")
    return rule
