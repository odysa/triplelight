"""Produce a deterministic, script-free SVG from the checked primary ledger."""
from pathlib import Path
import runpy
import sys

A = runpy.run_path(str(Path(__file__).with_name("account.py")))
ROOT = Path(__file__).resolve().parent
LABELS = {"pages": "Independent pages", "units": "Unit mappings", "single": "Standalone",
          "group": "Separate groups", "fused": "Shared support"}


def render():
    prices = A["reconcile"](*A["records"]())["observed"][0]
    hi = prices["pages"][2]
    constant = hi - prices["pages"][0]
    difference = prices["group"][0] - prices["fused"][0]
    scale = 526 / hi
    desc = " ".join(f"The {v.lower()} layout uses {prices[k][0]:,} index bytes and {prices[k][2]:,} combined bytes."
                    for k, v in LABELS.items())
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 514" role="img" '
        'aria-labelledby="title desc" width="1120" height="514">',
        '<title id="title">Physical bytes for the repository synthetic university graph</title>',
        '<desc id="desc">' + desc + ' Every total includes the same dictionary and rank lift.</desc>',
        '<rect width="1120" height="514" fill="#ffffff"/>',
        '<g font-family="Arial, Helvetica, sans-serif" fill="#12334a" font-size="19">',
        '<text x="28" y="44" font-size="28" font-weight="bold">What changes when subject sets are shared?</text>',
        '<text x="28" y="78" font-size="18">9,720,000 distinct triples  ·  8 predicates  ·  all figures in bytes</text>',
        '<rect x="28" y="101" width="25" height="17" fill="#006965"/>',
        '<text x="63" y="116" font-size="17">Index</text>',
        '<rect x="177" y="101" width="25" height="17" fill="#bed2e2"/>',
        f'<text x="212" y="116" font-size="17">Dictionary and rank lift ({constant:,})</text>',
        '<g text-anchor="end" font-size="17" font-weight="bold"><text x="918" y="116">Index</text>'
        '<text x="1090" y="116">Combined</text></g>',
        '<path d="M28 137 H1090" stroke="#8da7b8"/>',
    ]
    for j, (k, title) in enumerate(LABELS.items()):
        y = 156 + 53 * j
        wire, _, total = prices[k]
        w = wire * scale
        fill = ' font-weight="bold"' if k == "fused" else ""
        out += [
            f'<g{fill}>',
            f'<text x="28" y="{y+21}">{title}</text>',
            f'<rect x="230" y="{y}" width="{w:.3f}" height="29" fill="#006965"/>',
            f'<rect x="{230+w:.3f}" y="{y}" width="{constant*scale:.3f}" height="29" fill="#bed2e2"/>',
            f'<text text-anchor="end" x="918" y="{y+21}">{wire:,}</text>',
            f'<text text-anchor="end" x="1090" y="{y+21}">{total:,}</text></g>',
        ]
    out += ['<path d="M28 418 H1090" stroke="#8da7b8"/>',
            f'<text x="28" y="453" font-size="20" font-weight="bold">Final fusion saves {difference:,} bytes over separate groups.</text>',
            '<text x="28" y="484" font-size="17">The bars show serialized size. The comparison makes no claim about speed.</text>',
            '</g></svg>']
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        A["check"]((ROOT / "comparison.svg").read_text() == render(), "diagram changed")
    elif len(sys.argv) == 1:
        sys.stdout.write(render())
    else:
        raise SystemExit("optional --check")
