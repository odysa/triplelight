"""Verify physical seed trials directly from the sealed independent replay and GR controls."""

from collections import Counter
from itertools import product
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import role_capacity, role_reuse, role_seed, role_support, role_support_native as prior, role_worker
from .role_costs import require
from .role_prices import digest
from .role_support_native import fixed, paired_row, read, residual, without


SOURCE = "950a19fccfe770682009708ed74fa3f70d207843"
BINARY = "c1b0caf3c9bb506a0de3f8c777373264964015f721f5b1e324dc088ed5e91002"
SEALED = "236c6b2365dfcae97e8b53294b568a9a941ebc3d72461376f9eefe56de5d2c29"
METHODS = role_seed.VARIANTS[len(role_reuse.VARIANTS):]
POLICY = "Meeting"
ORDER = role_support.ORDER
JOBS = [[POLICY, mode] for mode in ORDER]


def ledger():
    raw = role_seed.PACKET.read_bytes()
    require(digest(raw) == SEALED and digest(role_support.LEDGER.read_bytes()) == prior.SEALED,
            "different forecast")
    data = json.loads(raw)
    role_seed.verify(data)
    return data


def tables(row, method, seed, reuse, nrows):
    """Charge the complete discovery state and bound the live direct set separately."""
    common, variants = seed
    price = variants[method]
    parent = variants["minimum" if method.startswith("min") else "epoch"]
    t = row["tables"]
    require(t.keys() == {"inserted", "decreased", "peak_bytes", "peak_capacity_bytes",
                         "payment_probes", "meeting_probes"} and
            all(type(v) is int and v >= 0 for v in t.values()), "unexpected table counters")
    require(t["inserted"] == common["canonical"] + common["exceptions"] == reuse["first"]
            and t["decreased"] == reuse["decreases"], "wrong discovery or decrease count")
    paid = row["residual"]["prepaid_pairs"]
    probes = t["payment_probes"]
    require(paid <= probes <= nrows * sum(row["residual"]["releases"]) and (paid or not probes),
            "unjustified reverse probe")
    inferred = method.startswith("epoch") and (
        row["arm"] == "joint-fibers" or row["projection"] == "Raw")
    require(inferred or probes == paid, "extra direct probe")
    peak = row["search"]["peak_records"]
    occupied = t["peak_bytes"]
    capacity = t["peak_capacity_bytes"]
    require(peak == price["peak"] <= parent["peak"], "record prediction")
    require(occupied == price["bytes"] >= price["discovery_bytes"], "occupied price")
    require(occupied <= capacity and price["capacity_low"] <= capacity <= price["capacity_high"],
            (method, "capacity", capacity, price))
    single = variants[method.removesuffix("split") + "seed"] if method.endswith("split") else price
    return Counter(verified=1, lower_records=int(peak < parent["peak"]),
                   lower_bytes=int(occupied < parent["bytes"]),
                   capacity_nonideal=int(capacity != price["capacity_ideal"]),
                   capacity_exact=int(price["capacity_low"] == price["capacity_high"]),
                   higher_discovery_capacity=int(price["discovery_capacity"] >
                                                 single["discovery_capacity"]),
                   payment_probes=probes, prepaid=paid, returns=common["returns"],
                   aliases=common["aliases"], decreases=t["decreased"])


class SeedCampaign:
    """Bind one release and its frozen method grid to the common physical audit."""

    source, binary, methods = SOURCE, BINARY, METHODS
    kind, fields = "seed", ()
    measure = staticmethod(tables)

    def __init__(self):
        self.data = ledger()

    def prices(self, family, label):
        return role_seed.decode(self.data[family][label])


def check_plan(new, old, method, binary):
    require(old["timeout"] == 180 and old["jobs"][:len(ORDER)] == JOBS and
            new["pins"]["binary"]["sha256"] == binary and
            old["pins"]["binary"]["sha256"] == prior.BINARY and
            without(new["pins"], "binary") == without(old["pins"], "binary") and
            without(new, "pins") == dict(without(old, "pins"), jobs=JOBS, timeout=420,
                                         flags=dict(old["flags"], reuse=method)),
            "campaign image, request, options or worker differ")


def contrast(current, baseline):
    checks = Counter()
    for key in ("peak_bytes", "peak_capacity_bytes", "meeting_probes", "payment_probes"):
        count, before = current[key], baseline[key]
        for side, changed in (("higher", count > before), ("lower", count < before)):
            checks[f"{key}_{side}_than_seed"] += int(changed)
    return checks


def panel(folder, control, label, method, seed, support, reuse, partial, anchor, campaign):
    stats = Counter()
    if partial and not (folder / "plan.json").is_file():
        return stats
    check_plan(read(folder / "plan.json"), read(control / "plan.json"), method, campaign.binary)
    arm = label.split("-", 1)[0]
    for i, mode in enumerate(ORDER):
        source, previous = folder / str(i), control / str(i)
        if partial and not (source / "verdict.json").is_file():
            continue
        request = read(previous / "request.json")
        forecast = support[mode, POLICY]
        baseline = paired_row(previous, request, arm, forecast, "either")
        residual(baseline, forecast, "either")
        expected = dict(forecast, seed=seed[mode][1][method]["peak"])
        observed = paired_row(source, dict(request, reuse=method), arm, expected, "seed")
        require(observed["reuse"] == method and observed["residual"] == baseline["residual"]
                and without(fixed(observed), "tables", "reuse", *campaign.fields) == fixed(baseline),
                f"{source} changed traversal")
        stats.update(campaign.measure(observed, method, seed[mode], reuse[mode, POLICY],
                                      len(request["left"])))
        key = mode, method.startswith("epoch")
        values = observed["tables"]
        if method.endswith("seed"):
            anchor[key] = values
        if campaign.kind == "seed":
            stats.update(contrast(values, anchor[key]))
    return stats


def audit(root, old, campaign, partial=False, manifest=None):
    methods, labels = campaign.methods, campaign.data["panels"]
    root = role_worker.load(root, campaign.source, campaign.binary, methods, ("either",), labels,
                            manifest)
    old = prior.archive(old) if (old / "index.json").exists() else old
    previous = read(role_support.LEDGER)["panels"]
    predicted = read(role_reuse.PACKET)["panels"]
    totals = {tag: Counter() for tag in methods}
    for label in labels:
        support = role_support.parse("\n".join(previous[label]["lines"]))
        reuse = role_reuse.compare(predicted[label], support, label.startswith("joint-"))
        seed = campaign.prices("panels", label)
        anchor = {}
        for tag in methods:
            path = root / tag / "either" / label
            totals[tag].update(panel(path, old / "either" / label, label, tag, seed,
                                     support, reuse, partial, anchor, campaign))
    require(partial or all(t["verified"] == 156 for t in totals.values()), "incomplete main grid")
    return totals


def controls(kind, source, measured, campaign, compilers):
    """Regenerate candidate input prices directly from the two parent profilers."""
    old, reuse = compilers
    check = campaign.data["fixtures"][kind]
    for name in ("packet.json", "rows.bin", "prices.json"):
        raw = (source / name).read_bytes()
        require(measured["pins"][name] == dict(bytes=len(raw), sha256=digest(raw)), "input drift")
        if name != "prices.json":
            require(digest(raw) == check[name], "different stress fixture")
    packet = read(source / "packet.json")
    data = read(source / "prices.json")
    require(list(data) == ["joint", "role"], "different arm order")
    result = []
    for arm, sent in data.items():
        path = source / "rows.bin"
        support = role_support.parse(role_support.run(old, path, arm == "joint", packet))
        before = role_reuse.compare(role_reuse.execute(reuse, path, arm, packet),
                                    support, arm == "joint")
        seeds = campaign.prices("stress", arm + "-" + kind)
        expected = []
        for mode, (common, prices) in seeds.items():
            base = support[mode, POLICY]
            parent = before[mode, POLICY]
            require(all(common[k] == base[k] for k in role_seed.HEAD[:5])
                    and common["mass"] == packet["positive"], "stress replay changed")
            table = {k: prices[k] for k in campaign.methods}
            expected.append(dict(parent, policy=POLICY, projection=mode, expected=table,
                                 **{k: v["peak"] for k, v in table.items()}))
            result.append((arm, mode, base, parent, seeds[mode]))
        require(sent == expected, "published prices differ from independent replay")
    return packet, result


def admission(path, request, arm, size, variant, base, before, seed, short, canonical, campaign):
    actual = role_capacity.check_output(path)
    verdict = read(path / "verdict.json")
    cap = request["records"]
    require(read(path / "request.json") == request and actual["size"] == size and
            actual["schema"] == "fiber-reach-v2" and actual["arm"] == arm + "-fibers" and
            not actual["defer"] and all(actual[k] == request[k] for k in
                ("positions", "retire", "support", "projection", "policy", "reuse")),
            f"{path} wrong request or measurement arm")
    search = actual["search"]
    events = [base["forward"], base["reverse"]]
    starts = [base["f_starts"], base["r_starts"]]
    require(0 <= search["peak_records"] <= cap, "exceeded cap")
    if short:
        require(verdict == "refused" and actual["failure"] == "query-Budget"
                and "mass" not in actual, "unexpected one-short outcome")
        for k, limit in (("events", events), ("starts", starts)):
            require(all(0 <= value <= hi for value, hi in zip(search[k], limit, strict=True)),
                    f"{path} invalid incomplete work")
        return Counter(refused=1)
    require(verdict == "exact" and "failure" not in actual and actual["mass"] == str(base["mass"])
            and search["events"] == events and search["starts"] == starts
            and search["peak_records"] == cap and search["diagonal"] == "0"
            and search["rounds"] == max(events)
            and all(search[k] == base[k] for k in ("pairs", "meetings", "reuse")),
            f"{path} changed schedule or answer")
    residual(actual, base, "either")
    same = without(fixed(actual), "tables", "reuse", *campaign.fields), actual["residual"]
    key = arm, request["projection"]
    require(canonical.setdefault(key, same) == same, "different reader or release work")
    t = campaign.measure(actual, variant, seed, before, len(request["left"]))
    return t + Counter(exact=1)


def pressure(folder, source, campaign, programs):
    plan = read(folder / "plan.json")
    exact = 2 * len(ORDER) * len(campaign.methods)
    require(plan["schema"] == "role-capacity-v1" and plan["kind"] == campaign.kind
            and plan["jobs"] == 2 * exact and plan["timeout"] == 180
            and plan["settings"] == dict(TL_FIBER_GAP="bounded", TL_FIBER_WALK="both",
                                         TL_SUCCINCT_CUTS="span")
            and plan["pins"]["release"]["sha256"] == campaign.binary, "different run")
    packet, jobs = controls(folder.name, source, plan, campaign, programs)
    sizes = {}
    for arm in ("joint", "role"):
        build = role_capacity.check_output(folder / arm)
        image = read(folder / arm / "image.json")
        require(build["engine"] == arm + "-fibers" and build["input_rows"] == packet["rows"]
                and image["bytes"] == build["size"]["total"], "image mismatch")
        file = folder / (arm + ".img")
        if file.is_file():
            require(digest(file.read_bytes()) == image["sha256"], "image drift")
        sizes[arm] = build["size"]
    fixed_input = {k: packet[k] for k in ("predicate", "left", "right")}
    canonical, summary = {}, Counter()
    agenda = product(jobs, campaign.methods, (False, True))
    for i, ((arm, mode, base, parent, seed), tag, short) in enumerate(agenda):
        req = dict(fixed_input, policy=POLICY, projection=mode, reuse=tag, retire=True,
                   positions=True, support="either", mask_words=2**19, owner_keys=2**20,
                   records=seed[1][tag]["peak"] - int(short), star=False)
        summary.update(admission(folder / str(i), req, arm, sizes[arm], tag, base, parent,
                                 seed, short, canonical, campaign))
    require(len(canonical) == 12 and summary["exact"] == summary["refused"] == exact
            and read(folder / "counts.json") == dict(exact=exact, refused=exact), "incomplete caps")
    return summary


def stress(root, source, campaign, programs):
    require((root / "revision").read_text().strip() == campaign.source, "different stress revision")
    return {kind: pressure(root / kind, source / kind, campaign, programs)
            for kind in campaign.data["fixtures"]}


def run(campaign, args):
    totals = {"panels": audit(args.results, args.baseline, campaign, args.partial, args.manifest)}
    if args.stress:
        with TemporaryDirectory() as work:
            programs = Path(work) / "support", Path(work) / "reuse"
            subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C",
                            "overflow-checks=yes", role_support.SOURCES[0], "-o", programs[0]],
                           check=True)
            role_reuse.compile_profiler(programs[1])
            totals["stress"] = stress(*args.stress, campaign, programs)
    return totals


if __name__ == "__main__":
    print(json.dumps(run(SeedCampaign(), role_worker.options(__doc__)), sort_keys=True, indent=2))
