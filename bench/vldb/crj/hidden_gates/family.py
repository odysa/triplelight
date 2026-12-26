"""One ordinary input and n alternative graphs with identical labeled degrees."""
from dataclasses import dataclass
from itertools import count, islice, pairwise

from ..oracle.graph import Graph


@dataclass(frozen=True)
class Family:
    n: int
    h: int
    short: int

    def __post_init__(self):
        if (any(type(x) is not int for x in (self.n, self.h, self.short))
                or self.n < 2 or self.h < 1 or self.short < 3 or self.short % 2 == 0):
            raise ValueError("expected n >= 2, h >= 1, odd L >= 3")

    @property
    def common(self):
        return 2 * self.h + 1

    @property
    def forward(self):
        return self.common + 8

    @property
    def cells(self):
        return self.common + 8 * self.n

    @property
    def gate(self):
        return self.forward - 2

    @property
    def reveal(self):
        return self.short - 2

    def instance(self, fault=None):
        """All labels are assigned before either swap and without consulting fault."""
        if fault is not None and (type(fault) is not int or not 0 <= fault < self.n):
            raise ValueError("invalid alternative index")
        labels = count(1)
        hub = next(labels)
        sources, private, gates, ends = (list(islice(labels, self.n)) for _ in range(4))
        leaves = list(islice(labels, self.h))
        decoy = next(labels)
        extension = list(islice(labels, 1 + (self.short + 1) // 2))
        trunk = list(islice(labels, (self.short - 1) // 2))
        tip, spare = next(labels), next(labels)
        long = list(islice(labels, 1 + (self.n * self.forward + 1) // 2))

        links = [(hub, leaf) for leaf in leaves]
        links.extend(pairwise(extension))
        links.extend(pairwise(reversed(trunk)))
        links.extend(pairwise(long))
        for i, source in enumerate(sources):
            links.extend(((source, hub), (source, private[i]), (private[i], gates[i]),
                          (gates[i], ends[i] if i != fault else extension[0])))
        if fault is None:
            links.extend(((decoy, extension[0]), (long[-1], trunk[-1]), (tip, spare)))
        else:
            links.extend(((decoy, ends[fault]), (long[-1], spare), (tip, trunk[-1])))
        graph = Graph(range(1, next(labels)), links)
        return graph, [(s, trunk[0]) for s in sources]
