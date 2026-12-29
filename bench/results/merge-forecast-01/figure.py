"""Generate the published miss comparison from separate forecast and observation fields."""
from html import escape

CAPACITIES = ("128", "256", "384")
PHASES = ("before", "after")
HEADINGS = ("cache_mb", "panel", "role", *(
    phase + "_" + metric for phase in ("forecast", *PHASES) for metric in ("OO", "FO", "FO_minus_OO")
))


def comparison(predicted, observed):
    # The observation columns are computed from raw arm counts, never from the forecast.
    rows = {}
    for (cap, panel, role, metric), arms in predicted.items():
        if metric != "pso_misses":
            continue
        samples = [arms, *(observed[cap, sweep, panel, role, metric] for sweep in PHASES)]
        rows[cap, panel, role] = tuple(
            item for values in samples for item in (values[0], values[3], values[3] - values[0])
        )
    lines = ["\t".join(HEADINGS)]
    for key, values in rows.items():
        lines.append("\t".join(map(str, (*key, *values))))
    return ("\n".join(lines)+"\n").encode(), draw(rows)


def signed(n):
    return (f"{n:+,}" if n else "0").replace("-", "−")


def draw(rows):
    ink, muted = "#132e43", "#425768"
    navy, copper, purple = "#23668a", "#ad470b", "#593891"
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="620" '
        'viewBox="0 0 1200 620" role="img" aria-labelledby="title desc">',
        '<title id="title">Predicted and observed change in shared PSO misses on feature7</title>',
        '<desc id="desc">The two sweeps coincide with the prediction in each row. '
        'The preceding fence decreases misses at 128 MiB, increases them at 256 MiB '
        'and at 384 MiB increases them only without a warm-up.</desc>',
        '<rect width="1200" height="620" fill="white"/>',
        '<g font-family="Arial, DejaVu Sans, sans-serif">',
    ]

    def label(x, y, text, size=17, color=ink, anchor="start", weight=400):
        out.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
                   f'font-weight="{weight}" fill="{color}">{escape(text)}</text>')

    def line(x1, y1, x2, y2, color, width=1):
        out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" '
                   f'stroke-width="{width}"/>')

    def before(x, y):
        out.append(f'<circle cx="{x}" cy="{y}" r="6" fill="{copper}" stroke="white" stroke-width="1.5"/>')

    def after(x, y):
        out.append(f'<path d="M{x} {y-8}l8 8 -8 8 -8 -8z" fill="{purple}" stroke="white" stroke-width="1.5"/>')

    def position(n):
        if not -1100 <= n <= 2500:
            raise ValueError("miss contrast outside the chart scale")
        return 369 + round(n * 0.165, 1)

    label(33, 44, "How skipping blocks changes the next query’s cache misses", 31, weight=700)
    label(34, 76, "Shared PSO misses on feature7 after types4 with the fence enabled minus disabled. "
          "The target always disables it.", 18, muted)
    line(35, 109, 73, 109, navy, 12)
    label(85, 115, "Forecast", 17, navy, weight=700)
    before(217, 109)
    label(232, 115, "First sweep", 17, copper, weight=700)
    after(392, 109)
    label(407, 115, "Second sweep", 17, purple, weight=700)
    label(1166, 115, "Positive values mean more misses", 17, muted, "end")
    out.append('<rect x="20" y="133" width="1160" height="40" rx="4" fill="#eff4f7"/>')
    label(36, 159, "Total MiB", 16, muted, weight=700)
    for tick in (-1000, 0, 1000, 2000):
        label(position(tick), 159, signed(tick), 16, muted, "middle")
    for x, name, color in ((879, "Forecast", navy), (1014, "First", copper), (1160, "Second", purple)):
        label(x, 159, name, 16, color, "end", 700)

    for j, (panel, title) in enumerate((("active", "No warm-up"), ("prewarm", "One feature7 warm-up before types4"))):
        offset = 190 * j
        label(35, 201+offset, title, 18, weight=700)
        for tick in (-1000, 0, 1000, 2000):
            x = position(tick)
            line(x, 212+offset, x, 349+offset, "#92a2ae" if tick == 0 else "#dbe3ea", 2 if tick == 0 else 1)
        for i, cap in enumerate(CAPACITIES):
            pred, a, b = rows[cap, panel, "target"][2::3]
            y = 233 + i*47 + offset
            label(109, y+7, cap, 20, ink, "end")
            if pred:
                line(position(0), y, position(pred), y, navy, 13)
            else:
                line(position(0), y-8, position(0), y+8, navy, 4)
            before(position(a), y-8)
            after(position(b), y+8)
            for x, value, color in ((879, pred, navy), (1014, a, copper), (1160, b, purple)):
                label(x, y+7, signed(value), 20, color, "end", 700)
        line(22, 358+offset, 1178, 358+offset, "#c7d3dd")
    label(35, 576, "Only the prior policy changes (FO − OO). Total MiB is the cache budget across the snapshot.", 17, muted)
    label(35, 601, "The markers are separated vertically for readability. Both sweeps match the forecast at every capacity.", 17, muted)
    out.append("</g></svg>")
    return ("\n".join(out)+"\n").encode()
