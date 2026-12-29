"""Replay the post hoc predecessor split against the sibling merge-request-01 packet."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import permutations
from pathlib import Path
from statistics import geometric_mean
import argparse
import csv
import io
import json
import math
import stat

BASE = Path(__file__).absolute().parent
SOURCE = BASE.parent / "merge-request-01"
PINS = {
    "calls.tsv": "46b02af565df014815bc46aebcfe9f6e3dce8fc18ec525b7e9043144ae867fc0",
    "pairs.tsv": "80fdad92396ec6d50a07193c799e6fc1984dc5dc6053f027f2bad84ac8c94ac8",
    "evidence/report.json": "5a3c3e2317ba5a4b929a8726dbf881aa870090b2e1ac47da5bf40cde6af7c7f3",
}
FILES = ("README.md", "RESULTS.md", "history.svg", "verify.py")
MODES = ("ids", "owned", "http")
LABEL = dict(zip("473", ("types4", "feature7", "types3")))
ARMS = "SUOF"
CONTRASTS = ("FO", "OU", "US", "FS", "OS", "FU")


def check(ok, label):
    if not ok:
        raise ValueError(label)


def read(root, name):
    allowed = PINS if root == SOURCE else (*FILES, "SHA256SUMS")
    check(root in (SOURCE, BASE) and name in allowed, "unexpected input path")
    for path in (root, (root/name).parent):
        check(stat.S_ISDIR(path.lstat().st_mode), "linked or invalid parent")
    f = root/name
    info = f.lstat()
    check(stat.S_ISREG(info.st_mode) and info.st_size < 1 << 20, "linked or invalid file")
    data = f.read_bytes()
    if root == SOURCE:
        check(sha256(data).hexdigest() == PINS[name], name + " changed")
    return data


def inputs():
    def tsv(name):
        return list(csv.DictReader(io.StringIO(read(SOURCE,name).decode()), delimiter="\t"))
    return json.loads(read(SOURCE,"evidence/report.json")), tsv("calls.tsv"), tsv("pairs.tsv")


def inventory():
    check(stat.S_ISDIR(BASE.lstat().st_mode), "linked packet")
    check({f.name for f in BASE.iterdir()} == {*FILES,"SHA256SUMS"}, "packet contents")
    actual = "".join(sha256(read(BASE,name)).hexdigest()+"  "+name+"\n" for name in FILES)
    check(actual.encode() == read(BASE,"SHA256SUMS"), "local checksums")


def roster():
    # The second pass starts in the same live process.
    orders = list(permutations("473"))
    for mode in MODES:
        for arm in ARMS:
            yield "before", -1, mode, arm, "473473"
    for block in range(12):
        pair, reverse = divmod(block, 2)
        api_order = list(permutations(range(3)))[pair]
        # Parity for permutations of 012.
        parity = [0, 1, 1, 0, 0, 1][pair]
        for api in api_order:
            arms = ("SUFO", "UOSF")[(api + parity) % 2]
            order = "".join(orders[(pair + 2 * api) % 6])
            for arm in (arms[::-1] if reverse else arms):
                yield "timed", block, MODES[api], arm, order * 2
    for mode in MODES[::-1]:
        for arm in ARMS[::-1]:
            yield "after", 12, mode, arm, "374374"


def expected(mode, arm, key):
    mode_name = {"F": "fence", "O": "off"}[arm]
    active = int(key in "47")
    accepted = arm == "F" and key == "4"
    declined = arm == "F" and key == "7"
    return dict(entry="json" if mode == "http" else "query", request=mode_name,
                effective=mode_name, status="ok", incomplete=0,
                route=("absent" if not active else "off" if arm == "O" else
                       "accepted" if accepted else "declined"),
                merges=active, pso=active, completed=active, accepted=6*accepted,
                declined=6*declined, considered=3443*accepted, selected=1091*accepted,
                skipped=2352*accepted, fence_hits=176*accepted)


def reconstruct(report, calls, pairs):
    check(report["valid"] is True and not report["drift"] and not report["recheck_failure"]
          and report["worker_slots"] == {"verified": 1008} and report["responses"] == {"ok": 1008},
          "unqualified audit")
    check((len(calls), len(pairs), len(report["routes"])) == (1008, 1296, 12), "coverage")
    markers = {entry["slot"]: entry for entry in report["routes"]}
    runs, answers, tested = defaultdict(dict), {}, {}
    jobs = list(roster())
    check(len(jobs) == 168, "schedule size")
    for slot, (job, w) in enumerate(zip(jobs, report["workers"], strict=True)):
        phase, block, mode, arm, order = job
        check((slot, phase, block, mode, arm, []) ==
              tuple(w[k] for k in ("slot", "phase", "block", "mode", "arm", "errors")), "worker")
        timed = phase == "timed"
        trace = arm in "OF" and not timed
        if trace:
            startup = expected(mode, arm, "x") if mode == "http" else None
            check(markers.pop(slot) == dict(slot=slot, startup=startup,
                  calls=[expected(mode, arm, k) for k in order]), "diagnostic")
        for i, k in enumerate(order):
            r = calls[6*slot + i]
            turn, pos = divmod(i, 3)
            check((int(r["slot"]), r["phase"], r["mode"], r["arm"], int(r["block"]),
                   int(r["turn"]), int(r["pos"]), r["case"], r["worker"], r["response"]) ==
                  (slot, phase, mode, arm, block, turn, pos, LABEL[k], "verified", "ok"), "call order")
            check(r["route"] == (expected(mode, arm, k)["route"] if trace else "-"), "marker")
            answer = (r["bag"], r["ordered"])
            check(answers.setdefault(k, answer) == answer and all(len(x) == 64 for x in answer), "answer")
            check(0 < int(r["ns"]) <= int(r["wall_ns"]) <= 13_000_000_000 and
                  r["credit_ns"] == (r["ns"] if timed else "-"), "clock")
            if timed:
                tested[mode, block, turn, LABEL[k], arm] = int(r["credit_ns"])
        if timed:
            rows = calls[6*slot:6*slot+6]
            runs[mode, block][arm] = (slot, order, [int(r["credit_ns"]) for r in rows])
    check(not markers and len(tested) == 864 and len(runs) == 36, "assignment")
    seen, published = set(), defaultdict(dict)
    for r in pairs:
        mode, turn, case, block = r["mode"], int(r["turn"]), r["case"], int(r["block"])
        ab = r["trial"] + r["control"]
        key = mode, turn, case, ab
        a, b = (tested[mode, block, turn, case, arm] for arm in ab)
        check(ab in CONTRASTS and (*key, block) not in seen and
              (int(r["trial_ns"]), int(r["control_ns"]), float(r["ratio"]), int(r["loss"])) ==
              (a, b, a / b, int(a > b)), "published pair")
        seen.add((*key, block))
        published[key][block] = a / b
    for record in report["contrasts"]:
        key = record["mode"], record["turn"], record["case"], record["trial"]+record["control"]
        ratios = [published[key][b] for b in range(12)]
        del published[key]
        check(ratios == record["ratios"] and
              math.isclose(geometric_mean(ratios), record["geometric_mean"], rel_tol=1e-12), "published cell")
    check(not published, "missing comparisons")
    return runs


def transitions(runs):
    for (mode, block), cells in runs.items():
        workers = [cells[a] for a in ARMS]
        order = workers[0][1]
        check(all(w[1] == order for w in workers) and order[:3] == order[3:], "matched sequence")
        times = [w[2] for w in workers]
        for i, case in enumerate(order):
            turn, pos = divmod(i, 3)
            prev = order[i-1] if i else "-"
            yield dict(api=mode, block=block, mirror=block//2, order=order[:3],
                       ordinal=i, turn=turn, position=pos,
                       predecessor=prev, current=case, boundary=int(i == 3),
                       **{a+"_slot": w[0] for a, w in zip(ARMS, workers, strict=True)},
                       **{a+"_ns": t[i] for a, t in zip(ARMS, times, strict=True)},
                       **{a+"_prev_ns": t[i-1] if i else None for a, t in zip(ARMS, times, strict=True)})


def render(rows):
    page = ['<svg xmlns="http://www.w3.org/2000/svg" width="1136" height="662" viewBox="0 0 1136 662" role="img" aria-labelledby="title desc">',
            '<title id="title">Fence versus off by immediate predecessor</title>',
            '<desc id="desc">All thirty matched feature7 calls directly after types4 are slower with fence. The thirty types3 calls after types4 are faster in twenty-eight comparisons. The panels use different scales.</desc>',
            '<rect width="1136" height="662" fill="#fff"/>',
            '<g font-family="system-ui, sans-serif" fill="#172938">']

    def label(x,y,s,size=13,strong=False,anchor="start"):
        page.append(f'<text x="{x:.1f}" y="{y}" text-anchor="{anchor}" font-size="{size}" font-weight="{650 if strong else 400}">{s}</text>')

    label(29,36,"The previous request changes the comparison",25,True)
    label(29,62,"BI11 synthetic panel  ·  Fence time / off time  ·  Higher than 1 means slower with fence  ·  Separate horizontal scales",15)
    for left, key, other, title, lo, hi, ticks in (
            (25,"7","3","feature7  ·  refused merge filter",.75,1.60,(.8,1,1.2,1.4,1.6)),
            (582,"3","7","types3  ·  no merge",.86,1.12,(.9,.95,1,1.05,1.1))):
        def pos(q):
            if not lo <= q <= hi:
                raise ValueError("out-of-domain ratio")
            return left+115+325*(q-lo)/(hi-lo)

        label(left,107,title,18,True)
        label(left+517,135,"Mean",12,True,"end")
        for tick in ticks:
            x=pos(tick)
            color="#456172" if tick==1 else "#e0e6ec"
            page.append(f'<path d="M{x:.2f} 147v374" stroke="{color}" stroke-width="1.5"/>')
            label(x,135,f"{tick:g}",12,tick==1,"middle")
        for i,(api,name) in enumerate((("ids","Rust IDs"),("owned","Rust owned"),("http","HTTP"))):
            y=164+i*126
            label(left,y,name,15,True)
            for j,prev in enumerate(("4",other,"-")):
                color="#006e75" if prev=="4" else "#7142a0" if prev==other else "#586b80"
                group=[r for r in rows if (r["current"],r["predecessor"],r["api"])==(key,prev,api)]
                if len(group)!=(4 if prev=="-" else 10):
                    raise ValueError("incorrect history")
                line=y+26+j*30
                text={"4":"after types4","3":"after types3","7":"after feature7","-":"first call"}[prev]
                label(left+5,line+4,text)
                vals=[]
                for k,r in enumerate(group):
                    q=int(r["F_ns"])/int(r["O_ns"])
                    vals.append(q)
                    fill=color if r["turn"]==1 else "#fff"
                    at=line+(-7 if r["turn"]==0 else 7)+(k%3-1)*2
                    page.append(f'<circle cx="{pos(q):.2f}" cy="{at}" r="3.1" fill="{fill}" stroke="{color}" stroke-width="1.4"><title>{name}, {text}, block {r["block"]}, pass {int(r["turn"])+1}, F/O {q:.5f}</title></circle>')
                avg=geometric_mean(vals)
                page.append(f'<path d="M{pos(avg):.2f} {line-5}l5 5 -5 5 -5 -5Z" stroke="white" fill="#172938"/>')
                label(left+517,line+4,f"{avg:.3f}",14,True,"end")
    page.append('<circle cx="34" cy="558" r="4" fill="white" stroke="#006e75" stroke-width="1.5"/><circle cx="173" cy="558" r="4" fill="#006e75"/><path d="M334 552l6 6 -6 6 -6 -6Z"/>')
    label(45,563,"First pass")
    label(184,563,"Second pass")
    label(348,563,"Geometric mean")
    label(549,563,"10 comparisons per predecessor, 4 per first-call row")
    label(29,604,"Each point matches a block and interface. At the pass boundary, the previous request is the last one in the same worker.",14)
    label(29,629,"Exploratory order split. Route evidence comes from separate diagnostics. No cache misses were measured in these timed calls.",14)
    page.append("</g></svg>")
    return ("\n".join(page)+"\n").encode()


def summary(group, ab="FO", scope="current"):
    def duration(r,a):
        if scope == "current":
            return r[a+"_ns"]
        if scope == "previous":
            return r[a+"_prev_ns"]
        return r[a+"_ns"] + r[a+"_prev_ns"]
    pairs = [(duration(r,ab[0]), duration(r,ab[1])) for r in group]
    ratio = geometric_mean(x/y for x,y in pairs)
    losses = sum(x>y for x,y in pairs)
    delta = sum(x-y for x,y in pairs) / 1e6
    return f"{ratio:.5f} ({losses})", f"{delta:+.3f}"


def results(rows, runs):
    lines = ["# Immediate predecessors in the recorded order", "",
             "Each ratio is the geometric mean of matched trial/control API times. "
             "Parentheses count losses for the numerator. A pair uses the ratio of two consecutive "
             "sums. See the [original comparisons](../merge-request-01/pairs.tsv) for every clock and loss.", "",
             "4 denotes types4, 7 denotes feature7 and 3 denotes types3. A dash indicates the first workload "
             "call in a process. Each row groups the current query by the immediately preceding query. "
             "The two passes share one process. Comparison windows can overlap.", "",
             "| Prior → current | n | Current F/O | Prior F/O | Pair F/O | Current U/S | Current O/U |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    groups = defaultdict(list)
    for r in rows:
        groups[r["predecessor"]+r["current"]].append(r)
    for edge, group in sorted(groups.items()):
        initial = edge.startswith("-")
        check(len(group) == (12 if initial else 30), "history size")
        a,b = edge
        views = [summary(group)[0]]
        views.extend("–" if initial else summary(group,scope=k)[0] for k in ("previous","pair"))
        views.extend(summary(group,k)[0] for k in ("US","OU"))
        lines.append(f"| {a} → {b} | {len(group)} | "+" | ".join(views)+" |")
    lines.extend(["", "## Consecutive 4 → 7 requests", "",
                  "F minus O sums the matched differences in milliseconds. Positive is slower with F. "
                  "The pass label belongs to 7. Subgroups overlap.", "",
                  "| Group | n | F/O on 4 | F/O on 7 | Pair F/O | F minus O on 4 | On 7 | Pair |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|"])
    edges = groups["47"]
    for edge, cohort in groups.items():
        if not edge.startswith("-"):
            check(len({(r["api"],r["block"]) for r in cohort}) == 18 and
                  len({(r["api"],r["mirror"]) for r in cohort}) == 9 and
                  sum(r["boundary"] for r in cohort) == 6, "worker reuse")
    splits = {m:[r for r in edges if r["api"]==m] for m in MODES}
    splits.update({"First pass":[r for r in edges if not r["turn"]],
                   "Second pass":[r for r in edges if r["turn"]],
                   "Within pass":[r for r in edges if not r["boundary"]],
                   "Across passes":[r for r in edges if r["boundary"]],
                   "F launched earlier":[r for r in edges if r["F_slot"]<r["O_slot"]],
                   "O launched earlier":[r for r in edges if r["F_slot"]>r["O_slot"]],
                   "All":edges})
    for label,group in splits.items():
        desc,delta = zip(*(summary(group,scope=k) for k in ("previous","current","pair")),strict=True)
        lines.append(f"| {label} | {len(group)} | "+" | ".join(desc+delta)+" |")
    lines.extend(["", "## Matched positions for feature7", "",
                  "Compare latency after 4 with latency after 3 within each arm. Each row has equal "
                  "representation by API and launch direction. Each API and ordinal has two blocks per "
                  "history. Histories occur in different blocks.", "",
                  "| Ordinal | n per history | F/O after 4 | F/O after 3 | S | U | O | F |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|"])
    for i in (1,2,3,4,5,"all"):
        def group(edge):
            g = [r for r in groups[edge] if i in (r["ordinal"],"all")]
            count = Counter((r["api"],r["ordinal"],r["F_slot"]<r["O_slot"]) for r in g)
            check(len(count) == (30 if i=="all" else 6) and set(count.values()) == {1}, "position")
            return g
        a,b = group("47"),group("37")
        def relative(arm):
            x,y = (geometric_mean(r[arm+"_ns"] for r in g) for g in (a,b))
            return f"{x/y:.5f}"
        lines.append(f"| {i} | {len(a)} | {summary(a)[0]} | {summary(b)[0]} | "
                     +" | ".join(map(relative,ARMS))+" |")
    lines.extend(["", "## Disjoint six-call workloads", "",
                  "Each worker contributes a single sum of six API durations, excluding startup and shutdown.", "",
                  "| API | Blocks | F/O | U/S | O/U |", "|---|---:|---:|---:|---:|"])
    for api in MODES:
        cohort = [{a+"_ns":sum(runs[api,b][a][2]) for a in ARMS} for b in range(12)]
        lines.append(f"| {api} | 12 | "+" | ".join(summary(cohort,ab)[0] for ab in ("FO","US","OU"))+" |")
    lines.extend(["", "## All 4 → 7 windows", "",
                  "Block, pass and position use zero-based indices. Order is the three-query permutation "
                  "repeated twice. Bold marks every joint loss. Each 7 lost individually.", "",
                  "| API | Block | Order | Pass of 7 | Position of 7 | 4 F/O | 7 F/O | Pair F/O |",
                  "|---|---:|---|---:|---:|---:|---:|---:|"])
    for r in edges:
        x,y = ((r[a+"_prev_ns"],r[a+"_ns"]) for a in "FO")
        val = f"{sum(x)/sum(y):.5f}"
        if sum(x)>sum(y):
            val = "**"+val+"**"
        lines.append(f'| {r["api"]} | {r["block"]} | {r["order"]} | {r["turn"]} | {r["position"]} '
                     f'| {x[0]/y[0]:.5f} | {x[1]/y[1]:.5f} | {val} |')
    return ("\n".join(lines)+"\n").encode()


def negative(data):
    from types import SimpleNamespace
    from unittest.mock import patch

    def reject(f):
        try:
            f()
        except ValueError:
            return
        raise ValueError("corruption accepted")
    report,calls,pairs = data
    for name in ("../calls.tsv", "/calls.tsv", "evidence/../calls.tsv", "other.tsv"):
        reject(lambda: read(SOURCE,name))
    original = Path.lstat
    for target in (SOURCE, SOURCE/"evidence", SOURCE/"evidence/report.json"):
        def linked(path):
            return SimpleNamespace(st_mode=stat.S_IFLNK) if path==target else original(path)
        with patch.object(Path,"lstat",linked):
            reject(lambda: read(SOURCE,"evidence/report.json"))
    with patch.object(Path,"read_bytes",return_value=b"changed"):
        reject(lambda: read(SOURCE,"calls.tsv"))
    for item,field,value in (
        (report,"valid",False), (report["routes"][0]["calls"][0],"route","declined"),
        (calls[72],"slot","13"), (calls[75],"turn","0"), (calls[74],"ordered","0"*64),
        (calls[72],"credit_ns","0"), (calls[73],"route","declined"), (calls[73],"response","timeout"),
        (pairs[0],"loss","1"), (pairs[0],"trial_ns","1"),
    ):
        with patch.dict(item,{field:value}):
            reject(lambda: reconstruct(*data))
    reject(lambda: reconstruct(report,calls[:-1],pairs))


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("--tests",action="store_true",help="exercise path and data rejections")
    opts = parser.parse_args()
    inventory()
    data = inputs()
    runs = reconstruct(*data)
    rows = list(transitions(runs))
    check(len(rows)==216 and sum(r["boundary"] for r in rows)==36, "chronology")
    check(results(rows,runs)==read(BASE,"RESULTS.md"), "tabulation")
    check(render(rows)==read(BASE,"history.svg"), "figure")
    if opts.tests:
        negative(data)
    print("Verified 1,008 calls, 1,296 pairs, 216 matched positions, the tables and the chart.")


if __name__ == "__main__":
    main()
