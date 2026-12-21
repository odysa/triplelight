"""Lower a narrow registered SPARQL subset to unions of conjunctions."""

from itertools import product
import re

from project import PREFIX, require


class Parser:
    def __init__(self, case, terms):
        text = re.sub(r"<([^>]+)>", self.iri, case.query.decode("ascii"))
        self.words = re.findall(
            r"[PQ][0-9]+|\?x[1-9][0-9]*|SELECT|WHERE|OPTIONAL|[.*+?^/|{}()]", text
        )
        require("".join(self.words) == "".join(text.split()), "unknown token")
        self.names = {f"?{name}": i for i, name in enumerate(sorted(case.variables))}
        self.n = len(self.names)
        self.slots = dict(self.names)
        self.terms = terms
        self.bound = {}
        self.i = 0

    @staticmethod
    def iri(m):
        iri = m[1]
        word = iri.rsplit("/", 1)[-1]
        require(
            bool(re.fullmatch(r"[PQ][0-9]+", word)) and PREFIX[word[0]] + word == iri,
            "bad IRI",
        )
        return word

    def read(self):
        self.i += 1
        return self.words[self.i - 1]

    def accept(self, word):
        if self.words[self.i : self.i + 1] == [word]:
            self.i += 1
            return True
        return False

    def expect(self, word):
        require(self.accept(word), "expected " + word)

    def node(self):
        word = self.read()
        if word in self.names:
            return self.names[word]
        require(word.startswith("Q") and word in self.terms, "expected registered node")
        pos = self.slots.setdefault(word, len(self.slots))
        self.bound[pos] = self.terms[word]
        return pos

    def alternatives(self):
        options = self.chain()
        while self.accept("|"):
            options.extend(self.chain())
        return options

    def chain(self):
        items = self.element()
        while self.accept("/"):
            items = [a + b for a, b in product(items, self.element())]
        return items

    def element(self):
        reverse = self.accept("^")
        if self.accept("("):
            options = self.alternatives()
            self.expect(")")
        else:
            word = self.read()
            require(bool(re.fullmatch(r"P\d+", word)), "expected predicate")
            options = [[("=", word, False)]]
        for op in "*+?":
            if self.accept(op):
                require(
                    all(
                        len(x) == 1 and x[0][0] == "=" and not x[0][2] for x in options
                    ),
                    "only a disjunction of forward edges under repetition",
                )
                options = [[(op, ",".join(sorted({x[0][1] for x in options})), False)]]
                break
        if reverse:
            return [
                [(op, labels, not inv) for op, labels, inv in reversed(chain)]
                for chain in options
            ]
        return options

    def atom(self):
        start = self.node()
        if self.words[self.i] in self.names:
            pred = self.read()
            require(
                self.words.count(pred) == 1 and self.read() == "Q170539",
                "unsupported predicate variable",
            )
            return [[(start, self.names[pred], "=", "any")]]
        choices = self.alternatives()
        end = self.node()
        options = []
        for path in choices:
            a = start
            edges = []
            for i, (op, labels, reverse) in enumerate(path):
                if i + 1 == len(path):
                    b = end
                else:
                    b = len(self.slots)
                    self.slots[b] = b
                edges.append((b, a, op, labels) if reverse else (a, b, op, labels))
                a = b
            options.append(edges)
        return options

    def group(self):
        self.expect("{")
        branches = [[]]
        while self.words[self.i] not in ("}", "OPTIONAL"):
            branches = [a + b for a, b in product(branches, self.atom())]
            if not self.accept("."):
                break
        require(all(branches), "empty group")
        return branches

    def plan(self):
        for word in ("SELECT", "*", "WHERE"):
            self.expect(word)
        main = self.group()
        opt = []
        if self.accept("OPTIONAL"):
            opt = self.group()
            self.expect("}")
        self.expect("}")
        require(
            self.i == len(self.words) and 0 < len(self.slots) <= 32, "outside subset"
        )
        require(
            set(self.names) == {s for s in self.words if s.startswith("?x")},
            "projection",
        )
        for pos, index in self.bound.items():
            yield f"bind {pos} {index}"
        for tag, group in (("and", main), ("opt", opt)):
            for branch in group:
                yield tag
                for a, b, op, labels in branch:
                    yield f"edge {a} {b} {op} {labels}"
        yield "end"


def program(root, cases):
    catalog = (root / "catalog.txt").read_text().splitlines()
    terms = {
        word: int(value)
        for line in catalog
        if line.startswith("Q")
        for word, value in [line.split()]
    }
    for case in cases:
        p = Parser(case, terms)
        yield f"case {case.key.replace('/', '-')} {p.n}"
        yield from p.plan()
