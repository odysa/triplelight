"""Check source table boundaries, incomplete cells and archival chart output."""

import unittest
from xml.etree import ElementTree

import peer_history as history


class History(unittest.TestCase):
    def test_embedded_groups_are_separate(self):
        sessions = dict(history.embedded_sessions())
        self.assertEqual(len(sessions), 7)
        self.assertEqual(sum(map(len, sessions.values())), 16)
        node = sessions["Node.js · disk"][1]
        self.assertEqual(
            node, ("quadstore + Comunica", ["Incomplete", ("322.9", "543.6"), "Wrong / partial"])
        )
        self.assertEqual(sessions["Java · disk and memory"][-1][1][-1], "Excluded")
        self.assertEqual(history.ladybug()[-1][1], [("4,484",), "No build"])
        self.assertEqual(
            dict(history.jena_sessions())["LUBM-10"][1][1], [("234.06",), ("94.39",), ("709.33",)]
        )

    def test_two_http_units(self):
        sessions = dict(history.http_sessions())
        self.assertEqual(sessions["Round 5 · macOS"][3], ("RDF4J native", [("3,632",), ("879",), ("203",)]))
        self.assertEqual(sessions["Round 8 · Linux VM"][0][1], [("289",), ("151",), ("95",)])
        relaxed = history.http_aggregates()[2]
        self.assertEqual(
            relaxed, ("QLever (relaxed)", [("5.11", "4.60"), ("2.25", "2.14"), ("2.85", "2.47")])
        )

    def test_large_graph_exclusions_and_bi_passes(self):
        rows = dict(history.large_graphs())
        self.assertEqual(rows["Virtuoso 7"], ["Truncated", ("5,164",), ("223",)])
        self.assertEqual(rows["TripleLight disk"], [("6,397",), ("938",), ("260",)])
        bi = dict(history.business_intelligence())
        self.assertEqual(bi["QLever (value only)"], [("18.3", "18.7"), ("24.2", "24.5")])
        self.assertEqual(bi["DuckDB SQL"][1], ("573.8", "443.5"))

    def test_unknown_exclusions_and_out_of_bounds_numbers_fail(self):
        with self.assertRaises(ValueError):
            history.passes("unscored")
        for n in ("0", "nan", "inf", "-1", "1001"):
            with self.assertRaises(ValueError):
                history.bars(250, 70, 226, (n,), 0.1)

    def test_charts_match_the_public_tables(self):
        for name, draw in [("embedded", history.embedded), ("http", history.servers)]:
            data = draw()
            root = ElementTree.fromstring(data)
            self.assertEqual("img", root.get("role"))
            self.assertEqual(data.encode(), (history.ASSETS / f"history-{name}.svg").read_bytes())


if __name__ == "__main__":
    unittest.main()
