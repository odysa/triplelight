"""Mutation checks for the typed extension panel."""
import gzip
import unittest

from . import term_check as checks, term_packet as packet
from audit_pack import parse


class ExtensionPanel(unittest.TestCase):
    def setUp(self):
        self.data = parse(gzip.decompress(checks.RECEIPT.read_bytes()))

    def test_replay(self):
        report = checks.replay(self.data)
        for mode in packet.volume_probe.MODES:
            self.assertEqual(report["before"][mode]["first"], dict(different=30, match=21))
            self.assertEqual(report["before"][mode]["repeated"], dict(different=31, match=28))
            self.assertEqual(report["after"][mode]["repeated"], dict(match=59))
        self.assertEqual(report["arq"]["hdt"]["repeated"], dict(match=59))
        self.assertEqual(report["arq"]["memory"]["failures"], ["direct_lexical", "direct_same"])

    def test_cannot_exchange_equal_length_bags(self):
        self.data["after"][1]["arms"]["ids"]["raw"]["rename"] = (
            self.data["before"][1]["arms"]["ids"]["raw"]["rename"]
        )
        with self.assertRaises(ValueError):
            checks.replay(self.data)

    def test_interrupted_status_cannot_be_counted(self):
        self.data["after"][1]["arms"]["owned"]["raw"]["bind"] = ["timeout", None, None]
        with self.assertRaises(ValueError):
            checks.replay(self.data)

    def test_original_failure_cannot_be_omitted(self):
        self.data["before"][0]["arms"]["http"]["details"].pop("distinct")
        with self.assertRaises(ValueError):
            checks.replay(self.data)


if __name__ == "__main__":
    unittest.main()
