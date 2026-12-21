"""Publish all paired warm/cold primary contrasts and the planned mechanism controls."""

from collections import defaultdict
from itertools import product
import sys

from mirror import ROOT, verified, counts, require
from system_plan import CROSS
from system_report import geomean

BASE = "main", "default"
ARM = "compact", "packed-product"


def show(v):
    if v is None:
        return "NA"
    return f"{v:.8g}" if isinstance(v, float) else str(v)


class Tables:
    def __init__(self):
        self.rows = defaultdict(list)

    def emit(self, table, graph, **row):
        self.rows[table].append(dict(graph=graph, **row))

    def check(self, root, write):
        for name, records in self.rows.items():
            path = root / (name + ".tsv")
            header = list(records[0])
            lines = ["\t".join(header)]
            for row in records:
                require(list(row) == header, name + " inconsistent columns")
                lines.append("\t".join(map(show, row.values())))
            raw = ("\n".join(lines) + "\n").encode()
            if write:
                path.write_bytes(raw)
            else:
                require(raw == path.read_bytes(), name + " drift")


def paired(row, other, invert=False):
    if row is None or other is None:
        return None
    require(len(row) == len(other) == 2 and min(*row, *other) > 0, "process halves")
    return geomean(
        [b / a if invert else a / b for a, b in zip(row, other, strict=True)]
    )


def margins(values):
    """Geometric marginal ratios across the four settings of the other two axes."""
    require(set(values) == set(product((0, 1), repeat=3)), "incomplete factorial")
    for axis in range(3):
        pairs = [
            (v, values[k[:axis] + (1,) + k[axis + 1 :]])
            for k, v in values.items()
            if k[axis] == 0
        ]
        yield (
            geomean([b / a for a, b in pairs])
            if all(a and b for a, b in pairs)
            else None
        )


def contrasts(tables, graph, report):
    ratios = {}
    for r in report["latency"]:
        mode, cache = r["mode"], r["cache"]
        arm = r["layout"], r["policy"]
        if arm == ARM:
            values = [x["speedup"] for x in r["per_query"] if x["speedup"] is not None]
            tables.emit(
                "primary",
                graph,
                mode=mode,
                cache=cache,
                assigned=r["assigned_queries"],
                both=len(values),
                slower=sum(x < 1 for x in values),
                common=r["common_geomean"],
                speedup=r["all_assigned_geomean"],
            )
        for row in r["per_query"]:
            q, ratio = row["query"], row["speedup"]
            key = mode, cache, q, arm
            require(key not in ratios, "duplicate contrast")
            ratios[key] = ratio
            tables.emit(
                "queries",
                graph,
                mode=mode,
                cache=cache,
                query=q,
                layout=arm[0],
                policy=arm[1],
                speedup=ratio,
            )
    for mode, q in product(("ids", "owned", "http"), CROSS):

        def cell(key):
            i, j, k = key
            layout = ("control", "compact")[i]
            policy = ("cursor-", "packed-")[j] + ("cells", "product")[k]
            return ratios[mode, "warm", q, (layout, policy)]

        cube = {k: cell(k) for k in product((0, 1), repeat=3)}
        storage, access, traversal = margins(cube)
        a, b = cube[0, 0, 0], cube[1, 1, 1]
        tables.emit(
            "factorial",
            graph,
            mode=mode,
            query=q,
            storage=storage,
            access=access,
            traversal=traversal,
            diagonal=b / a if a and b else None,
        )
    for row in report["samples"]:
        arm = row["layout"], row["policy"]
        if arm not in (BASE, ARM):
            continue
        where = row["successful_ns"] or {}
        tables.emit(
            "tails",
            graph,
            mode=row["mode"],
            kind=row["kind"],
            cache=row["cache"],
            query=row["query"],
            clients=row["clients"],
            layout=arm[0],
            n=row["assigned"],
            ok=row["statuses"].get("ok", 0),
            p50_ns=where.get("p50"),
            p95_ns=where.get("p95"),
            p99_ns=where.get("p99"),
        )


def resources(tables, graph, report):
    for layout, builds in report["builds"].items():
        for b in builds:
            require(b["status"] == "complete", "unreported build failure")
            fields = (
                "half",
                "store_bytes",
                "dictionary_bytes",
                "index_bytes",
                "bytes_per_triple",
                "triples_per_s",
                "wall_s",
                "cpu_s",
                "peak_rss_bytes",
                "peak_temporary_bytes",
                "in_blocks",
                "out_blocks",
            )
            tables.emit("builds", graph, layout=layout, **{k: b[k] for k in fields})
    groups = defaultdict(dict)
    for row in report["launches"]:
        arm = row["layout"], row["policy"]
        if row["kind"] == "throughput" and arm in (BASE, ARM):
            key = row["mode"], row["clients"]
            record = groups[key].setdefault(arm, {})
            require(row["half"] not in record, "duplicate throughput observation")
            record[row["half"]] = row
    for (mode, clients), entries in sorted(groups.items()):
        require(set(entries) == {BASE, ARM}, "missing arm")
        values = {}
        for arm, observations in entries.items():
            rates = [observations[h]["success_qps"] for h in (0, 1)]
            values[arm] = rates if all(rates) else None
        mem = [
            max(entries[arm][h]["process"]["process_hwm_bytes"] for h in (0, 1))
            for arm in (BASE, ARM)
        ]
        tables.emit(
            "bursts",
            graph,
            mode=mode,
            clients=clients,
            base_qps=geomean(values[BASE]),
            candidate_qps=geomean(values[ARM]),
            speedup=paired(values[BASE], values[ARM], invert=True),
            base_peak=mem[0],
            candidate_peak=mem[1],
        )


def publish(write=False):
    tables = Tables()
    reports = dict(verified())
    totals = counts(reports)
    require(
        totals
        == dict(
            complete=4118,
            timed=41022,
            requests=42395,
            requests_ok=42395,
            diagnostic=1373,
            priming=13320,
            priming_ok=13320,
        ),
        "coverage drift",
    )
    for name, r in reports.items():
        contrasts(tables, name, r)
        resources(tables, name, r)
    tables.check(ROOT, write)
    return totals


if __name__ == "__main__":
    require(sys.argv[1:] in ([], ["--write"]), "use --write to regenerate")
    print(dict(publish(sys.argv[1:] == ["--write"])))
