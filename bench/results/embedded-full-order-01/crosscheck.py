"""Independent cardinalities, prior audited streams and separate diagnostic replay."""

from collections import Counter
import csv
import re
from verify_order import ROOT, read, require, roster


def rows(path):
    with path.open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def counts():
    lines = (ROOT / "single/reference.txt").read_text().splitlines()
    require(lines[0] == "paths/446 absent_endpoint" and len(lines) == 281, "HDT")
    counts = {}
    for n, line in enumerate(lines[1:], 1):
        key, value = line.split()
        require(key == f"single_bgps/{n}" and value.isdigit(), line)
        counts[key] = int(value)
    return counts


def prior():
    audited = {}
    for name in ("projected-leaves", "bridge-layout", "guard-pairs"):
        for r in rows(ROOT.parent / f"embedded-{name}-01" / "audit.tsv"):
            k = r["key"]
            require(r["state"] == "ok" and k not in audited, k)
            audited[k] = r
    require(len(audited) == 13, "audit panel")
    return audited


def matches(data, ref, audited):
    bykey = {r["key"]: r for r in data}
    for source, label in [(ref, "HDT counts"), (audited, "audited streams")]:
        states = Counter()
        for k, expected in source.items():
            r = bykey[k]
            states[r["state"]] += 1
            if r["state"] == "ok":
                if source is ref:
                    require(int(r["rows"]) == expected, k)
                else:
                    require(
                        (r["rows"], r["sha256"])
                        == (expected["rows"], expected["sha256"]),
                        k,
                    )
        print(label, dict(sorted(states.items())))


def sample(control):
    seen = Counter()
    selected = []
    for r in control:
        k = r["key"]
        if r["state"] == "invalid":
            selected.append((k, "invalid"))
        elif r["state"] == "memory":
            b = (k.split("/")[0], int(r["peak"]) == 0)
            seen[b] += 1
            if seen[b] <= 3:
                selected.append((k, "refusal"))
        elif r["state"] == "ok" and int(r["rows"]) > 100000 and int(r["peak"]) == 0:
            seen["large"] += 1
            if seen["large"] <= 4:
                selected.append((k, "uncharged"))
    return selected


def diagnostics(control, ref):
    base = {r["key"]: r for r in control}
    path = ROOT / "repair"
    selected = sample(control)
    require(
        [
            tuple(line.split())
            for line in (path / "selection.tsv").read_text().splitlines()
        ]
        == selected,
        "selection",
    )
    endpoint = (ROOT / "single/endpoint.sha").read_text().strip()
    require(re.fullmatch("[0-9a-f]{64}", endpoint), "endpoint")
    require(
        (ROOT / "single/second.txt").read_text() == "paths/431 absent_endpoint\n",
        "absence",
    )
    endpoints = {
        "paths/446": endpoint,
        "paths/431": (ROOT / "single/second.sha").read_text().strip(),
    }
    require({k for k, t in selected if t == "invalid"} == set(endpoints), "invalid set")
    for cap in (16, 64):
        data = rows(path / f"{cap}.tsv")
        log = (path / f"{cap}.err").read_text()
        require([r["key"] for r in data] == [k for k, _ in selected], cap)
        accounts = re.findall(
            r"^account (\S+) refused=(\d+) refused_bytes=(\d+) rows=(\d+) bytes=(\d+) flat=(\d+)$",
            log,
            re.M,
        )
        require([a[0] for a in accounts] == [k for k, _ in selected], cap)
        outcomes = Counter()
        for (k, reason), r, a in zip(selected, data, accounts, strict=True):
            require(0 <= int(r["peak"]) <= cap << 20, k)
            if k in endpoints:
                require(
                    (r["state"], r["rows"], r["sha256"]) == ("ok", "1", endpoints[k]), k
                )
            if r["state"] == "ok":
                require(int(r["ns"]) <= 2000000000, k)
                if k in ref:
                    require(int(r["rows"]) == ref[k], k)
                if base[k]["state"] == "ok":
                    require(r["sha256"] == base[k]["sha256"], k)
            outcomes[reason, r["state"], int(a[1]) > 0] += 1
        print(cap, "MiB", dict(sorted(outcomes.items())))


if __name__ == "__main__":
    arms, _ = read()
    ref = counts()
    audited = prior()
    for mode, data in arms.items():
        require([r["key"] for r in data] == roster(), mode)
        print(mode)
        matches(data, ref, audited)
    diagnostics(arms["both"], ref)
