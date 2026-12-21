"""Draw the preregistered primary case using the audited disk and cache counters."""

import gzip
import json

from .cache_audit import DATA, STORE, check_repeat, verify
from ..role_costs import require


POLICIES = (("ordinary", "Default"), ("cursor", "Cursor"), ("stream", "Stream"),
            ("packed", "Retain"))


def primary():
    first = json.loads(gzip.decompress(DATA.read_bytes()))
    repeat = json.loads(gzip.decompress((STORE / "cache-repeat.json.gz").read_bytes()))
    check_repeat(first, repeat)
    report = verify(first)
    sample = report["primary"]
    require(report["frontier"][sample] == ["shared/cursor"], "different frontier")
    return report["panels"][sample]


def rows():
    for layout, group in sorted(primary().items()):
        require((group["dictionary"], group["manifest"]) == (8701, 170), "different components")
        methods = group["methods"]
        for name, label in POLICIES:
            first, repeat = methods[name]["passes"]
            require(first["peak"] == repeat["peak"] and
                    (first["dictionary_bytes"], repeat["dictionary_bytes"]) == (1453, 0),
                    "different repetitions")
            yield (layout.title(), label, group["index"], first["index_bytes"],
                   repeat["index_bytes"], first["peak"])


def description():
    for layout, label, *numbers in rows():
        yield [layout, label, *(f"{n:,}" for n in numbers)]


def graphic():
    for i, (layout, label, index, first, repeat, peak) in enumerate(rows()):
        y = 36 - 4 * i - (6 if i >= 4 else 0)
        if not i % 4:
            print(r"\layoutname{%s}{%s}{%s}" % (y+4, layout, f"{index:,}"))
        require(first < 4500 and repeat < 4500, "bar scale")
        print(r"\cachebars{%s}{%s}{%s}{%s}{%s}{%s}{%s}" %
              (y, label, first, repeat, f"{peak:,}", f"{first:,}", f"{repeat:,}"))


if __name__ == "__main__":
    graphic()
