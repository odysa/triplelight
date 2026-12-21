"""Validate stored page support, dual points and identity links."""
from copy import deepcopy
import gzip
import json
import unittest

from check_page_transfer import RESULTS, run
from page_forecast import parse
from page_support import check

CASE = RESULTS/"vldb-pos-frame-transfer-v1"


class Proof(unittest.TestCase):
    def test_census(self):
        report, totals = run(CASE)
        self.assertEqual(totals, dict(distinct=30, departure=674, staged=679,
                                      direct=679, feasible=774, closed=10))
        regular = report["synthetic-96x512"]["inline"]
        self.assertEqual([max(regular[k]) for k in ("direct", "staged")], [517913, 518581])

    def test_invalid_witnesses(self):
        record = json.loads(gzip.decompress((CASE/"compact-v6.json.gz").read_bytes()))
        pricing = record["prices"]
        for change in ("identity", "price", "value", "neighbor", "short"):
            support = deepcopy(record["support"])
            lines = support["raw"].splitlines()
            if change == "identity":
                support["input_sha256"] = "0"*64
            elif change == "short":
                lines.pop()
            else:
                words = lines[0].split()
                index = {"price": 2, "value": 7, "neighbor": 8}[change]
                words[index] = str(1+max(map(int, words)))
                lines[0] = " ".join(words)
            support["raw"] = "\n".join(lines)
            with self.assertRaises(ValueError):
                check(support, pricing)
        for sample in (pricing["raw"][:-30], pricing["raw"]+"\n",
                       pricing["raw"].replace("staged=1", "staged=0", 1)):
            with self.assertRaises(ValueError):
                parse(sample, pricing["rows"])
