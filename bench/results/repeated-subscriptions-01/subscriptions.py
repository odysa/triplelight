"""Subscription-only input, independent of the two answer tables."""

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Roster:
    project: str
    rows: int
    width: int
    events: list
    sizes: list

    @property
    def height(self):
        return (self.rows + 63) // 64

    def __post_init__(self):
        assert type(self.rows) is int and 1 <= self.rows <= 128
        assert type(self.width) is int and 0 < self.width
        assert type(self.events) is list and all(type(x) is int for x in self.events)
        assert set(self.events) == set(range(self.width))
        assert type(self.sizes) is list
        assert all(type(x) is int and 1 <= x <= 512 for x in self.sizes)
        assert sum(self.sizes) == self.rows * len(self.events)

    def occurrences(self):
        offset = 0
        for size in self.sizes:
            answer = []
            for i in range(offset, offset + size):
                event, row = divmod(i, self.rows)
                answer.append((self.width * (row // 64) + self.events[event], row % 64))
            yield answer
            offset += size

    def demand(self):
        return [tuple(dict.fromkeys(w for w, _ in batch)) for batch in self.occurrences()]


def rosters(root):
    data = (Path(root) / "subscriptions.jsonl").read_text()
    result = [Roster(**json.loads(line)) for line in data.splitlines()]
    assert [r.project for r in result] == [
        q for q in ("uv", "deno", "rust", "rg") for _ in range(10)
    ]
    assert sum(sum(r.sizes) for r in result) == 1202053
    assert sum(len(r.sizes) for r in result) == 2368
    return result
