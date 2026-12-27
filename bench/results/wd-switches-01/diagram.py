"""Draw the fixed two-interface panel. Fail if one summary would conceal different outcomes."""
from html import escape

from records import CASES, LIMITS, MODES, SWITCHES, require

INK = "#17324b"
BLUE = "#265692"
TEAL = "#006e62"
MUTED = "#465f73"


def draw(sessions, contrasts, effects):
    def cell(arm):
        return sessions["ids", arm]

    def transition(before, after):
        return next(t for t in contrasts if (t["mode"], t["before"], t["after"]) ==
                    ("ids", before, after))

    for (_, arm), s in sessions.items():
        require(all(s[k] == cell(arm)[k] for k in
                    ("attempts", "matches", "empty", "nonempty", "matched_rows", "memory_limit")),
                "different lane totals")
    for row in contrasts:
        first = transition(row["before"], row["after"])
        require(not row["loss"] and all(row[k] == first[k] for k in row if k != "mode"),
                "figure requires identical, lossless transitions")
    require(all(not row["difference"] for row in effects), "unequal conditional effects")
    panels = [s for (m, a), s in sessions.items() if m == "ids" and a != "gate"]
    attempts = sum(s["attempts"] for s in panels)
    matches = sum(s["matches"] for s in panels)
    refused = sum(s["memory_limit"] for s in panels)
    n, modes = len(CASES), len(MODES)
    gate = cell("gate")
    fresh = transition("X", "X-combined")
    require(fresh["gain"] == 1 and cell("X-combined")["empty"] == cell("X")["empty"] + 1,
            "expected one extra empty answer")
    budget = LIMITS["memory_mb"] // 1024
    title = f"Verified WDBench answers under a {budget} GiB query budget"
    desc = (f"Per interface, {matches} of {attempts} selected observations matched V3. "
            f"P, X and X-combined matched {cell('P')['matches']}, {cell('X')['matches']} "
            f"and {cell('X-combined')['matches']} of {n} cases. "
            f"The extra match on {fresh['gain_cases']} was empty. "
            f"Memory refusals persisted for {fresh['neither_cases'].replace(',', ' and ')}. "
            "Each switch recovered the same cases alone and alongside the other five.")
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="842" viewBox="0 0 1080 842"'
        ' role="img" aria-labelledby="heading summary">',
        f'<title id="heading">{escape(title)}</title><desc id="summary">{escape(desc)}</desc>',
        '<g font-family="Arial, Helvetica, sans-serif">',
    ]

    def box(x, y, w, h, fill, radius=0):
        parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}"/>')

    def label(x, y, value, size=17, color=INK, weight=400, anchor="start"):
        parts.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                     f'font-weight="{weight}" text-anchor="{anchor}">{escape(str(value))}</text>')

    box(0, 0, 1080, 842, "white")
    label(32, 47, title, 30, INK, 700)
    label(32, 78, "Linux   /   Embedded IDs and HTTP   /   One pass per setting and interface", 18, MUTED)
    for x, w, heading, detail in (
        (32, 290, f"Preflight   ·   {gate['attempts'] * modes} calls",
         f"{gate['matches']}/{gate['attempts']} matched per interface"),
        (364, 308, f"Diagnostic   ·   {attempts * modes} calls",
         f"{len(panels)} settings × {n} cases × {modes} interfaces"),
        (714, 334, "Per diagnostic interface", f"{matches}/{attempts} matched, {refused} memory refusals"),
    ):
        box(x, 102, w, 80, "#e9f2f9", 9)
        label(x + 16, 134, heading, 19, BLUE, 700)
        label(x + 16, 161, detail)
    for x in (343, 693):
        parts.append(f'<path d="M{x-12} 142h23m-8 -8l8 8 -8 8" fill="none" stroke="{BLUE}" stroke-width="2.5"/>')
    label(32, 213, "The diagnostic uses 11 earlier memory refusals. Only one case overlaps with preflight.", 17, MUTED)
    for x, arm, heading in ((32, "P", "P"), (376, "X", "X"), (720, "X-combined", "X with loop guards")):
        row = cell(arm)
        box(x, 234, 328, 132, INK, 10)
        label(x + 18, 270, heading, 20, "white", 700)
        label(x + 310, 270, f"{row['matches']}/{n}", 24, "white", 700, "end")
        unit = 26
        for i in range(n):
            fill = "#51cfb5" if i < row["nonempty"] else "#ffd480" if i < row["matches"] else "#52677a"
            box(x + 18 + i * unit, 287, unit - 3, 14, fill, 2)
        label(x + 18, 326, f"{row['nonempty']} nonempty", 16, "#86eedb", 700)
        label(x + 150, 326, f"{row['empty']} empty", 16, "#ffd480", 700)
        label(x + 18, 350, f"{row['matched_rows']:,} rows in matched answers", 16, "white")
    label(32, 410, "Which cases changed when one switch changed?", 23, INK, 700)
    label(32, 439, "Adding a switch to P gained exactly the cases lost by removing it from X.", 17, MUTED)
    box(32, 461, 1016, 41, "#e9f2f9", 4)
    for x, heading in ((48, "Switch"), (244, "P + switch"), (420, "X − switch"), (598, "Cases gained or lost")):
        label(x, 488, heading, 17, INK, 700)
    for i, key in enumerate(SWITCHES):
        y = 502 + i * 40
        if i % 2:
            box(32, y, 1016, 40, "#f3f6f9")
        label(48, y + 26, key, 17, INK, 700)
        for x, arm, color in ((244, "P+" + key, TEAL), (420, "X-" + key, BLUE)):
            count = cell(arm)["matches"]
            box(x, y + 14, 8 * n, 12, "#d4dfe7", 2)
            box(x, y + 14, 8 * count, 12, color, 2)
            label(x + 98, y + 26, f"{count}/{n}", 16, color, 700)
        label(598, y + 26, transition("P", "P+" + key)["gain_cases"].replace(",", ", "))
    box(32, 761, 1016, 1, "#bdcdd9")
    label(32, 790, f"Loop guards added one empty answer on {fresh['gain_cases']}.", 18, TEAL, 700)
    label(32, 818, f"All settings still refused {fresh['neither_cases'].replace(',', ' and ')} on memory grounds.", 17, MUTED)
    parts.append("</g></svg>")
    return "\n".join(parts) + "\n"
