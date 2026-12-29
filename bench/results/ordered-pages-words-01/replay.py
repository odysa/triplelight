"""Replay one frozen five-treatment ordered-page study, offline.

The inputs are normalized caller receipts and matched clocks. No database
engine, network service, sampler, package install or working checkout is used.
"""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
from itertools import product
import json
import math
from pathlib import Path
import re
from statistics import median
import sys
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "measurements"
SEAL = "7bb02cbfc270c8a841a768a2323b652c6b5bf82fda93788fc4be68d1c9a37825"
ANSWERS = "eb1706e9cfbf84868875c5ca95741dad1a31bc2b392d8a74df77c7ec1c1d7792"
SELECTION = "f3b38690b1e9411d5a187099bd50c6b860c8105d460c582f7594e3c346c9dbe5"
PANELS = {"random": 320, "stress": 160, "deep": 160}
APIS = ("rust", "http")
ARMS = "ACWDS"
PAIRS = "WC DW DC SC WS DS CA SA WA DA".split()
COHORTS = ("all", "defer_eligible", "transpose")
BLOCKS = range(10)
SWEEPS = range(2)


def check(ok, *why):
    if not ok:
        raise ValueError(" ".join(map(str, why)))


def digest(data):
    return sha256(data).hexdigest()


def geometric(values):
    values = list(values)
    check(values and min(values) > 0, "invalid ratio")
    return math.exp(math.fsum(map(math.log, values)) / len(values))


def quantiles(values):
    ordered = sorted(values)
    return [ordered[(q * len(values) - 1) // 100] for q in (50, 95, 99)]


def table(name):
    with (DATA / (name + ".tsv")).open(encoding="ascii", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t", strict=True)
        check(len(set(reader.fieldnames)) == len(reader.fieldnames), "header", name)
        for row in reader:
            check(None not in row and None not in row.values(), "row shape", name)
            yield row


def authenticate(require_source):
    manifest = (DATA / "SHA256SUMS").read_bytes()
    check(digest(manifest) == SEAL, "measurement manifest changed")
    for line in manifest.decode("ascii").splitlines():
        expected, member = line.split("  ", 1)
        path = DATA / member
        check(path.parent == DATA and path.is_file() and not path.is_symlink()
              and digest(path.read_bytes()) == expected, "measurement changed", member)
    answers = (DATA / "answers.tsv").read_bytes()
    check(digest(answers) == ANSWERS, "answer commitment")
    selected = ["panel\thalf\taction\toffset\tmapped\tmax_scans\n"]
    for r in table("requests"):
        if r["form"] == "t":
            fields = (r["panel"], str(int(r["ordinal"]) // 160), r["action"], r["offset"],
                      r["mapped"] or "0", r["historical_seek_scans"] if r["panel"] == "stress" else "-")
            selected.append("\t".join(fields) + "\n")
    selection = "".join(selected).encode("ascii")
    check(digest(selection) == SELECTION, "independent page selection commitment")
    source = ROOT / "source"
    if source.exists() or require_source:
        check(source.is_dir() and all((source / name).is_file() and not (source / name).is_symlink()
                                    for name in ("answers.tsv", "selection.tsv")),
              "independent source tables are missing or invalid")
        check((source / "answers.tsv").read_bytes() == answers, "source answer mismatch")
        check((source / "selection.tsv").read_bytes() == selection, "source selection mismatch")
        return True
    return False


class Request(NamedTuple):
    ordinal: int
    action: int
    form: str
    rank: int
    draw: str
    offset: int
    cells: int
    span: int
    direct: bool
    mapped: int


def read_requests():
    requests = defaultdict(list)
    common, starts = {}, {}
    positions = ((p, i) for p, n in PANELS.items() for i in range(n))
    for (p, i), row in zip(positions, table("requests"), strict=True):
        action, f = divmod(i % 160, 4)
        draw = ("random1" if i < 160 else "random2") if p == "random" else p
        check(row["panel"] == p and int(row["ordinal"]) == i and
              int(row["action"]) == action and row["form"] == "tirs"[f]
              and row["draw"] == draw, "request", p, i)
        n, k, off, rank, span = (int(row[c]) for c in
            ("full_rows", "matched_cells", "offset", "schedule_rank", "goal_span"))
        direct = row["direct"] == "1"
        h = int(row["mapped"] or 0)
        check((32 <= h <= n if direct else row["direct"] == "0" and h == 0 and span == 122)
              and direct == (action != 25) and 1 <= k <= n and 0 <= off <= n - 32, "work bounds", p, i)
        identity = n, k, rank, span, direct
        check(common.setdefault(action, identity) == identity, "action mismatch", action)
        check(starts.setdefault((action, draw), (off, h)) == (off, h), "form mismatch")
        if p == "deep":
            check(off == n - 32, "deep offset")
        requests[p].append(Request(i, action, row["form"], rank, draw, off, k, span, direct, h))
    check(sorted(v[2] for v in common.values()) == list(range(40)), "rank permutation")
    check(sum(v[4] for v in common.values()) == 39, "deferred cohort")
    for a in range(40):
        check(starts[a, "random1"][0] != starts[a, "random2"][0], "draw replacement")
    return requests


def schedule(api, block):
    order = "".join(ARMS[(block // 2 + i) % 5] for i in (0, 1, 4, 2, 3))
    if (api == "http") != bool(block % 2):
        order = order[::-1]
    return order


def roster(requests, block):
    """Action rotation and form permutations are common to both APIs."""
    by_rank = {q.rank: q.action for q in requests}
    pair = block // 2
    pages = len(requests) // 160
    for half in range(pages):
        for i in range(40):
            rank = (i + 8 * pair) % 40
            draw = (rank + pair + half) % pages
            for f in ("tisr", "irts", "rsit", "stri")[(rank + pair) % 4]:
                yield requests[160 * draw + 4 * by_rank[rank] + "tirs".index(f)]


def fingerprint(row):
    body, typed = row["body_sha256"], row["typed_sha256"]
    check(row["rows"] == "32" and row["body_bytes"] == "6373" and
          all(re.fullmatch("[a-f0-9]{64}", v) for v in (body, typed)), "receipt format")
    return body, typed


def read_answers():
    expected = {}
    keys = ((p, i) for p, n in PANELS.items() for i in range(n))
    for (p, i), row in zip(keys, table("answers"), strict=True):
        check(row["panel"] == p and int(row["ordinal"]) == i, "answer identity")
        expected[p, i] = fingerprint(row)
        check(expected[p, i] == expected[p, i - i % 4], "form answers differ", p, i)
    receipts = []
    for i, row in enumerate(table("receipts")):
        api = row["api"]
        check(api in APIS and int(row["receipt"]) == i and row["status"] == "ok",
              "receipt identity")
        transport = (row["native_rows"], row["http_status"], row["media"])
        want = ("32", "", "") if api == "rust" else ("", "200", "application/sparql-results+json")
        check(transport == want, "transport mismatch", i)
        receipts.append((api, fingerprint(row)))
    check(len(set(receipts)) == len(receipts), "non-unique receipt dictionary")
    return expected, receipts


def check_group(row, p, api, sweep, pos, q, expected, receipts, used):
    check((row["panel"], row["api"], int(row["sweep"]), int(row["position"]), int(row["ordinal"]))
          == (p, api, sweep, pos, q.ordinal), "assigned request mismatch", p, api, sweep, pos)
    for arm in ARMS:
        ref = int(row[arm + "_receipt"])
        check(0 <= ref < len(receipts) and receipts[ref] == (api, expected[p, q.ordinal]),
              "response mismatch", p, api, sweep, pos, arm)
        used.add(ref)


def diagnostics(requests, expected, receipts, used):
    rows = iter(table("diagnostics"))
    for p, api in product(PANELS, APIS):
        counts = Counter()
        for s, q in product(SWEEPS, requests[p]):
            row = next(rows)
            check_group(row, p, api, s, q.ordinal, q, expected, receipts, used)
            observed = [row[m + "_observed"] for m in ARMS]
            branch = "defer" if q.direct else "transpose"
            check(observed == ["ordinary", "clip", "wire", branch, "clip"],
                  "activation mismatch", p, api, s, q.ordinal)
            check(int(row["D_goal_span"]) == q.span and int(row["D_mapped"] or 0) == q.mapped,
                  "deferred work mismatch")
            counts[branch] += 1
            if q.direct:
                counts["mapped_bits"] += q.mapped
                counts["eager_equivalent"] += q.cells
        yield dict(panel=p, api=api, verified_calls=2 * len(requests[p]) * len(ARMS), **counts)
    check(next(rows, None) is None, "extra diagnostic observations")


class Sample(NamedTuple):
    request: Request
    clocks: dict
    drop: dict


def read_samples(requests, expected, receipts, used):
    groups = {}
    rows = iter(table("timings"))
    for p, b, api, s in product(PANELS, BLOCKS, APIS, SWEEPS):
        items = []
        for i, q in enumerate(roster(requests[p], b)):
            row = next(rows)
            check_group(row, p, api, s, i, q, expected, receipts, used)
            check(int(row["block"]) == b, "block mismatch")
            times = {m: int(row[m + "_ns"]) for m in ARMS}
            drops = {m: int(row[m + "_drop_ns"]) for m in ARMS}
            check(min(times.values()) > 0 and min(drops.values()) >= 0 and
                  (api != "http" or sum(drops.values()) == 0), "clock bounds")
            items.append(Sample(q, times, drops))
        check(len(items) == len({v.request.ordinal for v in items}) == PANELS[p], "roster")
        groups[p, api, s, b] = items
    check(next(rows, None) is None, "extra timing observations")
    check(used == set(range(len(receipts))), "unused receipt entry")
    return groups


def session_summary(groups):
    by = defaultdict(list)
    iterator = product(PANELS, BLOCKS, APIS, ARMS)
    for (p, b, api, m), row in zip(iterator, table("sessions"), strict=True):
        pos = schedule(api, b).index(m)
        check((row["panel"], int(row["block"]), row["api"], row["arm"], int(row["position"])) ==
              (p, b, api, m, pos), "session identity")
        samples = groups[p, api, 0, b] + groups[p, api, 1, b]
        service = sum(u.clocks[m] for u in samples)
        drop = sum(u.drop[m] for u in samples)
        wall = int(row["harness_ns"])
        check(len(samples) == int(row["calls"]) and int(row["service_ns"]) == service and
              int(row["drop_ns"]) == drop and int(row["first_ns"]) == samples[0].clocks[m] and
              service + drop <= wall <= int(row["wrapper_ns"]) and int(row["peak_bytes"]) > 0 and
              0 < int(row["readiness_ns"]) <= wall,
              "session counters", p, b, api, m)
        by[p, api, m].append(row)
    for (p, api, m), rows in by.items():
        def values(name):
            return [int(r[name]) for r in rows]
        n = sum(values("calls"))
        yield dict(panel=p, api=api, arm=m, calls=n, service_ns=sum(values("service_ns")),
                   wall_ns=sum(values("harness_ns")), wrapper_ns=sum(values("wrapper_ns")),
                   drop_ns=sum(values("drop_ns")), wall_qps=n * 1e9 / sum(values("harness_ns")),
                   first_median_ns=median(values("first_ns")),
                   wall_median_ns=median(values("harness_ns")),
                   readiness_median_ns=median(values("readiness_ns")),
                   peak_median_bytes=median(values("peak_bytes")), peak_max_bytes=max(values("peak_bytes")))


def endpoints(groups):
    for p, api, m, s in product(PANELS, APIS, ARMS, SWEEPS):
        samples = [x for b in BLOCKS for x in groups[p, api, s, b]]
        ns = [x.clocks[m] for x in samples]
        p50, p95, p99 = quantiles(ns)
        yield dict(panel=p, api=api, mode=m, sweep=s, calls=len(ns), sum_ns=sum(ns),
                   qps=len(ns) * 1e9 / sum(ns), drop_ns=sum(x.drop[m] for x in samples),
                   p50=p50, p95=p95, p99=p99, max_ns=max(ns))


def action_totals(samples, x, y, plus_drop=False):
    totals = defaultdict(lambda: [0, 0])
    for u in samples:
        amounts = totals[u.request.action]
        amounts[0] += u.clocks[x] + (u.drop[x] if plus_drop else 0)
        amounts[1] += u.clocks[y] + (u.drop[y] if plus_drop else 0)
    return dict(totals)


def estimates(totals):
    return (geometric(a / b for a, b in totals.values()),
            sum(a for a, _ in totals.values()) / sum(b for _, b in totals.values()))


def summary(samples, pair, block, api):
    x, y = pair
    totals = action_totals(samples, x, y)
    a, b = [[u.clocks[m] for u in samples] for m in pair]
    p50, p95, p99 = [i / j for i, j in zip(quantiles(a), quantiles(b))]
    ea, suite = estimates(totals)
    order = schedule(api, block)
    i, j = order.index(x), order.index(y)
    return dict(block=block, order=order, lead=APIS[block % 2], ea=ea, suite=suite,
                p50=p50, p95=p95, p99=p99, x_ns=sum(a), y_ns=sum(b), calls=len(a),
                actions=len(totals), action_losses=sum(u > v for u, v in totals.values()),
                action_ties=sum(u == v for u, v in totals.values()),
                losses=sum(u > v for u, v in zip(a, b)), ties=sum(u == v for u, v in zip(a, b)),
                x_first=i < j, between=min(i, j) < order.index("A") < max(i, j))


def mirrors(rows):
    for j in range(5):
        left, right = rows[2*j:2*j+2]
        check(left["order"] == right["order"][::-1] and left["lead"] != right["lead"],
              "mirror order")
        a, b = left["ea"], right["ea"]
        yield dict(mirror=j, even_ea=a, odd_ea=b, paired_ea=geometric([a, b]),
                   omitted_ea=geometric(r["ea"] for r in rows if r["block"] // 2 != j),
                   paired_suite=geometric([left["suite"], right["suite"]]),
                   paired_p99=geometric([left["p99"], right["p99"]]))


def effects(rows, matched, api):
    def values(name):
        return [r[name] for r in rows]
    def subset(test):
        group = [r["ea"] for r in rows if test(r)]
        return geometric(group) if group else None
    ea = values("ea")
    between = sum(values("between"))
    return dict(
        ea=geometric(ea), suite=geometric(values("suite")),
        p50=geometric(values("p50")), p95=geometric(values("p95")), p99=geometric(values("p99")),
        ea_min=min(ea), ea_max=max(ea), ea_block_losses=sum(v > 1 for v in ea),
        ea_block_ties=ea.count(1), suite_block_losses=sum(v > 1 for v in values("suite")),
        action_losses=sum(values("action_losses")), action_ties=sum(values("action_ties")),
        paired_action_blocks=sum(values("actions")), paired_calls=sum(values("calls")),
        paired_call_losses=sum(values("losses")), paired_call_ties=sum(values("ties")),
        p99_losses=sum(v > 1 for v in values("p99")), p99_worst=max(values("p99")),
        x_first=subset(lambda r: r["x_first"]), y_first=subset(lambda r: not r["x_first"]),
        api_first=subset(lambda r: r["lead"] == api), api_second=subset(lambda r: r["lead"] != api),
        early=subset(lambda r: r["block"] < 5), late=subset(lambda r: r["block"] >= 5),
        A_between_n=between, A_between_ea=subset(lambda r: r["between"]),
        A_outside_ea=subset(lambda r: not r["between"]) if between else None,
        mirrors_lower=sum(t["paired_ea"] < 1 for t in matched),
        mirrors_opposed=sum((t["even_ea"] - 1) * (t["odd_ea"] - 1) < 0 for t in matched),
        omit_min=min(t["omitted_ea"] for t in matched),
        omit_max=max(t["omitted_ea"] for t in matched))


def controls(blocks, x, y, api):
    def ratios(group, drop=False):
        per_block = [estimates(action_totals(values, x, y, drop)) for values in group]
        return tuple(geometric(v) for v in zip(*per_block))

    result = dict(ea=ratios(blocks)[0])
    for name, cut in (("exclude_sweep_first", 1), ("exclude_sweep_first_quartet", 4)):
        result[name], result[name + "_suite"] = ratios([values[cut:] for values in blocks])
    for form in "irst":
        name = "form=" + form
        group = [[u for u in values if u.request.form == form] for values in blocks]
        result[name], result[name + "_suite"] = ratios(group)
    result["plus_drop_equal_action_geo"], result["plus_drop_suite"] = (
        ratios(blocks, True) if api == "rust" else (None, None))
    return result


def sham(comparisons):
    """Exact limits from independent per-block choices of the two clip labels."""
    lower = [min(a, b) for a, b in comparisons]
    upper = [max(a, b) for a, b in comparisons]
    # Against all-C, exactly five switches to S add five log differences.
    differences = sorted(math.log(b / a) for a, b in comparisons)
    base = math.fsum(math.log(a) for a, _ in comparisons)
    def delete_pair(values, extremum):
        return extremum(geometric(values[:2*j] + values[2*j+2:]) for j in range(5))
    return dict(assignments=2**10, balanced_assignments=math.comb(10, 5),
                any_min=geometric(lower), any_max=geometric(upper),
                balanced_min=math.exp((base + math.fsum(differences[:5])) / 10),
                balanced_max=math.exp((base + math.fsum(differences[5:])) / 10),
                lower_than_both=sum(v < 1 for v in upper), higher_than_both=sum(v > 1 for v in lower),
                strict_crossings=sum(a < 1 < b for a, b in zip(lower, upper)),
                min_after_deleting_mirror=delete_pair(lower, min),
                max_after_deleting_mirror=delete_pair(upper, max))


def losses(blocks, pair):
    x, y = pair
    for b, samples in enumerate(blocks):
        for i, u in enumerate(samples):
            a, c = u.clocks[x], u.clocks[y]
            if a > c:
                q = u.request
                yield dict(block=b, position=i, ordinal=q.ordinal, x_ns=a, y_ns=c, extra_ns=a - c,
                           action=q.action, form=q.form, draw=q.draw, offset=q.offset, cells=q.cells,
                           D_expected="defer" if q.direct else "transpose",
                           predicted_mapped=q.mapped if q.direct else None)


def loss_commitment(rows):
    h = sha256()
    for row in rows:
        values = [row[k] for k in ("block", "position", "ordinal", "x_ns", "y_ns", "extra_ns")]
        h.update(("\t".join(map(str, values)) + "\n").encode("ascii"))
    extra = [r["extra_ns"] for r in rows]
    return dict(count=len(extra), total_extra_ns=sum(extra), max_extra_ns=max(extra, default=0),
                sha256=h.hexdigest())


def action_summary(blocks, pair):
    per_block = [action_totals(samples, *pair) for samples in blocks]
    for a in range(40):
        ratios = [t[a][0] / t[a][1] for t in per_block]
        yield dict(action=a, ea=geometric(ratios), blocks_lost=sum(v > 1 for v in ratios),
                   blocks_tied=ratios.count(1), minimum=min(ratios), maximum=max(ratios))


def analyze(groups):
    result = defaultdict(list)
    result["endpoints"] = list(endpoints(groups))
    result["processes"] = list(session_summary(groups))
    for p, api, s in product(PANELS, APIS, SWEEPS):
        blocks = [groups[p, api, s, b] for b in BLOCKS]
        subsets = {"all": blocks}
        for label, direct in (("defer_eligible", True), ("transpose", False)):
            subsets[label] = [[u for u in values if u.request.direct == direct] for values in blocks]
        ea = {}
        for pair in PAIRS:
            key = dict(panel=p, api=api, sweep=s, xy=pair)
            slower = list(losses(blocks, pair))
            result["losses"].append(dict(**key, **loss_commitment(slower)))
            result["slower_calls"].extend(dict(**key, **r) for r in slower)
            result["controls"].append(dict(**key, **controls(blocks, *pair, api)))
            result["actions"].extend(dict(**key, **r) for r in action_summary(blocks, pair))
            for draw in sorted({u.request.draw for u in blocks[0]}):
                strata = [[u for u in values if u.request.draw == draw] for values in blocks]
                estimates_by_draw = [estimates(action_totals(g, *pair)) for g in strata]
                result["draws"].append(dict(**key, draw=draw,
                    ea=geometric(a for a, _ in estimates_by_draw),
                    suite=geometric(b for _, b in estimates_by_draw)))
            for cohort, selected in subsets.items():
                ident = dict(**key, cohort=cohort)
                rows = [summary(values, pair, b, api) for b, values in enumerate(selected)]
                matched = list(mirrors(rows))
                metric = effects(rows, matched, api)
                ea[pair, cohort] = [r["ea"] for r in rows]
                if cohort == "all":
                    check(metric["paired_call_losses"] == len(slower), "pair losses")
                result["effects"].append(dict(**ident, **metric))
                result["blocks"].extend(dict(**ident, **r) for r in rows)
                result["mirrors"].extend(dict(**ident, **r) for r in matched)
        for arm, cohort in product("WD", COHORTS):
            comparisons = list(zip(ea[arm + "C", cohort], ea[arm + "S", cohort], strict=True))
            result["sham"].append(dict(panel=p, api=api, sweep=s, mode=arm,
                                       cohort=cohort, **sham(comparisons)))
    return result


def compare(name, observed):
    for i, (row, expected) in enumerate(zip(observed, table("reference_" + name), strict=True)):
        check(row.keys() == expected.keys(), "column mismatch", name)
        for field, value in row.items():
            if isinstance(value, float):
                ok = math.isclose(value, float(expected[field]), rel_tol=1e-10)
            else:
                ok = expected[field] == ("" if value is None else str(value))
            check(ok, "reference mismatch", name, i, field)


def run(require_source=False):
    linked = authenticate(require_source)
    requests = read_requests()
    expected, receipts = read_answers()
    used = set()
    activation = list(diagnostics(requests, expected, receipts, used))
    groups = read_samples(requests, expected, receipts, used)
    results = analyze(groups)
    results["activation"] = activation
    for name in ("endpoints", "effects", "controls", "sham", "losses"):
        compare(name, results[name])
    admitted = json.loads((DATA / "admission.json").read_bytes())
    check(admitted["format"] == "ordered-pages-words-01" and
          all(admitted[k] is True for k in ("same_boot", "same_build", "same_store")),
          "admission conditions")
    for (p, n), stage in zip(PANELS.items(), admitted["panels"], strict=True):
        lost = sum(t["count"] for t in results["losses"] if t["panel"] == p)
        check(stage == dict(panel=p, diagnostic_calls=20*n, timed_calls=200*n, assigned=220*n,
                            verified=220*n, query_failures=0, unlaunched=0, timeouts=0,
                            comparison_losses=lost, admitted=True), "admission census", p)
    return results, linked


def export(root, results):
    for protected in (DATA, ROOT / "source"):
        check(not root.resolve().is_relative_to(protected), "choose a fresh output directory")
    root.mkdir(mode=0o700)
    for name, rows in results.items():
        with (root / (name + ".tsv")).open("x", encoding="ascii", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--require-source", action="store_true",
                        help="Require independent answer and page selection tables.")
    parser.add_argument("--out", type=Path, help="Expand all diagnostics and slower calls to a new directory.")
    args = parser.parse_args()
    results, linked = run(args.require_source)
    if args.out is not None:
        export(args.out, results)
    print("panel\tapi\tsweep\tW/C\tD/W\tD/C\tS/C")
    for p, api, s in product(PANELS, APIS, SWEEPS):
        ratios = [f"{r['ea']:.4f}" for r in results["effects"] if
                  (r["panel"], r["api"], r["sweep"], r["cohort"]) == (p, api, s, "all")
                  and r["xy"] in PAIRS[:4]]
        print(p, api, s, *ratios, sep="\t")
    print(json.dumps(dict(timed_receipts=sum(r["calls"] for r in results["endpoints"]),
                          diagnostic_receipts=sum(r["verified_calls"] for r in results["activation"]),
                          compared_effects=len(results["effects"]),
                          slower_pairs=len(results["slower_calls"]),
                          separate_source_tables_matched=linked), sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Replay rejected", type(exc).__name__, str(exc)[:200], file=sys.stderr)
        raise SystemExit(1)
