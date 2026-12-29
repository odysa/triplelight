"""Generate the summary and SVG from verified request and diagnostic tables."""

import csv
from decimal import Decimal
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from frozen import HERE, require

API = {"ids": "Rust IDs", "http": "HTTP"}
PASSES = [(a, p) for a in API for p in ("first", "repeat")]
NAMES = {"EJ": "J", "EM": "M3"}
PANELS = ("nested", "ordinary")


def read(pair, name):
    with (HERE / pair / (name + ".tsv")).open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream, delimiter="\t")


def chart(tables):
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1220" height="566" viewBox="0 0 1220 566" '
        'role="img" aria-labelledby="title desc">',
        '<title id="title">Native time relative to E in two independent path crossovers</title>',
        '<desc id="desc">Blue leftward bars indicate shorter times. Orange rightward bars indicate '
        'longer times. J lost on repeat ordinary HTTP. M3 lost on repeat nested HTTP and both '
        'ordinary HTTP passes. Each row is a comparison with its own E control.</desc>',
        '<rect width="1220" height="566" rx="12" fill="#f3f7fa"/>',
        '<g font-family="system-ui, sans-serif">',
    ]

    def label(x, y, text, size=16, weight=500, anchor="middle", color="#16354b"):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                   f'text-anchor="{anchor}" fill="{color}">{text}</text>')

    def rect(x, y, w, h, ink):
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="2" fill="{ink}"/>')

    label(24, 38, "Path probe experiments", 25, 720, "start")
    label(1190, 38, "Native time change from E   /   eight paired blocks per row", 17, 540, "end")
    label(24, 117, "Candidate", 15, 650, "start")
    label(134, 117, "Interface", 15, 650, "start")
    panels = ((452, "Nested   ·   18 cases"), (930, "Ordinary   ·   11 cases"))
    for center, title in panels:
        label(center + 31, 80, title, 19, 680)
        for pct in (-15, -10, -5, 0, 5):
            label(center + pct * 11, 117, f"{pct}%", 14)
        label(center + 139, 117, "Change", 15, 650)
        label(center + 232, 117, "Losses", 15, 650)
    for i, (pair, name) in enumerate(NAMES.items()):
        y = 132 + i * 180
        rect(12, y, 1196, 172, "#ffffff" if i == 0 else "#e6eff5")
        label(62, y + 82, name, 25, 720)
        label(62, y + 106, "vs E", 15)
        for center, _ in panels:
            for pct in (-15, -10, -5, 0, 5):
                rect(center + pct * 11, y + 8, 1, 156, "#566e80" if pct == 0 else "#cddde8")
        for j, (api, phase) in enumerate(PASSES):
            mid = y + 26 + j * 40
            label(134, mid + 5, f"{API[api]}  {phase}", 15, 530, "start")
            for (center, _), profile in zip(panels, PANELS, strict=True):
                row = tables[pair, profile, api, phase, pair]
                change = Decimal(row["change_pct"])
                require(-15 < change < 7, "chart scale")
                ink = "#006986" if change < 0 else "#b54610"
                delta = change * 11
                rect(f"{center + min(delta, 0):.2f}", mid - 7, f"{abs(delta):.2f}", 14, ink)
                out.append(f'<circle cx="{center + delta:.2f}" cy="{mid}" r="3" fill="{ink}"/>')
                label(center + 177, mid + 5, f"{change:+.2f}%", 16, 650, "end", ink)
                label(center + 232, mid + 5, row["slower_cases"] + "/" + row["cases"])
    label(24, 517, "Blue means faster. Orange means slower. Losses count cases whose paired time increased.",
          16, 620, "start")
    label(24, 545, "Each study used its own E baseline. The first pass and repeat shared a worker. "
          "Background activity varied.", 15, 480, "start")
    return ("\n".join(out + ["</g>", "</svg>"]) + "\n").encode()


def tables():
    return {(pair, row["profile"], row["api"], row["pass"], row["ref"] + row["arm"]): row
            for pair in NAMES for row in read(pair, "contrasts")}


def activity(pair, profile):
    def rows(api):
        return {r["case"]: tuple(int(r[k]) for k in
                ("E_bucket_peak", "arm_bucket_peak", "E_edge_seeks", "arm_edge_seeks"))
                for r in read(pair, "probes") if r["profile"] == profile and r["api"] == api}

    entries = rows("ids")
    require(entries == rows("http"), "marker counts vary by API")
    target = 0 if pair == "EJ" else 2
    reduced = sum(v[target] > v[target + 1] for v in entries.values())
    peake, peakx, before, after = zip(*entries.values(), strict=True)
    return (len(entries), reduced, sum(n == 0 for n in peakx), max(peake), max(peakx),
            sum(before), sum(after))


def effects(pair, profile, api, phase):
    changes = [(int(r["arm_ns"]) - int(r["ref_ns"]), r["case"]) for r in read(pair, "cases")
               if (r["profile"], r["api"], r["pass"], r["ref"] + r["arm"])
               == (profile, api, phase, pair)]
    return sum(delta for delta, _ in changes), max(changes), min(changes)


def overview(rows):
    lines = [
        "# Probe experiments on positive paths",
        "",
        "Each study compares its candidate with E on one host. All times here use the registered "
        "native clock. Ratios above one favor the candidate. Positive changes mean longer times. "
        "Case, request and block losses use different denominators. See the [methods](README.md).",
        "",
        "![Paired time changes and slower cases](overview.svg)",
        "",
        "## Paired timings",
        "",
        "| Candidate | Panel | Interface | Pass | E/candidate | Change | Case losses | Request losses | Block losses |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for pair, name in NAMES.items():
        for profile in PANELS:
            for api, phase in PASSES:
                r = rows[pair, profile, api, phase, pair]
                lines.append(f"| {name} | {profile} | {API[api]} | {phase} | "
                             f"{Decimal(r['ref_over_arm_gm']):.4f}× | {Decimal(r['change_pct']):+.2f}% | "
                             f"{r['slower_cases']}/{r['cases']} | {r['slower_requests']}/{r['requests']} | "
                             f"{r['slower_blocks']}/8 |")
    lines.extend([
        "",
        "## Ordinary controls",
        "",
        "U and W disable the selector in the E and candidate builds respectively. U/E and "
        "W/candidate compare disabled with enabled within the same binary. U/W measures disabled "
        "drift across binaries. It cannot correct for background load or build effects.",
        "",
        "| Candidate | Interface | Pass | U/E | W/candidate | U/W | W time change vs U |",
        "|---|---|---|---:|---:|---:|---:|",
    ])
    for pair, name in NAMES.items():
        for api, phase in PASSES:
            controls = [rows[pair, "ordinary", api, phase, k] for k in ("UE", "W" + pair[1], "UW")]
            ratios = " | ".join(f"{Decimal(r['ref_over_arm_gm']):.4f}×" for r in controls)
            lines.append(f"| {name} | {API[api]} | {phase} | {ratios} | "
                         f"{Decimal(controls[-1]['change_pct']):+.2f}% |")
    lines.extend([
        "",
        "## Mechanism checks",
        "",
        "One diagnostic pass per interface. Both interfaces returned identical marker counts. "
        "Reduced counts refer to peak bucket traversal for J and edge seeks for M3. "
        "A peak of zero can occur in E too. Each edge total includes every matched direct pair, "
        "including untimed cases.",
        "",
        "| Candidate | Panel | Direct pairs | Reduced | Zero candidate peaks | Max peak E | Max peak candidate "
        "| E edge seeks | Candidate edge seeks |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for pair, name in NAMES.items():
        for profile in (*PANELS, "stress"):
            cells = " | ".join(f"{v:,}" for v in activity(pair, profile))
            lines.append(f"| {name} | {profile} | {cells} |")
    lines.extend([
        "",
        "## Which cases moved the totals?",
        "",
        "These descriptive differences sum the eight native measurements per case in nanoseconds, "
        "candidate minus E. Extreme contributions use differences of sums. The registered paired "
        "ratios use geometric means and can disagree in sign.",
        "",
        "| Candidate | Panel | Interface | Pass | Net ns | Largest increase | Δ ns | Largest decrease | Δ ns |",
        "|---|---|---|---|---:|---|---:|---|---:|",
    ])
    for pair, name in NAMES.items():
        for profile in PANELS:
            for api, phase in PASSES:
                total, (hi, worst), (lo, best) = effects(pair, profile, api, phase)
                require(hi > 0 > lo, "extreme labels")
                lines.append(f"| {name} | {profile} | {API[api]} | {phase} | {total:+,} | "
                             f"`{worst}` | {hi:+,} | `{best}` | {lo:+,} |")
    return ("\n".join(lines) + "\n").encode()


def build():
    values = tables()
    return {"overview.svg": chart(values), "RESULTS.md": overview(values)}


if __name__ == "__main__":
    for filename, expected in build().items():
        require((HERE / filename).read_bytes() == expected, "generated file " + filename)
    print("Both studies and their losses match the tables and chart")
