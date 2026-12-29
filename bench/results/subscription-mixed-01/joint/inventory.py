"""Independent reader of literal subscriptions and masks. Imports no prior release scripts."""

import json
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
from itertools import product
from pathlib import Path

CAPACITY = 64


def checked(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"changed input {path.name}")
    return data


class Archive:
    """Consume exactly the bytes authenticated by the supplement's data manifest."""

    def __init__(self, here):
        manifest = (here / "inputs.json").read_bytes()
        self.anchor = sha256(manifest).hexdigest()
        pins = json.loads(manifest)
        prior = {
            name: json.loads(checked(here.parent / name, digest))
            for name, digest in pins["parent"].items()
        }
        self.evidence = prior["witnesses.json"]
        data = {}
        for label, refs in pins["siblings"].items():
            directory = here.parents[1] / label
            blob = checked(directory / "SHA256SUMS", refs["manifest"])
            entries = {}
            for line in blob.decode("ascii").splitlines():
                digest, name = line.split("  ")
                key = name.removeprefix("./")
                assert key not in entries
                entries[key] = digest
            for filename, digest in refs["data"].items():
                assert (
                    digest
                    == entries[filename]
                    == prior["inputs.json"][label + "/" + filename]
                )
                key = Path(filename).stem
                assert key not in data
                payload = checked(directory / filename, digest)
                data[key] = tuple(map(json.loads, payload.splitlines()))
        assert set(data) == {"mixtures", "prices", "subscriptions", "tables", "carry"}
        self.mixed = dict(data["mixtures"])
        assert len(self.mixed) == len(data["mixtures"]) == 8
        self.specs = tuple(
            zip(
                data["subscriptions"],
                data["tables"],
                data["carry"],
                data["prices"],
                strict=True,
            )
        )
        assert len(self.specs) == 40

    def cases(self):
        for idx, (s, t, c, z) in enumerate(self.specs):
            case = Case(s, t)
            assert all(
                type(i) is int and type(v) is int and 0 <= i < case.gaps and v > 0
                for i, v in z
            )
            rates = dict(z)
            assert len(rates) == len(z)
            exact = _selection(c["keep"])
            paths = []
            for f, ids in self.mixed.get(idx, [["1", c["keep"]]]):
                mass = Fraction(f)
                assert mass > 0
                paths.append((mass, _selection(ids)))
            assert sum(w for w, _ in paths) == 1
            yield idx, case, rates, exact, paths


def _selection(ids):
    assert all(type(i) is int for i in ids)
    chosen = frozenset(ids)
    assert sorted(chosen) == ids
    return chosen


class Case:
    def __init__(self, spec, table):
        rows, width = spec["rows"], spec["width"]
        self.width, self.height = width, (rows + 63) // 64
        assert type(width) is int and width >= 1
        assert type(rows) is int and 0 < rows <= 128
        assert all(type(c) is int for c in spec["events"])
        assert set(spec["events"]) == set(range(width))
        assert len(table) == 2
        left, right = map(bytes.fromhex, table)
        assert len(left) == len(right) == self.height * width * 8
        dirty = {
            i // 8 for i, (a, b) in enumerate(zip(left, right, strict=True)) if a != b
        }
        batches = []
        # Intersect each ordinal interval with contiguous event runs of 64 or fewer rows.
        cursor = 0
        for size in spec["sizes"]:
            assert type(size) is int and 0 < size <= 512
            stop = cursor + size
            batch = {}
            while cursor < stop:
                e, bit = divmod(cursor, rows)
                block = bit // 64
                key = spec["events"][e] + block * width
                batch[key] = None
                cursor += min(rows - bit, 64 - bit % 64, stop - cursor)
            batches.append(tuple(batch))
        assert cursor == rows * len(spec["events"]) and batches
        self.gaps = 2 * len(batches)
        self.half = len(batches)
        self.edge = {}
        self.prev = {}
        self.terms = []
        self.batch = []
        self.events = defaultdict(list)
        self.fees = set()
        self.peak_degree = 0
        self.full = []
        latest = {}
        for t, keys in enumerate(batches * 2):
            group = []
            count = Counter()
            for w in keys:
                j = len(self.terms)
                group.append(j)
                if w in latest:
                    i = latest[w]
                    crosses = self.terms[i][0] < self.half <= t
                    if not crosses or w not in dirty:
                        self.edge[i] = j
                        self.prev[j] = i
                        if crosses:
                            self.fees.add(i)
                latest[w] = j
                self.terms.append((t, w))
                self.events[t, w % width].append(j)
                count[w // width] += 1
            self.batch.append(group)
            self.peak_degree = max(self.peak_degree, max(count.values()))
            if 2 * max(count.values()) > width + 1:
                self.full.append(t)

    def span(self, i):
        return range(self.terms[i][0], self.terms[self.edge[i]][0])

    def price(self, chosen):
        assert chosen <= self.edge.keys()
        resident = set()
        loads = []
        bill = 0
        for t, batch in enumerate(self.batch):
            if t == self.half:
                assert resident == {self.edge[i] for i in chosen & self.fees}
                bill += len(resident)
            missing = []
            for j in batch:
                if j not in resident:
                    missing.append(self.terms[j][1])
                    bill += int(j in chosen)
                else:
                    resident.remove(j)
                if j in chosen:
                    resident.add(self.edge[j])
            options = []
            for rows in range(1 << self.height):
                rem = Counter(
                    w % self.width
                    for w in missing
                    if not (rows >> (w // self.width)) & 1
                )
                options.append(
                    rows.bit_count() * (self.width + 1)
                    + sum(min(2 * n, self.height + 1) for n in rem.values())
                )
            bill += min(options)
            loads.append(len(resident))
        assert not resident
        return bill, tuple(loads)


def variants(paths, proof):
    assert [q for q, _ in paths] == [Fraction(1, 2)] * 2
    x, y = (
        ids ^ _selection(m)
        for (_, ids), m in zip(paths, proof["toggle_29"], strict=True)
    )
    one, two = proof["changes_29"]["drop"]
    earlier, later = proof["changes_29"]["exchange"]
    assert (one, two, earlier, later) == (474, 1848, 474, 460)
    assert {one, two} <= x and earlier in y and later not in y
    alt = y ^ {earlier, later}
    for key, a, b in [
        ("raw", x, y),
        ("pair", x, alt),
        ("first", x - {one}, alt),
        ("second", x - {two}, alt),
    ]:
        yield key, [(Fraction(1, 2), a), (Fraction(1, 2), b)]


class Model:
    def __init__(self, case, paths):
        labels = [defaultdict(set) for _ in paths]
        for k, (_, ids) in enumerate(paths):
            for i in ids:
                labels[k][case.terms[i][1] % case.width].add(i)
        self.rows = []
        self.columns = []
        self.histories = []
        self.common = set()
        for c in range(case.width):
            group = Counter()
            for label, (f, _) in zip(labels, paths, strict=True):
                group[frozenset(label[c])] += f
            if len(group) == 1:
                self.common.update(next(iter(group)))
            else:
                self.columns.append(c)
                self.rows.append(tuple(group.values()))
                self.histories.append(tuple(group))

        def load(ids):
            delta = [0] * case.gaps
            for i in ids:
                span = case.span(i)
                delta[span.start] += 1
                delta[span.stop] -= 1
            for i in range(1, len(delta)):
                delta[i] += delta[i - 1]
            return delta

        base = load(self.common)
        self.loads = [[load(path) for path in group] for group in self.histories]
        self.atoms = list(product(*(range(len(g)) for g in self.rows)))
        self.all = (1 << len(self.atoms)) - 1
        self.allow = []
        for t, baseline in enumerate(base):
            scores = [[v[t] for v in group] for group in self.loads]
            if baseline + sum(map(max, scores)) <= CAPACITY:
                self.allow.append(self.all)
                continue
            ok = 0
            for i, atom in enumerate(self.atoms):
                if (
                    baseline + sum(g[j] for g, j in zip(scores, atom, strict=True))
                    <= CAPACITY
                ):
                    ok |= 1 << i
            self.allow.append(ok)
