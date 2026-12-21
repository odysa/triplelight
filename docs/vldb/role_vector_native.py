"""Audit six bounded and unbounded vector policies using the pre-launch forecast."""

from collections import Counter
import json
from pathlib import Path

from . import role_seed_native as base, role_seed, role_vector
from .role_costs import require
from .role_prices import digest


SOURCE = "0873e34ef0f99f9aa4bbbc6c54502617cfeed376"
BINARY = "036dcb46fbef9530f30fa8781f50e589b5f8c890ca58228cf2f9a9db5c8684de"
SEALED = "cea2acbfa5c197f9f2ae926b2086f519b2a85532e268015a04eb9df1e0f8bdec"
METHODS = {p+c: (c, p) for p in ("min", "epoch") for c in role_vector.CUTS}


def ledger():
    raw = role_vector.PACKET.read_bytes()
    require(digest(raw) == SEALED, "different vector forecast")
    data = json.loads(raw)
    role_vector.verify(data)
    return data


def combine(seed, vectors):
    """The vector inherits logical admission from Late at each physical projection."""
    result = role_seed.decode(seed)
    for mode, (common, traffic, alternatives) in role_vector.decode(vectors).items():
        expected, table = result[mode]
        require(all(expected[k] == v for k, v in common.items()), "incompatible prices")
        for tag, (cut, policy) in METHODS.items():
            table[tag] = dict(alternatives[cut, policy], peak=table[policy+"late"]["peak"],
                              traffic=traffic[cut])
    return result


def vector(row, price, parent):
    table, actual = row["tables"], row["vector"]
    require(all(type(x) is int and x >= 0 for x in actual.values()), "invalid vector field")
    peak = actual["transient"]
    expected = dict(price["traffic"], transient=peak,
                    **{k: price[k] for k in
                       ("discovery_bytes", "discovery_capacity", "transient_discovery")})
    require(actual == expected, ("vector accounting", actual, expected))
    require(price["transient_low"] <= peak <= price["transient_high"]
            and peak >= max(actual["transient_discovery"], table["peak_capacity_bytes"]),
            ("transient capacity", peak, price))
    return Counter(**price["traffic"],
                   exact_transient=int(price["transient_low"] == price["transient_high"]),
                   nonideal_transient=int(price["transient_ideal"] != peak),
                   saved_discovery=int(actual["discovery_capacity"] < parent["discovery_capacity"]),
                   possible_steady_regression=int(table["peak_capacity_bytes"] > parent["capacity_low"]),
                   sure_steady_saving=int(table["peak_capacity_bytes"] < parent["capacity_low"]),
                   sure_transient_regression=int(peak > parent["capacity_high"]))


class VectorCampaign(base.SeedCampaign):
    source, binary, methods = SOURCE, BINARY, METHODS
    kind, fields = "vector", ("vector",)

    def __init__(self):
        super().__init__()
        self.vectors = ledger()

    def prices(self, family, label):
        return combine(self.data[family][label], self.vectors[family][label])

    @staticmethod
    def measure(row, method, seed, reuse, nrows):
        counts = base.tables(row, method, seed, reuse, nrows)
        _, variants = seed
        parent = variants[METHODS[method][1]+"late"]
        counts.update(vector(row, variants[method], parent))
        return counts


def paired_late(args, campaign):
    """Compare each vector peak with the matching physical Late trial, including direct maps."""
    previous = base.SeedCampaign()
    base.audit(args.late, args.baseline, previous, manifest=args.late_manifest)

    def open_grid(root, source, checksum):
        return base.role_worker.load(root, source.source, source.binary, source.methods,
                                     ("either",), source.data["panels"], checksum)

    new = open_grid(args.results, campaign, args.manifest)
    old = open_grid(args.late, previous, args.late_manifest)
    result = {}
    for method, (_, policy) in METHODS.items():
        stats = Counter()
        for label in campaign.data["panels"]:
            for slot in range(len(base.ORDER)):
                path = new / method / "either" / label / str(slot)
                control = old / (policy+"late") / "either" / label / str(slot)
                a, b = base.read(path / "stdout"), base.read(control / "stdout")
                require(a["search"] == b["search"] and a["residual"] == b["residual"],
                        "different schedule under Late")
                for key in ("peak_bytes", "peak_capacity_bytes", "meeting_probes", "payment_probes",
                            "transient"):
                    if key == "transient":
                        x, y = a["vector"][key], b["tables"]["peak_capacity_bytes"]
                    else:
                        x, y = a["tables"][key], b["tables"][key]
                    stats[key + ("_less" if x < y else "_more" if x > y else "_equal")] += 1
                stats["verified"] += 1
        result[method] = stats
    return result


def extra(parser):
    parser.add_argument("--late", type=Path, help="optional complete G12 comparison")
    parser.add_argument("--late-manifest", help="checksum for the compressed G12 index")


if __name__ == "__main__":
    opts = base.role_worker.options(__doc__, extra)
    require(opts.late or not opts.late_manifest, "missing G12 archive")
    grid = VectorCampaign()
    report = base.run(grid, opts)
    if opts.late:
        require(not opts.partial, "compare only complete G13 campaigns")
        report["versus_late"] = paired_late(opts, grid)
    print(json.dumps(report, sort_keys=True, indent=2))
