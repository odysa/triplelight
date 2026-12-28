"""Rebuild the two-panel SVG from the checked report and per-block ledger."""
from html import escape
from math import log
from statistics import median

from ledger import require

INK = '#132d46'
MUTED = '#42596b'
GRID = '#cfdae2'
BLUE = '#2157a4'
GREEN = '#007266'
RUST = '#b2421d'
GRAY = '#687582'


class Chart:
    def __init__(self, title, description):
        self.elements = [
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 840" width="1200" height="840" '
            'role="img" aria-labelledby="title description">',
            f'<title id="title">{escape(title)}</title>',
            f'<desc id="description">{escape(description)}</desc>',
            '<rect width="1200" height="840" fill="white"/>',
            '<g font-family="DejaVu Sans,Arial,sans-serif" style="font-variant-numeric:tabular-nums">',
        ]

    def label(self, x, y, value, size=20, color=INK, bold=False, align='start'):
        weight = 700 if bold else 400
        self.elements.append(f'<text x="{x:.2f}" y="{y}" font-size="{size}" fill="{color}" '
                             f'font-weight="{weight}" text-anchor="{align}">{escape(value)}</text>')

    def rect(self, x, y, width, height, fill):
        self.elements.append(f'<rect x="{x:.2f}" y="{y}" width="{width:.2f}" height="{height}" '
                             f'fill="{fill}"/>')

    def line(self, x, y, end, bottom, stroke=GRID, width=1):
        self.elements.append(f'<line x1="{x:.2f}" y1="{y}" x2="{end:.2f}" y2="{bottom}" '
                             f'stroke="{stroke}" stroke-width="{width}"/>')

    def dot(self, x, y, color, outline=False):
        face = 'white' if outline else color
        self.elements.append(f'<circle cx="{x:.2f}" cy="{y}" r="6" stroke="{color}" '
                             f'stroke-width="2" fill="{face}"/>')

    def export(self):
        return ('\n'.join([*self.elements, '</g>', '</svg>', ''])).encode('utf-8')


def ratio_x(value):
    require(0.65 <= value <= 6.2, 'horizontal ratio range')
    return 327 + 606 * log(float(value) / 0.65) / log(6.2 / 0.65)


def points(chart, y, values, color, computed):
    assigned = []
    xs = sorted(ratio_x(x) for x in values)
    chart.line(xs[0], y, xs[-1], y, color, 2)
    for x in xs:
        for offset in (0, 16, -16, 24, -24):
            if all((x - a)**2 + (offset - b)**2 > 225 for a, b in assigned):
                assigned.append((x, offset))
                chart.dot(x, y + offset, color, computed)
                break
        else:
            raise ValueError('overlapping points')
    mid = ratio_x(median(values))
    chart.line(mid, y - 26, mid, y + 26, 'white', 8)
    chart.line(mid, y - 26, mid, y + 26, INK, 4)
    wins = sum(x > 1 for x in values)
    chart.label(1040, y + 7, f'{float(median(values)):.3f}', 23, color, True, 'end')
    chart.label(1160, y + 7, f'{wins} of 6', 20, INK, False, 'end')


def ratios(chart, report, rows):
    chart.label(34, 46, 'A', 27, GREEN, True)
    chart.label(79, 46, 'The worker advantage depends on the query mix', 28, INK, True)
    chart.label(79, 81, 'Oxigraph time divided by TripleLight time with persisted statistics (P)', 20, MUTED)
    chart.dot(957, 74, BLUE)
    chart.label(972, 81, 'Block', 19)
    chart.line(1055, 62, 1055, 85, INK, 4)
    chart.label(1068, 81, 'Median', 19)
    chart.label(34, 129, 'Explore workload', 18, MUTED, True)
    chart.label(1040, 129, 'Median', 18, MUTED, True, 'end')
    chart.label(1160, 129, 'P faster', 18, MUTED, True, 'end')
    chart.label(432, 129, 'Oxigraph faster', 17, RUST, True, 'end')
    chart.label(456, 129, 'TripleLight faster', 17, GREEN, True)
    chart.rect(24, 229, 1152, 72, '#f3f6f8')
    start, end = 144, 390
    for ratio in (0.75, 1, 1.5, 2, 3, 4, 6):
        x = ratio_x(ratio)
        chart.line(x, start, x, end, INK if ratio == 1 else GRID, 2 if ratio == 1 else 1)
        chart.label(x, 414, f'{ratio:g}', 18, MUTED, ratio == 1, 'middle')
    selected = report['fixed_trace']['selected']
    treatments = [
        ('Full set', '20 labels measured', 'full', BLUE),
        ('Subtract two labels', 'Calculated from full set', None, GRAY),
        ('Omit two labels', '18 labels measured', 'omitted', GREEN),
    ]
    for i, (name, kind, trial, color) in enumerate(treatments):
        y = 185 + i * 80
        chart.label(34, y-3, name, 21, INK, True)
        chart.label(34, y+22, kind, 18, MUTED)
        blocks = (selected['blocks'] if not trial else
                  [r['wall'] for r in rows if r['trial'] == trial and r['ratio'] == 'O/P'])
        points(chart, y, blocks, color, not trial)
    chart.label(34, 450, 'Log scale. Subtracting q010 and q013 keeps the original overhead. The rerun measures new processes.', 18, MUTED)


def components(chart, report):
    chart.line(24, 474, 1176, 474, GRID, 2)
    chart.label(34, 520, 'B', 27, GREEN, True)
    chart.label(79, 520, 'First calls cost more than later calls save', 28, INK, True)
    chart.label(79, 556, '18-label rerun, summed over six blocks. Oxigraph minus TripleLight (P), in milliseconds.', 20, MUTED)
    data = report['trials']['omitted']['comparisons']['O/P']['sums_of_differences_ns']
    other = data['opening'] + data['drop'] + data['remaining']
    items = [('First calls (108)', data['first']), ('Calls 2–6 (540)', data['later']),
             ('Other worker time', other), ('Net difference', data['wall'])]
    chart.label(610, 596, 'Oxigraph faster', 17, RUST, True, 'end')
    chart.label(646, 596, 'TripleLight faster', 17, GREEN, True)
    chart.label(1158, 596, 'ms', 18, MUTED, True, 'end')
    for x in (-600, -300, 0, 300, 600):
        pos = 628 + x * 0.60
        chart.line(pos, 606, pos, 786, INK if x == 0 else GRID, 2 if x == 0 else 1)
        chart.label(pos, 816, str(x).replace('-', '−'), 18, MUTED, False, 'middle')
    chart.line(34, 739, 1160, 739)
    for i, (label, ns) in enumerate(items):
        y = 625 + 45 * i
        ms = ns / 10**6
        color = RUST if ms < 0 else GREEN
        require(abs(ms) <= 600, 'component range')
        chart.label(34, y+7, label, 20, INK, i == 3)
        chart.rect(628 + min(ms, 0) * 0.60, y-11, abs(ms)*0.60, 22, color)
        chart.label(1158, y+7, f'{ms:+.1f}'.replace('-', '−'), 22, color, True, 'end')


def render(report, rows):
    chart = Chart('BSBM Explore in owned Rust workers',
                  'Six paired blocks for each measured workload. The comparison without q010 and q013 '
                  'splits three to three despite faster warm calls in TripleLight.')
    ratios(chart, report, rows)
    components(chart, report)
    return chart.export()
