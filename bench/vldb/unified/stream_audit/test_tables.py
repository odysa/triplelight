"""Keep the human tables in sync with process clocks, queue counters and prefix totals."""

import json
from unittest import TestCase

from .archive import RELEASE


def seconds(value):
    return f"{value / 10**9:,.3f}"


def mib(value):
    return f"{value / 2**20:,.2f}"


def strips(report):
    for name, result in report["strips"].items():
        source = result["construction"]
        yield (
            name.title(),
            source["image_bytes"],
            seconds(source["build_write_ns"]),
            seconds(source["verify_ns"]),
            seconds(result["build_wall_ns"]),
            mib(result["build_rss_bytes"]),
        )
        yield (
            name.title(),
            seconds(result["scan_wall_ns"]),
            result["scan_peak_pending_rows"],
            result["scan_peak_queue_bytes"],
            mib(result["scan_rss_bytes"]),
        )
        prefix = result["prefix"]
        yield (
            name.title(),
            prefix["bytes"],
            prefix["reads"],
            prefix["decoded"],
            prefix["largest_bytes"],
        )


def journal(report):
    for i, name in enumerate(report["primary"]["same_grammar_image"]):
        record = report["primary"]["starts"][name]
        yield (
            f"Primary F-runs-reverse start {i} build",
            seconds(record["wall_ns"]),
            mib(record["rss_bytes"]),
            "Image persisted",
        )
    for key, title, status in (
        ("build", "Journal build", "Identical image"),
        ("smaller", "Smaller sweep", "Declined before row delivery"),
        ("point", "Point fallback", "100,000,000 distinct SPO rows verified"),
    ):
        process = report["run"]["processes"]["pages/" + key]
        yield (
            title,
            seconds(process["wall_ns"]),
            mib(process["max_rss_bytes"]),
            status,
        )


class Publication(TestCase):
    def test_markdown_rows(self):
        report = json.loads((RELEASE / "report.json").read_bytes())
        rows = [*strips(report), *journal(report)]
        rendered = (RELEASE / "README.md").read_text().splitlines()
        for row in rows:
            fields = [f"{v:,}" if type(v) is int else v for v in row]
            expected = "| " + " | ".join(fields) + " |"
            self.assertEqual(rendered.count(expected), 1, expected)
