"""Draw the WDBench ten-case throughput panel directly from the frozen session brackets."""
from argparse import ArgumentParser
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
from html import escape
import json
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
SESSION_SHA = "72521f062b75dd1d30b5cf855d426483af6c74d584cab86296949abcde5a7418"
POLICIES = ("baseline", "forward", "heuristic", "meeting", "reverse", "paired", "independent")
COLUMNS = (("ids", "cold"), ("ids", "repeat"), ("http", "cold"), ("http", "repeat"))
CASES = tuple(f"c2rpqs/{q}" for q in (234, 129, 133, 125, 126, 143, 124, 132, 127, 123))


class Measure(NamedTuple):
    matches: int
    timeouts: int
    elapsed_ns: int
    exchange_ns: int

    @property
    def rate(self):
        return Decimal(self.matches * 1_000_000_000) / self.elapsed_ns


def measure(raw):
    if sha256(raw).hexdigest() != SESSION_SHA:
        raise ValueError("expected the pinned session projection")
    groups = defaultdict(list)
    for line in raw.splitlines():
        session = json.loads(line)
        groups[session["policy"], session["mode"], session["cache"]].append(session)
    result = {}
    for policy in POLICIES:
        for mode, cache in COLUMNS:
            key = policy, mode, cache
            sessions = groups.pop(key, [])
            if [s["block"] for s in sessions] != list(range(7)):
                raise ValueError(f"missing or repeated block in {key}")
            matches = timeouts = elapsed = exchange = 0
            for session in sessions:
                samples = session["samples"]
                if tuple(r["case"] for r in samples) != CASES:
                    raise ValueError("unexpected query panel")
                query_walls = sum(r["wall_ns"] for r in samples)
                if session["elapsed_ns"] < query_walls:
                    raise ValueError("invalid session duration")
                exchange += query_walls
                # Include the whole bracket exactly once, even when an exchange timed out.
                elapsed += session["elapsed_ns"]
                for sample in samples:
                    grade = sample["status"], sample["reference"]
                    if grade == ("ok", "match"):
                        matches += 1
                    elif grade == ("timeout", "incomplete") and sample["case"] == "c2rpqs/143":
                        timeouts += 1
                    else:
                        raise ValueError("unexpected completion or reference grade")
            if (matches, timeouts) != ((63, 7) if policy == "baseline" else (70, 0)):
                raise ValueError(f"unexpected completion counts in {key}")
            result[key] = Measure(matches, timeouts, elapsed, exchange)
    if groups:
        raise ValueError("unexpected session")
    return result


def table(data):
    yield ("policy\tmode\tcache\tmatches\tattempts\ttimeouts\telapsed_ns\tverified_per_second"
           "\texchange_ns\toutside_exchange_ns")
    for key, m in data.items():
        values = (*key, m.matches, m.matches + m.timeouts, m.timeouts, m.elapsed_ns,
                  f"{m.rate:.9f}", m.exchange_ns, m.elapsed_ns - m.exchange_ns)
        yield "\t".join(map(str, values))


def figure(data):
    ink, slate, rule = "#112f46", "#415d71", "#c9d7df"
    colors = {"cold": "#185a96", "repeat": "#006f62"}
    positions = (250, 474, 714, 938)
    matches = sum(m.matches for m in data.values())
    attempts = matches + sum(m.timeouts for m in data.values())
    rows = [f'{p}, {data[p, "ids", "cold"].matches} of 70 per column, '
            + ", ".join(f"{data[p, mode, cache].rate:.3f}" for mode, cache in COLUMNS)
            for p in POLICIES]
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1168" height="611" viewBox="0 0 1168 611" '
        'role="img" aria-labelledby="title description" font-family="Arial, Helvetica, Liberation Sans, sans-serif">',
        '<title id="title">Verified queries per second on ten WDBench cases</title>',
        '<desc id="description">Each row gives V3 matches, then rates for Rust IDs cold, Rust IDs repeat, '
        'HTTP cold and HTTP repeat. Full session durations include timeouts. ' + ". ".join(rows) + '.</desc>',
        '<rect width="1168" height="611" fill="white"/>',
    ]

    def text(x, y, label, size=18, color=ink, bold=False, anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                   f'font-weight="{700 if bold else 400}" text-anchor="{anchor}">{escape(label)}</text>')

    def line(x1, y1, x2, y2, color=rule):
        svg.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}"/>')

    text(28, 42, "Verified queries per second on ten WDBench cases", 31, bold=True)
    text(28, 75, "Linux · Seven blocks of ten queries per cell. Session time includes startup, answer checks and timeouts.", 20, slate)
    for x, header in [(250, "Embedded Rust IDs"), (714, "HTTP")]:
        text(x+210, 119, header, 23, bold=True, anchor="middle")
        line(x, 133, x+420, 133, slate)
    text(28, 181, "Policy", 18, slate, True)
    text(225, 162, "V3 matches", 17, slate, True, "end")
    text(225, 182, "per cell", 16, slate, False, "end")
    svg.append('<rect x="16" y="202" width="1136" height="46" fill="#fff4e6"/>')
    line(692, 98, 692, 519)
    for left, (_, cache) in zip(positions, COLUMNS):
        text(left+99, 161, cache.title(), 19, colors[cache], True, "middle")
        for i, label in enumerate(("0", "0.25", "0.50")):
            x = left + i*66
            text(x, 187, label, 15, slate, anchor="middle")
            line(x, 196, x, 517, "#8ca4b3" if i == 0 else rule)

    for index, policy in enumerate(POLICIES):
        y = 225 + index*45
        matched = data[policy, "ids", "cold"].matches
        text(28, y+6, policy, 19)
        text(225, y+6, f"{matched}/70", 18, "#973a07" if matched < 70 else ink, matched < 70, "end")
        for left, (mode, cache) in zip(positions, COLUMNS):
            rate = data[policy, mode, cache].rate
            if not 0 < rate <= Decimal("0.50"):
                raise ValueError("rate outside figure scale")
            svg.append(f'<g id="{policy}-{mode}-{cache}">')
            svg.append(f'<rect x="{left}" y="{y-8}" width="{rate*264:.3f}" height="16" fill="{colors[cache]}"/>')
            text(left+198, y+6, f"{rate:.3f}", 19, ink, True, "end")
            svg.append("</g>")
    line(28, 530, 1140, 530)
    text(28, 558, f"{matches:,} of {attempts:,} attempts matched V3. "
                  "Baseline timed out on c2rpqs/143 in all seven blocks of each column.", 18, ink, True)
    text(28, 586, "Before cold launches, six store files had no resident pages. Repeat used a fresh process without eviction.", 18, slate)
    svg.append("</svg>")
    return ("\n".join(svg) + "\n").encode("utf-8")


def main():
    parser = ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--write", action="store_true", help="regenerate throughput.svg")
    options.add_argument("--table", action="store_true", help="print counts, elapsed nanoseconds and rates as TSV")
    args = parser.parse_args()
    data = measure((HERE / "sessions.jsonl").read_bytes())
    if args.table:
        print("\n".join(table(data)))
        return
    path = HERE / "throughput.svg"
    expected = figure(data)
    if args.write:
        path.write_bytes(expected)
    if not path.is_file() or path.read_bytes() != expected:
        raise SystemExit("throughput.svg differs from the pinned session data")
    print(sha256(expected).hexdigest(), path.name)


if __name__ == "__main__":
    main()
