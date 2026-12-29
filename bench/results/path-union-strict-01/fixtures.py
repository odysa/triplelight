"""Restore the historical harness and derive the pinned profiles in memory."""

from io import BytesIO
from pathlib import Path
from hashlib import sha256
import re
import sys

from reference import HERE, bag, digest, parse, require, sequence, wire

MODEL = {
    "UnionJena.java": "9ea5fa7a3e96de2d39a68e5927f410869251617081b094463407db7013c41505",
    "capture.py": "b6b677b89ebf5e3da8b7e195005d352c6868b176a57e12371744ee6268384b22",
    "model.py": "1f7664a7dae5e7a0a51c1ad8428103f099fe1e37ab301329236d89c482ed549c",
    "runtime.sha256": "17eb44a08caf7b73e4c3ae041613e21ead7c7e894d07d5e1b68b6d7add33ed4d",
    "suite.py": "8c4ed4d736a561ccb018db105cfb809f9d65c523f829877e7fe5942c2d27f7a9",
    "verify.py": "aea1ab6bcbe9f142763e0046668a670fdffc569261e729a9b613e56376bd5389",
}
GENERATORS = {
    "suite.py": "b4d8a60f5cba6d58018964477555b62782ff12d0d81c6a4f9c5c75fc818411e5",
    "adversary.py": "abdf94d66c360127298288fac989c40589b7dc34a7828f3749fd1b3610fefd2e",
    "fan.py": "0d5412c4ea397537c050587492ee20421843cf903b83f5ece4b206a7dd817758",
    "nested.py": "22d536d3773b4ea8aebbe2aa0cb07ab7a3d840b94a5ab0b722461445aa043206",
}
PRODUCER = "c93e917fc8b4a71d502c65668492931e1eb551ec3f3079f1cf0c8057e09e650f"
PLANNED = "2f5e989fa59443fc7e9d7c1a7b55047d298a5b98913813da74c549fb2deebde9"


def checked(path, pin):
    require(path.is_file() and not path.is_symlink(), "missing " + path.name)
    data = path.read_bytes()
    require(digest(data) == pin, "changed " + path.name)
    return data


def install(args, kit):
    kit = kit.resolve()
    # Restore only pinned modules. The historical model and the producers have different suites.
    kit.mkdir(mode=0o700)
    (kit / "jena").mkdir()
    (kit / "fixtures").mkdir()
    for name, h in MODEL.items():
        (kit / "jena" / name).write_bytes(checked(args.jena / name, h))
    (kit / "strict.py").write_bytes(checked(HERE / "strict.py", PRODUCER))
    for name, h in GENERATORS.items():
        root = args.trial / "common" if name == "nested.py" else args.kg / "kit"
        (kit / "fixtures" / name).write_bytes(checked(root / name, h))
    sys.path.insert(0, str(kit))
    import strict
    require(strict.source() == MODEL and Path(strict.__file__) == kit / "strict.py", "source attribution")
    sys.path.insert(0, str(kit / "fixtures"))
    import adversary
    import fan
    import nested
    import suite
    for module in (adversary, fan, nested, suite):
        require(Path(module.__file__).parent == kit / "fixtures", "generator origin")
    return strict, {"ordinary": lambda: suite.prepare(8), "stress": adversary.prepare,
                    "fan": fan.prepare, "nested": nested.prepare}


class Closure:
    """Bit rows of the nonreflexive transitive closure, initialized from edges only."""

    def __init__(self):
        self.index, self.bits = {}, []

    def slot(self, term):
        rank = self.index.get(term)
        if rank is None:
            rank = self.index[term] = len(self.bits)
            self.bits.append(0)
        return rank

    def add(self, x, y):
        i = self.slot(x)
        j = self.slot(y)
        self.bits[i] |= 1 << j

    def returns(self):
        rows = self.bits.copy()
        for i, through in enumerate(rows):
            mask = 1 << i
            for j, old in enumerate(rows):
                if old & mask:
                    rows[j] |= through
        return sorted(x for x, i in self.index.items() if rows[i] & (1 << i))


class Monotone:
    """For the four large chain queries all selected arcs ascend or loop."""

    SOURCE = b"<https://example.org/union/ysource>"

    def __init__(self):
        self.loops = set()

    def add(self, x, y):
        require(y != self.SOURCE and (x == self.SOURCE or x <= y), "descending chain arc")
        if x == y:
            self.loops.add(x)

    def returns(self):
        return sorted(self.loops)


def diagonal(profile, graph, cases):
    groups, names, columns = {}, {}, {}
    for name, case in cases.items():
        query = re.fullmatch(r"SELECT \?x WHERE \{ \?x \(([^()]+)\)\+ \?x [.] \} ORDER BY \?x", case["query"])
        require(query and case["order"], "unexpected diagonal query")
        arm_set = frozenset(query[1].encode().split(b"|"))
        names[name] = arm_set
        if arm_set not in groups:
            relation = Monotone() if profile == "stress" and name != "star64" else Closure()
            groups[arm_set] = relation
            for label in arm_set:
                columns.setdefault(label, []).append(relation)
    for line in BytesIO(graph):
        x, p, y, end = line.split()
        require(end == b".", "triple terminator")
        if p not in columns:
            require(profile == "nested" and line == b"<urn:a:a> <urn:a:b> <urn:a:c> .\n", "unmapped label")
        else:
            for target in columns[p]:
                target.add(x, y)
    truth = {arms: [v.decode() for v in model.returns()] for arms, model in groups.items()}
    return {key: truth[arms] for key, arms in names.items()}


def answers(profile, graph, cases):
    import model
    if profile == "ordinary":
        wanted, strict = model.truth(graph, False)
    else:
        wanted, strict = diagonal(profile, graph, cases), set(cases)
    require(wanted.keys() == cases.keys(), "model coverage")
    records = {}
    for name, case in cases.items():
        expected = wanted[name]
        require(bag(expected) == bag(case["expected"]), "reference bag " + name)
        require(case["order"] is (name in strict), "order policy")
        if case["order"]:
            require(sequence(expected) == sequence(case["expected"]), "reference order " + name)
        query = case["query"]
        mode = "ordered" if "ORDER BY" in query else "bag"
        entry = dict(expected=sequence(expected), strict_order=case["order"], query=digest(query.encode()))
        if profile == "ordinary" and name in model.SLICES:
            require(query.endswith("LIMIT 2 OFFSET 1"), "slice syntax")
            mode, entry["domain"] = "slice", wanted[model.SLICES[name]]
        require(("LIMIT" in query) == (mode == "slice"), "slice classification")
        entry["mode"] = mode
        records[name] = entry
    return records


def make_plan(strict, profile, graph, cases, mapped):
    raw = wire(cases)
    for key, content in (("graph.nt", graph), ("cases.json", raw)):
        require(digest(content) == strict.PINS[profile + "/" + key], "registered input " + key)
    if mapped:
        # Chunking bounds peak memory while retaining the exact replacement rule.
        translated = strict.translate(raw, profile)
        require(strict.translate(translated, profile, True) == raw, "case round trip")
        cases = parse(translated)
        h, length = sha256(), 0
        stream = BytesIO(graph)
        while blocks := stream.readlines(1 << 19):
            source = b"".join(blocks)
            chunk = strict.translate(source, profile)
            require(b"<urn:" not in chunk and strict.translate(chunk, profile, True) == source,
                    "graph round trip")
            h.update(chunk)
            length += len(chunk)
        graph_id, case_id = h.hexdigest(), digest(translated)
    else:
        graph_id, case_id, length = digest(graph), digest(raw), len(graph)
    plan = dict(profile=profile, mode="mapped" if mapped else "direct", graph=graph_id,
                triples=graph.count(b"\n"),
                queries={k: digest(v["query"].encode()) for k, v in cases.items()})
    return plan, case_id, length
