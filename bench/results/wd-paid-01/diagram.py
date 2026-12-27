"""Render only the 44 paired diagnostic assignments. Gate calls have different controls."""
from html import escape
from observations import ARMS, CASES, check


def note(trace):
    if trace["physical"]:
        event = trace["physical"][0]
        if event["axis"] == "chain":
            return f'{event["counters"]["work"]:,} work units per paid event'
        return "Empty-star proof" if event["mode"] == "1" else "Loop guard exhausted"
    if trace["batches"]:
        return "Fixed endpoint declined in A, B"
    names = {"closed-components": "Component closure plan", "anchored-chain": "Width marker only",
             "path-factor": "Path factor plan"}
    return names[next(iter(trace["plans"]))] if trace["plans"] else "No plan marker"


def diagram(rows, sessions):
    results = {(r["arm"], r["case"]): r for r in rows if r["arm"] != "gate"}
    check(len(results) == 44, "diagram denominator")
    parts, description = [], []
    ink, muted = "#122938", "#3b5362"
    title = "Two more answers with the metered chain"

    def text(x, y, body, size=16, bold=False, align="start", color=ink):
        parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{700 if bold else 400}" '
                     f'text-anchor="{align}" fill="{color}">{escape(body)}</text>')

    def box(x, y, width, height, color):
        parts.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="3" fill="{color}"/>')

    box(0, 0, 1120, 656, "#ffffff")
    text(24, 37, title, 28, True)
    text(24, 66, "Each tile shows one assignment on both interfaces. Embedded IDs and HTTP agreed on all 44 outcomes.",
         17, color=muted)
    text(24, 107, "WDBench case", 17, True)
    text(276, 107, "V3 rows", 16, True, "end")
    text(812, 107, "Evidence in B", 17, True)
    both = next(s for s in sessions if s["arm"] == "B" and s["mode"] == "ids")
    notes = [note(x["trace"]) for x in both["samples"]]
    for j, (arm, meaning) in enumerate(zip(ARMS[1:], ("Bound", "Both", "Neither", "Metered"), strict=True)):
        text(353 + 127 * j, 107, arm + " · " + meaning, 16, True, "middle")
    for i, case in enumerate(CASES):
        y = 121 + 39 * i
        n = results["B", case]["expected"]
        text(24, y + 23, case, 16, i in (5, 7, 9))
        text(276, y + 23, f"{n:,}", 16, False, "end")
        text(812, y + 23, notes[i], 15, color=muted)
        words = []
        for j, arm in enumerate(ARMS[1:]):
            r = results[arm, case]
            check(r["ids_outcome"] == r["http_outcome"], "two-mode status mismatch")
            if r["ids_outcome"] == "memory_limit":
                label, fill, color = "Memory", "#fbe5dc", "#8b2b14"
            elif r["evidence"] == "paid-pivots/Complete":
                label, fill, color = "Paid match", "#0d5666", "#ffffff"
            else:
                label, fill, color = "Match", "#e5f0f3", "#1f4152"
            box(294 + 127 * j, y, 119, 33, fill)
            text(353 + 127 * j, y + 22, label, 15, True, "middle", color)
            words.append(f"{arm} {label}")
        description.append(f"{case}, {n} rows. " + ", ".join(words) + ". " + notes[i] + ".")
    text(24, 579, "Matches per interface", 17, True)
    for j, arm in enumerate(ARMS[1:]):
        count = sum(results[arm, k]["ids_outcome"] == "ok" for k in CASES)
        text(353 + 127 * j, 579, f"{count} / 11", 18, True, "middle")
    text(24, 615, "Bound enables the bound-selection option. Metered attaches the chain to the existing query budget.",
         16, color=muted)
    text(24, 639, "Memory means a query-budget refusal. A paid match requires a checked answer and a completed chain event.",
         16, color=muted)
    return "\n".join([
        '<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="656" viewBox="0 0 1120 656" '
        'role="img" aria-labelledby="title desc">',
        f'<title id="title">{title}</title>',
        '<desc id="desc">Arm A selects bound planning. B requests both options. C requests neither. '
        'D requests metering. Both interfaces agree. Memory denotes a query budget refusal. '
        + escape(" ".join(description)) + '</desc>',
        '<g font-family="DejaVu Sans, Arial, sans-serif">', *parts, '</g>', '</svg>', ''
    ])
